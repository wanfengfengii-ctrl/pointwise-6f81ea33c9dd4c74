import argparse
from contextlib import closing
from dataclasses import asdict
from http.server import ThreadingHTTPServer

from relay import ApiError, connect, identifier, make_json_handler, write_transaction
from speech.delivery import accept_delivery, read_beat_deliveries
from speech.desks import install_desk_schema, load_desk, register_desks
from speech.endings import end_speech, install_ending_schema
from speech.receipts import install_speech_receipt_schema, read_speech_receipt


def dispatch_speech_action(connection, body):
    action = body.get('action')
    if action not in ('deliver', 'end'):
        raise ApiError(400, 'invalid_speech_action')
    desk = load_desk(connection, body.get('show_id'), body.get('desk'))
    beat = desk.beats.require(body.get('beat'))
    request_id = identifier(body.get('request_id'), 'request_id')
    operation = accept_delivery if action == 'deliver' else end_speech
    return operation(connection, desk, beat, request_id)


def make_speech_handler(db_path):
    def dispatch(route, body):
        with closing(connect(db_path)) as connection:
            if route == '/internal/receipt':
                return asdict(read_speech_receipt(connection, body.get('show_id'), body.get('request_id')))
            with write_transaction(connection):
                if route == '/internal/register':
                    register_desks(connection, body.get('show_id'), body.get('first_beat'),
                                   body.get('last_beat'), body.get('desks'))
                    return {'status': 'registered'}
                if route == '/internal/action':
                    return asdict(dispatch_speech_action(connection, body))
                if route == '/internal/beat':
                    desk = load_desk(connection, body.get('show_id'), body.get('desk'))
                    beat = desk.beats.require(body.get('beat'))
                    ids = body.get('submitted_ids')
                    if not isinstance(ids, list):
                        raise ApiError(400, 'invalid_submitted_ids')
                    submitted = [identifier(value, 'request_id') for value in ids]
                    return asdict(read_beat_deliveries(connection, desk, beat, submitted))
                raise ApiError(404, 'unknown_route')
    return make_json_handler(dispatch)


def serve_speech(db_path, port=0):
    with closing(connect(db_path)) as connection:
        install_desk_schema(connection)
        install_speech_receipt_schema(connection)
        install_ending_schema(connection)
    return ThreadingHTTPServer(('127.0.0.1', port), make_speech_handler(db_path))


def main():
    parser = argparse.ArgumentParser(description='Run the lecture speech desk service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    with serve_speech(args.db, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
