from dataclasses import dataclass

from speech.receipts import SpeechReceipt, check_replay, save_speech_result


@dataclass(frozen=True)
class EndBoundary:
    beat: int
    request_id: str


def install_ending_schema(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS speech_endings (
        sequence INTEGER PRIMARY KEY,
        show_id INTEGER NOT NULL,
        desk TEXT NOT NULL,
        beat INTEGER NOT NULL,
        request_id TEXT NOT NULL,
        UNIQUE (show_id, request_id),
        FOREIGN KEY (show_id, desk) REFERENCES speech_desks(show_id, desk)
    )''')
    connection.execute('CREATE INDEX IF NOT EXISTS ending_desk ON speech_endings(show_id, desk, beat)')


def find_effective_end(connection, desk, beat):
    row = connection.execute('''SELECT beat, request_id FROM speech_endings
        WHERE show_id = ? AND desk = ? AND beat <= ? ORDER BY sequence LIMIT 1''',
        (desk.show_id, desk.desk, beat)).fetchone()
    return None if row is None else EndBoundary(**dict(row))


def end_speech(connection, desk, beat, request_id):
    previous = check_replay(connection, desk, request_id, beat, 'end')
    if previous is not None:
        return previous
    connection.execute('INSERT INTO speech_endings (show_id, desk, beat, request_id) VALUES (?, ?, ?, ?)',
                       (desk.show_id, desk.desk, beat, request_id))
    return save_speech_result(connection, SpeechReceipt(desk.show_id, request_id, desk.desk, beat, 'end', 'ended'))
