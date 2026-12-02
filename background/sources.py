from dataclasses import dataclass

from relay import ApiError, identifier


@dataclass(frozen=True)
class BackgroundSource:
    source_id: str
    label: str
    default_preset: int


def validate_gain_value(value, field='preset'):
    if type(value) is not int or not 0 <= value <= 100:
        raise ApiError(400, f'invalid_{field}')
    return value


def install_source_schema(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS background_sources (
        source_id TEXT PRIMARY KEY,
        label TEXT NOT NULL,
        default_preset INTEGER NOT NULL CHECK (default_preset BETWEEN 0 AND 100)
    )''')


def get_source(connection, source_id):
    identifier(source_id, 'source_id')
    row = connection.execute('SELECT * FROM background_sources WHERE source_id = ?', (source_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_background_source')
    return BackgroundSource(**dict(row))


def seed_missing_sources(connection, entries):
    for entry in entries:
        source_id = identifier(entry.get('source_id'), 'source_id')
        label = identifier(entry.get('label'), 'label')
        preset = validate_gain_value(entry.get('default_preset'))
        connection.execute('''INSERT INTO background_sources VALUES (?, ?, ?)
            ON CONFLICT(source_id) DO NOTHING''', (source_id, label, preset))
