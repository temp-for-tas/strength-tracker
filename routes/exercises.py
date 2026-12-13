"""Routes for tidying the exercise names used in the dropdown.

- list the names found in saved workouts
- hide a name from the dropdown (history is kept)
- rename a name across all saved workouts, merging it into another name if
  that name already has history
"""
import json

from flask import Blueprint, request, jsonify

from database import get_db
from exercise_catalog import (
    history_names, load_hidden, program_names, program_option_names, save_hidden,
)
from exercise_variants import build_options

exercises_bp = Blueprint('exercises', __name__)

MAX_NAME_LENGTH = 100


def _clean_name(value):
    """Collapse whitespace. Returns '' for anything that isn't a string."""
    if not isinstance(value, str):
        return ''
    return ' '.join(value.split())


def _usage(db):
    """Per saved-workout name: distinct sessions, sets, and last used date.

    A name with only a blank note (written for every exercise on save) isn't
    counted as used.
    """
    usage = {}

    def entry(name):
        return usage.setdefault(name, {'sessions': set(), 'sets': 0, 'last_used': ''})

    for r in db.execute(
        '''SELECT se.exercise_name, se.session_id, s.completed_at
           FROM set_entries se JOIN sessions s ON s.id = se.session_id'''
    ):
        e = entry(r['exercise_name'])
        e['sessions'].add(r['session_id'])
        e['sets'] += 1
        e['last_used'] = max(e['last_used'], r['completed_at'])

    for r in db.execute(
        '''SELECT n.exercise_name, n.session_id, s.completed_at
           FROM notes n JOIN sessions s ON s.id = n.session_id
           WHERE length(n.note_text) > 0'''
    ):
        e = entry(r['exercise_name'])
        e['sessions'].add(r['session_id'])
        e['last_used'] = max(e['last_used'], r['completed_at'])

    return usage


@exercises_bp.route('/api/exercises/manage', methods=['GET'])
def list_exercises():
    """List every exercise name found in saved workouts.

    Each has: name, sessions, sets, last_used, in_program (the name is in the
    current program, so it always stays in the dropdown) and hidden.
    'suggestions' is every known name, for autocompleting a rename.
    """
    db = get_db()
    usage = _usage(db)
    in_program = program_option_names(db)
    hidden = load_hidden(db)

    exercises = [
        {
            'name': name,
            'sessions': len(info['sessions']),
            'sets': info['sets'],
            'last_used': info['last_used'],
            'in_program': name in in_program,
            'hidden': name in hidden,
        }
        for name, info in usage.items()
    ]
    exercises.sort(key=lambda e: (e['name'].lower(), e['name']))

    suggestions = build_options(program_names(db) + list(usage))
    return jsonify({'exercises': exercises, 'suggestions': suggestions}), 200


@exercises_bp.route('/api/exercises/hide', methods=['POST'])
def hide_exercise():
    """Hide or unhide a saved-workout name in the dropdown.

    Body: {"name": str, "hidden": bool}. History is never touched. Names in
    the current program can't be hidden: change the program sheet instead.
    """
    data = request.get_json(silent=True) or {}
    name = data.get('name')
    hidden = data.get('hidden')
    if not isinstance(name, str) or not name or not isinstance(hidden, bool):
        return jsonify({'error': 'validation', 'message': "'name' and boolean 'hidden' are required"}), 400

    db = get_db()
    if hidden and name in program_option_names(db):
        return jsonify({
            'error': 'in_program',
            'message': 'This exercise is in your current program. Edit the program sheet to remove it.',
        }), 400

    names = load_hidden(db)
    if hidden:
        names.add(name)
    else:
        names.discard(name)
    try:
        save_hidden(db, names)
        db.commit()
    except Exception as e:
        db.rollback()
        return jsonify({'error': 'storage', 'message': str(e)}), 500
    return jsonify({'success': True, 'name': name, 'hidden': hidden}), 200


def _sessions_with_both(db, old, new):
    """Sessions that contain both names (as sets or notes) and so can't be merged."""
    rows = db.execute(
        '''WITH present AS (
               SELECT session_id, exercise_name FROM set_entries
               UNION
               SELECT session_id, exercise_name FROM notes
           )
           SELECT s.id, s.week, s.day, s.completed_at
           FROM sessions s
           WHERE EXISTS (SELECT 1 FROM present p WHERE p.session_id = s.id AND p.exercise_name = ?)
             AND EXISTS (SELECT 1 FROM present p WHERE p.session_id = s.id AND p.exercise_name = ?)
           ORDER BY s.completed_at''',
        (old, new)
    ).fetchall()
    return [
        {'id': r['id'], 'week': r['week'], 'day': r['day'], 'completed_at': r['completed_at']}
        for r in rows
    ]


def _rename_in_progress_selections(db, old, new):
    """Point autosaved dropdown choices at the new name.

    In-progress workouts remember which exercise was chosen for each slot.
    """
    rows = db.execute(
        "SELECT key, value FROM app_state WHERE key GLOB 'in_progress_workout*'"
    ).fetchall()
    for row in rows:
        try:
            value = json.loads(row['value'])
        except (json.JSONDecodeError, TypeError):
            continue
        selected = value.get('selected') if isinstance(value, dict) else None
        if not isinstance(selected, dict):
            continue
        changed = False
        for slot, chosen in selected.items():
            if chosen == old:
                selected[slot] = new
                changed = True
        if changed:
            db.execute(
                'UPDATE app_state SET value = ? WHERE key = ?',
                (json.dumps(value), row['key'])
            )


@exercises_bp.route('/api/exercises/rename', methods=['POST'])
def rename_exercise():
    """Rename an exercise across all saved workouts, merging if the new name exists.

    Body: {"from": str, "to": str, "dry_run": bool (optional)}.

    - The new name's spelling is matched to an existing exercise, ignoring
      capitalization, so histories can't split over "bench press" vs "Bench Press".
    - Names in the current program can't be renamed (future workouts would save
      under the program's name again and the history would split).
    - If any single session contains both names it can't be merged: 409 with
      those sessions, nothing changed.
    - dry_run returns what would happen without changing anything.
    """
    data = request.get_json(silent=True) or {}
    old = data.get('from')
    new = _clean_name(data.get('to'))
    dry_run = data.get('dry_run') is True

    if not isinstance(old, str) or not old:
        return jsonify({'error': 'validation', 'message': "'from' is required"}), 400
    if not new:
        return jsonify({'error': 'validation', 'message': 'Enter the new name'}), 400
    if len(new) > MAX_NAME_LENGTH:
        return jsonify({'error': 'validation', 'message': f'Name must be {MAX_NAME_LENGTH} characters or fewer'}), 400

    db = get_db()
    usage = _usage(db)
    if old not in usage and old not in set(history_names(db)):
        return jsonify({'error': 'not_found', 'message': 'That exercise is not in your saved workouts'}), 404

    if old in program_option_names(db):
        return jsonify({
            'error': 'in_program',
            'message': 'This exercise is in your current program. Edit the program sheet instead, '
                       'otherwise new workouts would save under the old name again.',
        }), 400

    # Match the spelling of a name that already exists (ignoring capitalization)
    known = set(usage) | set(program_option_names(db))
    lowered = new.lower()
    for existing in sorted(known):
        if existing != old and existing.lower() == lowered:
            new = existing
            break

    if new == old:
        return jsonify({'error': 'validation', 'message': 'The new name is the same as the current name'}), 400

    conflicts = _sessions_with_both(db, old, new)
    if conflicts:
        return jsonify({
            'error': 'conflict',
            'message': 'Some saved workouts contain both names, so they cannot be combined automatically.',
            'sessions': conflicts,
        }), 409

    old_info = usage.get(old, {'sessions': set()})
    target_info = usage.get(new)
    summary = {
        'from': old,
        'to': new,
        'sessions_affected': len(old_info['sessions']),
        'target_sessions': len(target_info['sessions']) if target_info else 0,
        'merge': bool(target_info),
    }
    if dry_run:
        return jsonify({'success': True, 'dry_run': True, **summary}), 200

    try:
        db.execute('UPDATE set_entries SET exercise_name = ? WHERE exercise_name = ?', (new, old))
        db.execute('UPDATE notes SET exercise_name = ? WHERE exercise_name = ?', (new, old))
        hidden = load_hidden(db)
        if old in hidden:
            hidden.discard(old)
            save_hidden(db, hidden)
        _rename_in_progress_selections(db, old, new)
        db.commit()
    except Exception as e:
        db.rollback()
        return jsonify({'error': 'storage', 'message': str(e)}), 500

    return jsonify({'success': True, 'dry_run': False, **summary}), 200
