from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler
import json
import sqlite3
from threading import Thread


class ApiError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


class Unavailable(Exception):
    pass


def identifier(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, f'invalid_{field}')
    return value


def integer(value, field):
    if type(value) is not int or not -(2**63) <= value < 2**63:
        raise ApiError(400, f'invalid_{field}')
    return value


def connect(path):
    connection = sqlite3.connect(path, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


@contextmanager
def write_transaction(connection):
    connection.execute('BEGIN IMMEDIATE')
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def send_json(handler, status, payload):
    body = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def make_json_handler(dispatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError('invalid body length')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('JSON object required')
            except (ValueError, UnicodeError):
                send_json(self, 400, {'error': 'invalid_json_object'})
                return
            try:
                result = dispatch(self.path, body)
            except ApiError as error:
                send_json(self, error.status, {'error': error.code})
                return
            except sqlite3.OperationalError as error:
                if getattr(error, 'sqlite_errorcode', None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    send_json(self, 503, {'error': 'database_busy'})
                    return
                raise
            send_json(self, 202 if result.get('status') == 'pending' else 200, result)

        def log_message(self, format, *args):
            pass

    return Handler


def post_json(port, route, payload):
    connection = HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        connection.request('POST', route, json.dumps(payload, allow_nan=False),
                           {'Content-Type': 'application/json'})
        response = connection.getresponse()
        data = json.loads(response.read())
        if not isinstance(data, dict):
            raise ValueError('JSON object required')
        return response.status, data
    except (OSError, HTTPException, ValueError) as error:
        raise Unavailable() from error
    finally:
        connection.close()


@contextmanager
def running(server):
    with server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()
