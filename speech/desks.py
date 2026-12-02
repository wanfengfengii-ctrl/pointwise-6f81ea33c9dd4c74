from dataclasses import dataclass

from program.timeline import BeatRange, make_beat_range
from relay import ApiError, identifier, integer


@dataclass(frozen=True)
class Desk:
    show_id: int
    desk: str
    beats: BeatRange


def install_desk_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS speech_desks (
            show_id INTEGER NOT NULL,
            desk TEXT NOT NULL,
            first_beat INTEGER NOT NULL,
            last_beat INTEGER NOT NULL,
            PRIMARY KEY (show_id, desk)
        );
        CREATE TABLE IF NOT EXISTS quiet_beats (
            show_id INTEGER NOT NULL,
            desk TEXT NOT NULL,
            beat INTEGER NOT NULL,
            source TEXT NOT NULL,
            request_id TEXT,
            PRIMARY KEY (show_id, desk, beat),
            FOREIGN KEY (show_id, desk) REFERENCES speech_desks(show_id, desk)
        );
    ''')


def register_desks(connection, show_id, first, last, desks):
    integer(show_id, 'show_id')
    beats = make_beat_range(first, last)
    if not isinstance(desks, list) or len(desks) != 2:
        raise ApiError(400, 'two_desks_required')
    first_desk, second_desk = (identifier(desk, 'desk') for desk in desks)
    if first_desk == second_desk:
        raise ApiError(400, 'desks_must_be_distinct')
    wanted = sorted((desk, beats.first, beats.last) for desk in (first_desk, second_desk))
    existing = [tuple(row) for row in connection.execute('''SELECT desk, first_beat, last_beat
        FROM speech_desks WHERE show_id = ? ORDER BY desk''', (show_id,))]
    if existing and existing != wanted:
        raise ApiError(409, 'desk_registration_conflict')
    if not existing:
        connection.executemany('INSERT INTO speech_desks VALUES (?, ?, ?, ?)',
                               [(show_id, *entry) for entry in wanted])


def load_desk(connection, show_id, desk):
    integer(show_id, 'show_id')
    identifier(desk, 'desk')
    row = connection.execute('SELECT * FROM speech_desks WHERE show_id = ? AND desk = ?', (show_id, desk)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_desk')
    return Desk(show_id, desk, make_beat_range(row['first_beat'], row['last_beat']))
