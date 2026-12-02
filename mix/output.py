from dataclasses import astuple, dataclass

from relay import ApiError


@dataclass(frozen=True)
class BackgroundReceipt:
    show_id: int
    beat: int
    receipt_id: str
    source_id: str
    preset: int
    limit: int
    gain: int
    preset_request_id: str | None


def install_output_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS background_beats (
            show_id INTEGER NOT NULL REFERENCES shows(show_id),
            beat INTEGER NOT NULL,
            receipt_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            preset INTEGER NOT NULL,
            gain_limit INTEGER NOT NULL,
            gain INTEGER NOT NULL,
            preset_request_id TEXT,
            PRIMARY KEY (show_id, beat),
            UNIQUE (show_id, receipt_id)
        );
        CREATE TABLE IF NOT EXISTS advance_requests (
            show_id INTEGER NOT NULL REFERENCES shows(show_id),
            request_id TEXT NOT NULL,
            beat INTEGER NOT NULL,
            PRIMARY KEY (show_id, request_id)
        );
    ''')


def bind_advance_request(connection, show_id, beat, request_id):
    connection.execute('''INSERT INTO advance_requests VALUES (?, ?, ?)
        ON CONFLICT(show_id, request_id) DO NOTHING''', (show_id, request_id, beat))
    existing = connection.execute('SELECT beat FROM advance_requests WHERE show_id = ? AND request_id = ?',
                                  (show_id, request_id)).fetchone()
    if existing['beat'] != beat:
        raise ApiError(409, 'advance_request_conflict')


def get_background_beat(connection, show_id, beat):
    row = connection.execute('SELECT * FROM background_beats WHERE show_id = ? AND beat = ?',
                             (show_id, beat)).fetchone()
    return None if row is None else BackgroundReceipt(*row)


def commit_background_beat(connection, receipt):
    connection.execute('INSERT INTO background_beats VALUES (?, ?, ?, ?, ?, ?, ?, ?)', astuple(receipt))
    return receipt


def read_background_receipt(connection, show_id, request_id):
    row = connection.execute('SELECT beat FROM advance_requests WHERE show_id = ? AND request_id = ?',
                             (show_id, request_id)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_receipt')
    return row['beat'], get_background_beat(connection, show_id, row['beat'])


def list_background_beats(connection, show_id):
    rows = connection.execute('SELECT * FROM background_beats WHERE show_id = ? ORDER BY beat', (show_id,))
    return tuple(BackgroundReceipt(*row) for row in rows)
