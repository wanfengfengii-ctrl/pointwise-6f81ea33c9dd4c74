from dataclasses import dataclass


@dataclass(frozen=True)
class PresetSelection:
    source_id: str
    preset: int
    request_id: str | None
    effective_beat: int | None


def install_schedule_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS background_plans (
            show_id INTEGER PRIMARY KEY REFERENCES shows(show_id),
            source_id TEXT NOT NULL REFERENCES background_sources(source_id),
            default_preset INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS preset_changes (
            sequence INTEGER PRIMARY KEY,
            show_id INTEGER NOT NULL REFERENCES background_plans(show_id),
            request_id TEXT NOT NULL,
            effective_beat INTEGER NOT NULL,
            preset INTEGER NOT NULL CHECK (preset BETWEEN 0 AND 100)
        );
        CREATE INDEX IF NOT EXISTS preset_effective_order
            ON preset_changes(show_id, effective_beat DESC, sequence DESC);
    ''')


def initialize_schedule(connection, show_id, revision):
    connection.execute('''INSERT INTO background_plans VALUES (?, ?, ?)
        ON CONFLICT(show_id) DO NOTHING''', (show_id, revision.source_id, revision.default_preset))


def append_preset(connection, show_id, request_id, beat, preset):
    connection.execute('''INSERT INTO preset_changes (show_id, request_id, effective_beat, preset)
        VALUES (?, ?, ?, ?)''', (show_id, request_id, beat, preset))


def preset_at(connection, show_id, beat):
    plan = connection.execute('SELECT * FROM background_plans WHERE show_id = ?', (show_id,)).fetchone()
    change = connection.execute('''SELECT request_id, effective_beat, preset FROM preset_changes
        WHERE show_id = ? AND effective_beat <= ?
        ORDER BY effective_beat DESC, sequence DESC LIMIT 1''', (show_id, beat)).fetchone()
    if change is None:
        return PresetSelection(plan['source_id'], plan['default_preset'], None, None)
    return PresetSelection(plan['source_id'], change['preset'], change['request_id'], change['effective_beat'])
