import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer

from background.fader import install_fader_schema
from background.schedule import install_schedule_schema
from background.sources import install_source_schema, seed_missing_sources
from mix.output import install_output_schema
from mix.progression import advance
from mix.receipts import install_ingress_schema, lookup_receipt, route_speech_action
from program.bootstrap import install_example_schema, load_example_manifest, seed_missing_examples
from program.revisions import install_revision_schema, publish
from program.sessions import install_session_schema, open_show
from quiet.config import UNSET, install_quiet_schema
from quiet.gain_flow import handle_gain_request
from relay import ApiError, Unavailable, connect, make_json_handler, post_json, write_transaction
from review.books import install_book_schema
from review.readback import read_seal
from review.seal import seal
from speech.delivery import BeatSpeech
from speech.receipts import SpeechReceipt


class SpeechClient:
    def __init__(self, port):
        self.port = port

    def _call(self, route, body):
        status, data = post_json(self.port, route, body)
        if status in (502, 503, 504):
            raise Unavailable()
        if status != 200:
            raise ApiError(status, data['error'])
        return data

    def register_show(self, show_id, revision):
        self._call('/internal/register', {'show_id': show_id, 'first_beat': revision.beats.first,
                                         'last_beat': revision.beats.last, 'desks': list(revision.desks)})

    def submit(self, body):
        return SpeechReceipt(**self._call('/internal/action', body))

    def read_original(self, show_id, request_id):
        return SpeechReceipt(**self._call('/internal/receipt', {'show_id': show_id, 'request_id': request_id}))

    def read_normal_beat(self, show_id, desk, beat, submitted_ids):
        body = {'show_id': show_id, 'desk': desk, 'beat': beat, 'submitted_ids': submitted_ids}
        try:
            return BeatSpeech(**self._call('/internal/beat', body))
        except Unavailable:
            return BeatSpeech(show_id, desk, beat, 'pending', None, None)


def make_service_handler(db_path, speech):
    def dispatch(route, body):
        show_id = body.get('show_id')
        request_id = body.get('request_id')
        beat = body.get('beat')
        with closing(connect(db_path)) as connection:
            if route == '/publish':
                with write_transaction(connection):
                    return publish(connection, body).public()
            if route == '/open':
                session = open_show(connection, body.get('revision_id'), request_id,
                                     speech.register_show,
                                     quiet_pair=body.get('quiet_pair', UNSET))
                return {'status': 'pending'} if session is None else session.public()
            if route == '/examples/seed':
                return seed_missing_examples(connection, load_example_manifest(), speech.register_show,
                                             body.get('example_ids'))
            if route == '/gain':
                return handle_gain_request(connection, show_id, request_id, beat,
                                          body.get('preset'), speech)
            if route == '/speech/actions':
                return route_speech_action(connection, body, speech)
            if route == '/advance':
                return advance(connection, show_id, beat, request_id, speech).public()
            if route == '/receipts':
                return lookup_receipt(connection, show_id, body.get('kind'), request_id, speech)
            if route == '/seal':
                return seal(connection, show_id, request_id, speech).public()
            if route == '/books/read':
                return read_seal(connection, body.get('book_id'))
            raise ApiError(404, 'unknown_route')
    return make_json_handler(dispatch)


def serve_mix(db_path, speech_port, port=0):
    with closing(connect(db_path)) as connection:
        install_source_schema(connection)
        install_revision_schema(connection)
        install_session_schema(connection)
        install_quiet_schema(connection)
        install_schedule_schema(connection)
        install_fader_schema(connection)
        install_output_schema(connection)
        install_ingress_schema(connection)
        install_book_schema(connection)
        install_example_schema(connection)
        with write_transaction(connection):
            seed_missing_sources(connection, load_example_manifest()['sources'])
    return ThreadingHTTPServer(('127.0.0.1', port), make_service_handler(db_path, SpeechClient(speech_port)))


def main():
    parser = argparse.ArgumentParser(description='Run the lecture broadcast service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--speech-port', type=int, required=True)
    args = parser.parse_args()
    with serve_mix(args.db, args.speech_port, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
