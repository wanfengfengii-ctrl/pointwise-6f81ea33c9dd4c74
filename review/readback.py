from relay import ApiError, integer
from review.books import read_book_snapshot


def read_seal(connection, book_id):
    integer(book_id, 'book_id')
    snapshot = read_book_snapshot(connection, book_id)
    if snapshot is None:
        raise ApiError(404, 'unknown_book')
    return {'book_id': snapshot.book_id, **snapshot.content}
