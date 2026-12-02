from dataclasses import asdict
from enum import StrEnum

from mix.output import read_background_receipt
from program.sessions import get_open_session
from relay import ApiError, Unavailable, identifier, write_transaction


class ReceiptKind(StrEnum):
    BACKGROUND = 'background'
    SPEECH = 'speech'


def install_ingress_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS speech_submissions (
            show_id INTEGER NOT NULL REFERENCES shows(show_id),
            request_id TEXT NOT NULL,
            desk TEXT NOT NULL,
            beat INTEGER NOT NULL,
            action TEXT NOT NULL,
            PRIMARY KEY (show_id, request_id)
        );
        CREATE INDEX IF NOT EXISTS submitted_deliveries
            ON speech_submissions(show_id, desk, beat, request_id) WHERE action = 'deliver';
    ''')


def route_speech_action(connection, body, speech):
    request_id = identifier(body.get('request_id'), 'request_id')
    action = body.get('action')
    if action not in ('deliver', 'end'):
        raise ApiError(400, 'invalid_speech_action')
    with write_transaction(connection):
        show = get_open_session(connection, body.get('show_id'))
        desk = identifier(body.get('desk'), 'desk')
        if desk not in show.revision.desks:
            raise ApiError(404, 'unknown_desk')
        beat = show.revision.beats.require(body.get('beat'))
        signature = (desk, beat, action)
        connection.execute('''INSERT INTO speech_submissions VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(show_id, request_id) DO NOTHING''', (show.show_id, request_id, *signature))
        existing = connection.execute('''SELECT desk, beat, action FROM speech_submissions
            WHERE show_id = ? AND request_id = ?''', (show.show_id, request_id)).fetchone()
        if tuple(existing) != signature:
            raise ApiError(409, 'speech_request_conflict')
    request = {'show_id': show.show_id, 'request_id': request_id, 'desk': desk, 'beat': beat, 'action': action}
    if action == 'deliver':
        from quiet.speech_flow import guard_delivery
        disposition, pending_payload = guard_delivery(connection, show, request, speech)
        if disposition == 'pending':
            return pending_payload
    try:
        return {'status': 'confirmed', **asdict(speech.submit(request))}
    except Unavailable:
        return {'status': 'pending', **request}


def submitted_deliveries(connection, show_id, desk, beat):
    rows = connection.execute('''SELECT request_id FROM speech_submissions
        WHERE show_id = ? AND desk = ? AND beat = ? AND action = 'deliver' ORDER BY request_id''',
        (show_id, desk, beat))
    return [row['request_id'] for row in rows]


def lookup_receipt(connection, show_id, kind, request_id, speech):
    get_open_session(connection, show_id)
    identifier(request_id, 'request_id')
    if kind == ReceiptKind.BACKGROUND:
        beat, receipt = read_background_receipt(connection, show_id, request_id)
        if receipt is None:
            return {'status': 'pending', 'show_id': show_id, 'beat': beat, 'request_id': request_id}
        return {'status': 'played', **asdict(receipt)}
    if kind != ReceiptKind.SPEECH:
        raise ApiError(400, 'invalid_receipt_kind')
    known = connection.execute('SELECT * FROM speech_submissions WHERE show_id = ? AND request_id = ?',
                               (show_id, request_id)).fetchone()
    if known is None:
        raise ApiError(404, 'unknown_receipt')
    try:
        receipt = speech.read_original(show_id, request_id)
    except Unavailable:
        return {'status': 'pending', **dict(known)}
    except ApiError as error:
        if error.status != 404:
            raise
        return {'status': 'pending', **dict(known)}
    return {'status': 'confirmed', **asdict(receipt)}
