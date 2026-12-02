from contextlib import ExitStack
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mix.service import serve_mix
from relay import post_json, running, send_json
from speech.service import serve_speech


@dataclass
class HeldTraffic:
    gate: 'SpeechGate'
    route: str
    keys: dict
    mode: str
    retained: list = field(default_factory=list)
    active: bool = True

    def matches(self, route, body):
        return self.active and route == self.route and all(body.get(key) == value for key, value in self.keys.items())

    def release(self):
        self.active = False
        if self.mode == 'request':
            return [post_json(self.gate.target, self.route, body) for body in self.retained]
        return list(self.retained)


class SpeechGate:
    def __init__(self, target):
        self.target = target
        self.rules = []

    def hold(self, route, mode, **keys):
        if mode not in ('request', 'response'):
            raise ValueError(mode)
        rule = HeldTraffic(self, route, keys, mode)
        self.rules.append(rule)
        return rule

    def server(self):
        gate = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                rule = next((item for item in gate.rules if item.matches(self.path, body)), None)
                if rule is not None and rule.mode == 'request':
                    rule.retained.append(body)
                    return
                response = post_json(gate.target, self.path, body)
                if rule is not None:
                    rule.retained.append(response)
                    return
                send_json(self, *response)

            def log_message(self, format, *args):
                pass

        return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


class BroadcastSite:
    def __init__(self, directory):
        self.speech_db = Path(directory) / 'speech.sqlite3'
        self.mix_db = Path(directory) / 'mix.sqlite3'
        self.servers = None
        self.start()

    def start(self):
        with ExitStack() as stack:
            speech_port = stack.enter_context(running(serve_speech(self.speech_db)))
            self.gate = SpeechGate(speech_port)
            gate_port = stack.enter_context(running(self.gate.server()))
            self.port = stack.enter_context(running(serve_mix(self.mix_db, gate_port)))
            self.servers = stack.pop_all()

    def close(self):
        if self.servers is not None:
            self.servers.close()
            self.servers = None

    def restart(self):
        self.close()
        self.start()

    def call(self, route, body, status=200):
        actual_status, result = post_json(self.port, route, body)
        if actual_status != status:
            raise AssertionError(f'{route} {body}: expected HTTP {status}, got {actual_status} {result}')
        return result

    def publish(self, **overrides):
        return self.call('/publish', {'program_id': 'lecture', 'source_id': 'hall', 'first_beat': 1,
                                      'last_beat': 5, 'limit': 20, **overrides})

    def show(self, **overrides):
        revision = self.publish(**overrides)['revision_id']
        return self.call('/open', {'revision_id': revision, 'request_id': f'open-{revision}'})['show_id']

    def gain(self, show_id, beat, preset, request_id, status=200):
        return self.call('/gain', dict(show_id=show_id, beat=beat, preset=preset, request_id=request_id), status)

    def act(self, show_id, desk, beat, request_id, action='deliver', status=200):
        return self.call('/speech/actions', dict(show_id=show_id, desk=desk, beat=beat, request_id=request_id,
                                                 action=action), status)

    def advance(self, show_id, beat, request_id=None, status=200):
        return self.call('/advance', dict(show_id=show_id, beat=beat, request_id=request_id), status)

    def receipt(self, show_id, kind, request_id, status=200):
        return self.call('/receipts', dict(show_id=show_id, kind=kind, request_id=request_id), status)

    def seal(self, show_id, request_id='seal-lecture', status=200):
        return self.call('/seal', dict(show_id=show_id, request_id=request_id), status)

    def book(self, book_id, status=200):
        return self.call('/books/read', {'book_id': book_id}, status)


def overlap(site, show_id, *, ordered_faders=False):
    played = [site.advance(show_id, 1, 'bg1')]
    site.act(show_id, 'A', 2, 'A2')
    played.append(site.advance(show_id, 2, 'bg2'))
    site.act(show_id, 'A', 3, 'A3')
    site.act(show_id, 'B', 3, 'B3')
    if ordered_faders:
        site.gain(show_id, 5, 45, 'gain5')
        site.gain(show_id, 3, 55, 'gain3')
    else:
        site.gain(show_id, 4, 45, 'gain4')
    played.append(site.advance(show_id, 3, 'bg3'))
    site.act(show_id, 'A', 4, 'A-end', 'end')
    site.act(show_id, 'B', 4, 'B4')
    played.append(site.advance(show_id, 4, 'bg4'))
    site.act(show_id, 'B', 5, 'B-end', 'end')
    played.append(site.advance(show_id, 5, 'bg5'))
    return played


class HttpCase(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory(prefix='lecture-test-'))
        self.site = BroadcastSite(self.directory)
        self.addCleanup(self.site.close)

    def scenario(self, case_id, inputs, expected, actual, downstream_expected, downstream_actual, paths, oracle):
        self.assertEqual(actual, expected, case_id)
        self.assertEqual(downstream_actual, downstream_expected, case_id)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': paths, 'oracle': oracle,
        }, ensure_ascii=False))
