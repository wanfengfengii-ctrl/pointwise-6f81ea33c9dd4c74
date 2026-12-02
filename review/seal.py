from dataclasses import dataclass

from program.sessions import get_open_session
from quiet.bookref import QuietReferenceMissing, select_quiet_reference
from relay import ApiError, identifier, write_transaction
from review.books import bind_book, commit_book, find_show_book, reserve_seal_request
from review.completeness import collect_show_facts
from review.provenance import build_book_rows


@dataclass(frozen=True)
class SealResult:
    book_id: int | None
    missing: tuple[str, ...] = ()

    def public(self):
        if self.book_id is None:
            return {'status': 'pending', 'missing': list(self.missing)}
        return {'status': 'sealed', 'book_id': self.book_id}


def seal(connection, show_id, request_id, speech):
    identifier(request_id, 'request_id')
    with write_transaction(connection):
        session = get_open_session(connection, show_id)
        original = reserve_seal_request(connection, show_id, request_id)
        if original is not None:
            return SealResult(original)
        already_sealed = find_show_book(connection, show_id)
        if already_sealed is not None:
            bind_book(connection, request_id, already_sealed)
            return SealResult(already_sealed)
        facts = collect_show_facts(connection, session, speech)
        if facts.missing:
            return SealResult(None, facts.missing)
        rows = build_book_rows(session, facts)
        quiet_reference = None
        if session.quiet is not None:
            try:
                quiet_reference = select_quiet_reference(session.quiet, rows)
            except QuietReferenceMissing:
                raise ApiError(409, 'quiet_reference_missing')
        return SealResult(commit_book(connection, session, request_id, rows, quiet_reference))
