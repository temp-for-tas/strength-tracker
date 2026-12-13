"""Exercise names across the program and saved history, plus the hidden list.

The exercise dropdown offers every exercise in the current program (and the
parts of either-or names) plus every name found in saved workouts. Names the
user has hidden are left out of the saved-workout part, but never out of the
program part.
"""
import json

from exercise_variants import build_options

HIDDEN_KEY = 'hidden_exercises'


def program_names(db):
    """Exercise names exactly as written in the current program."""
    rows = db.execute('SELECT DISTINCT exercise_name FROM exercises').fetchall()
    return [r['exercise_name'] for r in rows]


def history_names(db):
    """Names used in saved workouts: any with sets, or with a non-blank note.

    A blank note row is written for every exercise on save, so on its own it
    doesn't count as the exercise having been used.
    """
    rows = db.execute(
        '''SELECT exercise_name FROM set_entries
           UNION
           SELECT exercise_name FROM notes WHERE length(note_text) > 0'''
    ).fetchall()
    return [r['exercise_name'] for r in rows]


def program_option_names(db):
    """Program names plus the individual exercises of either-or names.

    These stay in the dropdown no matter what: change the sheet to change them.
    """
    return set(build_options(program_names(db)))


def load_hidden(db):
    """Names hidden from the dropdown, as a set."""
    row = db.execute(
        'SELECT value FROM app_state WHERE key = ?', (HIDDEN_KEY,)
    ).fetchone()
    if row is None:
        return set()
    try:
        value = json.loads(row['value'])
    except (json.JSONDecodeError, TypeError):
        return set()
    if not isinstance(value, list):
        return set()
    return {n for n in value if isinstance(n, str)}


def save_hidden(db, names):
    """Store the hidden names (caller commits)."""
    if names:
        db.execute(
            'INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)',
            (HIDDEN_KEY, json.dumps(sorted(names)))
        )
    else:
        db.execute('DELETE FROM app_state WHERE key = ?', (HIDDEN_KEY,))


def dropdown_options(db):
    """Sorted exercise names for the dropdown, without hidden saved-workout names."""
    hidden = load_hidden(db)
    visible_history = [n for n in history_names(db) if n not in hidden]
    return build_options(program_names(db) + visible_history)
