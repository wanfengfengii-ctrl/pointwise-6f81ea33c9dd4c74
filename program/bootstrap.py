import json
from pathlib import Path

from background.sources import seed_missing_sources
from program.revisions import publish
from program.sessions import open_show
from relay import ApiError, identifier, write_transaction


EXAMPLE_PATH = Path(__file__).resolve().parents[1] / 'samples' / 'lecture.json'


def load_example_manifest():
    return json.loads(EXAMPLE_PATH.read_text(encoding='utf-8'))


def install_example_schema(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS example_bindings (
        example_id TEXT PRIMARY KEY,
        revision_id INTEGER NOT NULL REFERENCES fixed_revisions(revision_id),
        show_id INTEGER UNIQUE REFERENCES shows(show_id)
    )''')


def seed_missing_examples(connection, manifest, register, example_ids=None):
    examples = {entry['example_id']: entry['publication'] for entry in manifest['examples']}
    selected = list(examples) if example_ids is None else example_ids
    if not isinstance(selected, list):
        raise ApiError(400, 'invalid_example_ids')
    for value in selected:
        if identifier(value, 'example_id') not in examples:
            raise ApiError(404, 'unknown_example')
    with write_transaction(connection):
        seed_missing_sources(connection, manifest['sources'])
        for example_id in dict.fromkeys(selected):
            row = connection.execute('SELECT 1 FROM example_bindings WHERE example_id = ?', (example_id,)).fetchone()
            if row is None:
                revision = publish(connection, examples[example_id])
                connection.execute('INSERT INTO example_bindings (example_id, revision_id) VALUES (?, ?)',
                                   (example_id, revision.revision_id))
    bindings = []
    pending = False
    for example_id in dict.fromkeys(selected):
        row = connection.execute('SELECT * FROM example_bindings WHERE example_id = ?', (example_id,)).fetchone()
        session = open_show(connection, row['revision_id'], example_id, register, namespace='example')
        if session is None:
            pending = True
            bindings.append({'example_id': example_id, 'status': 'pending'})
            continue
        with write_transaction(connection):
            connection.execute('UPDATE example_bindings SET show_id = ? WHERE example_id = ? AND show_id IS NULL',
                               (session.show_id, example_id))
        bindings.append({'example_id': example_id, **session.public()})
    return {'status': 'pending' if pending else 'ready', 'examples': bindings}
