from dataclasses import asdict, dataclass
import json

from relay import ApiError


@dataclass(frozen=True)
class SealedBook:
    book_id: int
    content: dict


def install_book_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS books (
            book_id INTEGER PRIMARY KEY,
            show_id INTEGER NOT NULL UNIQUE REFERENCES shows(show_id),
            snapshot TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS seal_requests (
            request_id TEXT PRIMARY KEY,
            show_id INTEGER NOT NULL REFERENCES shows(show_id),
            book_id INTEGER REFERENCES books(book_id)
        );
    ''')


def find_seal_request(connection, request_id):
    return connection.execute('SELECT show_id, book_id FROM seal_requests WHERE request_id = ?', (request_id,)).fetchone()


def reserve_seal_request(connection, show_id, request_id):
    existing = find_seal_request(connection, request_id)
    if existing is None:
        connection.execute('INSERT INTO seal_requests (request_id, show_id) VALUES (?, ?)', (request_id, show_id))
        return None
    if existing['show_id'] != show_id:
        raise ApiError(409, 'seal_request_conflict')
    return existing['book_id']


def find_show_book(connection, show_id):
    row = connection.execute('SELECT book_id FROM books WHERE show_id = ?', (show_id,)).fetchone()
    return None if row is None else row['book_id']


def bind_book(connection, request_id, book_id):
    connection.execute('UPDATE seal_requests SET book_id = ? WHERE request_id = ?', (book_id, request_id))


def commit_book(connection, session, request_id, rows, quiet_reference=None):
    content = {'show_id': session.show_id, 'revision': session.revision.public(),
               'seal_request_id': request_id, 'beats': [asdict(row) for row in rows]}
    if quiet_reference is not None:
        content['quiet_reference'] = quiet_reference
    serialized = json.dumps(content, ensure_ascii=True, sort_keys=True)
    cursor = connection.execute('INSERT INTO books (show_id, snapshot) VALUES (?, ?)',
                                (session.show_id, serialized))
    bind_book(connection, request_id, cursor.lastrowid)
    return cursor.lastrowid


def read_book_snapshot(connection, book_id):
    row = connection.execute('SELECT snapshot FROM books WHERE book_id = ?', (book_id,)).fetchone()
    return None if row is None else SealedBook(book_id, json.loads(row['snapshot']))
