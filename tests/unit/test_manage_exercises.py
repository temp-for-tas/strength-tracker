"""Tests for tidying exercise names: list, hide/unhide, and rename/merge."""
import io
import json
import os
import tempfile

import pytest

from app import create_app
from database import get_db

HEADER = "Week,Day,Exercise,Sets,Target Reps"
PROGRAM = (
    f"{HEADER}\n"
    "1,1,Chest Press,3,5-8\n"
    "1,1,Hack Squats or Bulgarian Split Squat,3,6-10\n"
    "1,2,Row Machine,3,8-12\n"
)


@pytest.fixture
def app():
    db_fd, db_path = tempfile.mkstemp()
    app = create_app(test_config={'DATABASE': db_path, 'TESTING': True})
    yield app
    os.close(db_fd)
    os.unlink(db_path)


@pytest.fixture
def client(app):
    c = app.test_client()
    c.post('/api/program/upload',
           data={'file': (io.BytesIO(PROGRAM.encode()), 'p.csv')},
           content_type='multipart/form-data')
    return c


def save(client, name, note='', week=1, day=1, weight=20, reps=10, extra=None):
    """Save a session containing `name` (and optional extra {name: note} blank notes)."""
    notes = [{'exercise_name': name, 'note': note}]
    notes += [{'exercise_name': n, 'note': t} for n, t in (extra or {}).items()]
    r = client.post('/api/sessions', json={
        'week': week, 'day': day,
        'sets': [{'exercise_name': name, 'set_number': 1, 'weight': weight, 'reps': reps}],
        'notes': notes,
    })
    assert r.status_code == 201
    return r.get_json()['session_id']


def options(client):
    return client.get('/api/program/weeks/1/days/1').get_json()['options']


def rename(client, old, new, dry_run=False):
    return client.post('/api/exercises/rename', json={'from': old, 'to': new, 'dry_run': dry_run})


def history_of(client, name):
    return client.get('/api/sessions/previous-by-exercise', query_string={'name': name}).get_json()['exercises']


# --- list ---------------------------------------------------------------------

class TestList:
    def test_lists_saved_names_with_usage_and_flags(self, client):
        save(client, 'Cable Fly')
        save(client, 'Cable Fly', week=1, day=2)
        save(client, 'Chest Press')
        data = client.get('/api/exercises/manage').get_json()
        by_name = {e['name']: e for e in data['exercises']}
        assert by_name['Cable Fly']['sessions'] == 2
        assert by_name['Cable Fly']['sets'] == 2
        assert by_name['Cable Fly']['in_program'] is False
        assert by_name['Cable Fly']['hidden'] is False
        assert by_name['Chest Press']['in_program'] is True
        assert by_name['Cable Fly']['last_used']

    def test_names_are_sorted_ignoring_case(self, client):
        for n in ['zebra curl', 'Arm Raise', 'bicep Curl']:
            save(client, n)
        names = [e['name'] for e in client.get('/api/exercises/manage').get_json()['exercises']]
        assert names == ['Arm Raise', 'bicep Curl', 'zebra curl']

    def test_blank_note_alone_is_not_listed(self, client):
        save(client, 'Cable Fly', extra={'Ghost': ''})
        names = [e['name'] for e in client.get('/api/exercises/manage').get_json()['exercises']]
        assert 'Ghost' not in names

    def test_note_with_text_and_no_sets_is_listed(self, client):
        save(client, 'Cable Fly', extra={'Stretching': '10 minutes'})
        names = [e['name'] for e in client.get('/api/exercises/manage').get_json()['exercises']]
        assert 'Stretching' in names

    def test_suggestions_include_program_and_history_names(self, client):
        save(client, 'Cable Fly')
        suggestions = client.get('/api/exercises/manage').get_json()['suggestions']
        assert {'Cable Fly', 'Row Machine', 'Hack Squats'} <= set(suggestions)

    def test_part_of_a_program_either_or_name_counts_as_in_program(self, client):
        save(client, 'Hack Squats')
        entry = client.get('/api/exercises/manage').get_json()['exercises'][0]
        assert entry['name'] == 'Hack Squats' and entry['in_program'] is True


# --- hide ---------------------------------------------------------------------

class TestHide:
    def test_hidden_name_leaves_the_dropdown_but_history_stays(self, client):
        save(client, 'Cable Fly')
        assert 'Cable Fly' in options(client)

        r = client.post('/api/exercises/hide', json={'name': 'Cable Fly', 'hidden': True})
        assert r.status_code == 200
        assert 'Cable Fly' not in options(client)
        assert 'Cable Fly' in history_of(client, 'Cable Fly')
        listed = {e['name']: e for e in client.get('/api/exercises/manage').get_json()['exercises']}
        assert listed['Cable Fly']['hidden'] is True

    def test_unhide_brings_it_back(self, client):
        save(client, 'Cable Fly')
        client.post('/api/exercises/hide', json={'name': 'Cable Fly', 'hidden': True})
        client.post('/api/exercises/hide', json={'name': 'Cable Fly', 'hidden': False})
        assert 'Cable Fly' in options(client)

    def test_program_names_cannot_be_hidden(self, client):
        save(client, 'Chest Press')
        r = client.post('/api/exercises/hide', json={'name': 'Chest Press', 'hidden': True})
        assert r.status_code == 400 and r.get_json()['error'] == 'in_program'
        assert 'Chest Press' in options(client)

    def test_hidden_parts_of_a_hidden_either_or_name_leave_too(self, client):
        save(client, 'Leg Press or Sled Push')
        assert {'Leg Press', 'Sled Push'} <= set(options(client))
        client.post('/api/exercises/hide', json={'name': 'Leg Press or Sled Push', 'hidden': True})
        opts = options(client)
        assert not ({'Leg Press or Sled Push', 'Leg Press', 'Sled Push'} & set(opts))

    def test_hidden_list_survives_a_program_upload(self, client):
        save(client, 'Cable Fly')
        client.post('/api/exercises/hide', json={'name': 'Cable Fly', 'hidden': True})
        client.post('/api/program/upload',
                    data={'file': (io.BytesIO(PROGRAM.encode()), 'p.csv')},
                    content_type='multipart/form-data')
        assert 'Cable Fly' not in options(client)

    def test_invalid_requests_are_rejected(self, client):
        assert client.post('/api/exercises/hide', json={'name': 'X'}).status_code == 400
        assert client.post('/api/exercises/hide', json={'name': '', 'hidden': True}).status_code == 400
        assert client.post('/api/exercises/hide', json={'name': 'X', 'hidden': 'yes'}).status_code == 400


# --- rename -------------------------------------------------------------------

class TestRename:
    def test_rename_moves_sets_and_notes_everywhere(self, client):
        save(client, 'Bench Press (old)', note='felt strong', week=1, day=1)
        save(client, 'Bench Press (old)', week=1, day=2)
        r = rename(client, 'Bench Press (old)', 'Bench Press')
        assert r.status_code == 200
        body = r.get_json()
        assert body['sessions_affected'] == 2 and body['merge'] is False

        assert history_of(client, 'Bench Press (old)') == {}
        moved = history_of(client, 'Bench Press')['Bench Press']
        assert moved['sets'][0]['weight'] == 20
        names = [e['name'] for e in client.get('/api/exercises/manage').get_json()['exercises']]
        assert names == ['Bench Press']

    def test_note_text_moves_with_the_name(self, client):
        save(client, 'Old Name', note='keep elbows in')
        rename(client, 'Old Name', 'New Name')
        assert history_of(client, 'New Name')['New Name']['note'] == 'keep elbows in'

    def test_renaming_into_an_existing_name_merges_histories(self, client):
        save(client, 'Bench Press', weight=100, week=1, day=1)
        s2 = save(client, 'Bench Press (old)', weight=90, week=1, day=2)
        r = rename(client, 'Bench Press (old)', 'Bench Press')
        body = r.get_json()
        assert r.status_code == 200 and body['merge'] is True and body['target_sessions'] == 1
        # Latest session wins for Previous Performance, which is the renamed one
        assert history_of(client, 'Bench Press')['Bench Press']['sets'][0]['weight'] == 90
        listed = client.get('/api/exercises/manage').get_json()['exercises']
        assert [(e['name'], e['sessions']) for e in listed] == [('Bench Press', 2)]
        assert s2

    def test_dry_run_changes_nothing(self, client):
        save(client, 'Old Name')
        r = rename(client, 'Old Name', 'New Name', dry_run=True)
        assert r.status_code == 200 and r.get_json()['dry_run'] is True
        assert 'Old Name' in history_of(client, 'Old Name')
        assert history_of(client, 'New Name') == {}

    def test_new_name_spelling_matches_existing_name_ignoring_case(self, client):
        save(client, 'Bench Press')
        save(client, 'old bench', week=1, day=2)
        body = rename(client, 'old bench', 'bench   PRESS').get_json()
        assert body['to'] == 'Bench Press' and body['merge'] is True

    def test_new_name_matches_program_spelling_ignoring_case(self, client):
        save(client, 'rows')
        body = rename(client, 'rows', 'row machine').get_json()
        assert body['to'] == 'Row Machine'

    def test_whitespace_is_collapsed(self, client):
        save(client, 'Old Name')
        assert rename(client, 'Old Name', '  Pendlay    Row ').get_json()['to'] == 'Pendlay Row'

    def test_renaming_only_the_capitalization_is_allowed(self, client):
        save(client, 'cable fly')
        r = rename(client, 'cable fly', 'Cable Fly')
        assert r.status_code == 200 and r.get_json()['to'] == 'Cable Fly'

    def test_same_session_containing_both_names_blocks_the_merge(self, client):
        client.post('/api/sessions', json={
            'week': 1, 'day': 1,
            'sets': [
                {'exercise_name': 'Bench Press', 'set_number': 1, 'weight': 100, 'reps': 5},
                {'exercise_name': 'Bench Press (old)', 'set_number': 1, 'weight': 90, 'reps': 5},
            ],
            'notes': [],
        })
        r = rename(client, 'Bench Press (old)', 'Bench Press')
        assert r.status_code == 409
        body = r.get_json()
        assert body['error'] == 'conflict' and len(body['sessions']) == 1
        # nothing changed
        assert 'Bench Press (old)' in history_of(client, 'Bench Press (old)')

    def test_program_names_cannot_be_renamed(self, client):
        save(client, 'Chest Press')
        r = rename(client, 'Chest Press', 'Chest Press (old)')
        assert r.status_code == 400 and r.get_json()['error'] == 'in_program'
        assert 'Chest Press' in history_of(client, 'Chest Press')

    def test_unknown_name_is_not_found(self, client):
        assert rename(client, 'Nope', 'Something').status_code == 404

    def test_validation(self, client):
        save(client, 'Old Name')
        assert rename(client, 'Old Name', '').status_code == 400
        assert rename(client, 'Old Name', '   ').status_code == 400
        assert rename(client, 'Old Name', 'x' * 101).status_code == 400
        assert rename(client, 'Old Name', 'Old   Name').status_code == 400  # unchanged after cleanup
        assert client.post('/api/exercises/rename', json={'to': 'X'}).status_code == 400

    def test_renaming_a_hidden_name_clears_its_hidden_entry(self, client):
        save(client, 'Old Name')
        client.post('/api/exercises/hide', json={'name': 'Old Name', 'hidden': True})
        rename(client, 'Old Name', 'New Name')
        assert 'New Name' in options(client)
        with client.application.app_context():
            row = get_db().execute("SELECT value FROM app_state WHERE key = 'hidden_exercises'").fetchone()
            assert row is None

    def test_autosaved_dropdown_choice_follows_the_rename(self, client):
        save(client, 'Old Name')
        client.post('/api/state/save', json={'key': 'in_progress_workout:2:1', 'value': {
            'week': 2, 'day': 1, 'sets': {}, 'notes': {},
            'selected': {'Row Machine': 'Old Name', 'Chest Press': 'Chest Press'},
        }})
        rename(client, 'Old Name', 'New Name')
        value = client.get('/api/state/load', query_string={'key': 'in_progress_workout:2:1'}).get_json()['value']
        assert value['selected'] == {'Row Machine': 'New Name', 'Chest Press': 'Chest Press'}

    def test_rename_does_not_touch_other_sessions_data(self, client):
        save(client, 'Old Name', weight=55)
        save(client, 'Keep Me', weight=77, week=1, day=2)
        rename(client, 'Old Name', 'New Name')
        assert history_of(client, 'Keep Me')['Keep Me']['sets'][0]['weight'] == 77
        assert len(client.get('/api/sessions').get_json()['sessions']) == 2

    def test_export_reflects_the_rename(self, client):
        save(client, 'Old Name')
        rename(client, 'Old Name', 'New Name')
        csv_text = client.get('/api/sessions/export').get_data(as_text=True)
        assert 'New Name' in csv_text and 'Old Name' not in csv_text
