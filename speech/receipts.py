from dataclasses import astuple, dataclass

from relay import ApiError, identifier, integer


@dataclass(frozen=True)
class SpeechReceipt:
    show_id: int
    request_id: str
    desk: str
    beat: int
    action: str
    outcome: str
    reason: str | None = None


def install_speech_receipt_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS speech_requests (
            show_id INTEGER NOT NULL,
            request_id TEXT NOT NULL,
            desk TEXT NOT NULL,
            beat INTEGER NOT NULL,
            action TEXT NOT NULL,
            outcome TEXT NOT NULL,
            reason TEXT,
            PRIMARY KEY (show_id, request_id),
            FOREIGN KEY (show_id, desk) REFERENCES speech_desks(show_id, desk)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_speech_per_beat
            ON speech_requests(show_id, desk, beat) WHERE action = 'deliver' AND outcome = 'sent';
    ''')


def find_speech_request(connection, show_id, request_id):
    row = connection.execute('SELECT * FROM speech_requests WHERE show_id = ? AND request_id = ?',
                             (show_id, request_id)).fetchone()
    return None if row is None else SpeechReceipt(**dict(row))


def check_replay(connection, desk, request_id, beat, action):
    existing = find_speech_request(connection, desk.show_id, request_id)
    if existing is not None and (existing.desk, existing.beat, existing.action) != (desk.desk, beat, action):
        raise ApiError(409, 'speech_request_conflict')
    return existing


def save_speech_result(connection, receipt):
    connection.execute('INSERT INTO speech_requests VALUES (?, ?, ?, ?, ?, ?, ?)', astuple(receipt))
    return receipt


def read_speech_receipt(connection, show_id, request_id):
    integer(show_id, 'show_id')
    identifier(request_id, 'request_id')
    result = find_speech_request(connection, show_id, request_id)
    if result is None:
        raise ApiError(404, 'unknown_receipt')
    return result
