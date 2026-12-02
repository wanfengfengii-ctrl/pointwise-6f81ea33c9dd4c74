from dataclasses import dataclass

from background.schedule import initialize_schedule
from program.revisions import FixedRevision, get_revision
from quiet.config import (UNSET, assert_initial_reference, load_quiet_config,
                          parse_quiet_pair, save_quiet_config)
from relay import ApiError, Unavailable, identifier, integer, write_transaction


@dataclass(frozen=True)
class OpenSession:
    show_id: int
    revision: FixedRevision
    quiet: object | None = None

    def public(self):
        return {'status': 'open', 'show_id': self.show_id, **self.revision.public(),
                'initial_beat': self.revision.beats.first}


def install_session_schema(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS shows (
        show_id INTEGER PRIMARY KEY,
        revision_id INTEGER NOT NULL REFERENCES fixed_revisions(revision_id),
        request_namespace TEXT NOT NULL,
        request_id TEXT NOT NULL,
        ready INTEGER NOT NULL DEFAULT 0,
        UNIQUE (request_namespace, request_id)
    )''')


def open_show(connection, revision_id, request_id, register, *, namespace='operator',
              quiet_pair=UNSET):
    integer(revision_id, 'revision_id')
    identifier(request_id, 'request_id')
    with write_transaction(connection):
        row = connection.execute('''SELECT * FROM shows WHERE request_namespace = ? AND request_id = ?''',
                                 (namespace, request_id)).fetchone()
        if row is not None and row['revision_id'] != revision_id:
            raise ApiError(409, 'open_request_conflict')
        revision = get_revision(connection, revision_id)
        spec = parse_quiet_pair(quiet_pair, revision)
        if row is None:
            cursor = connection.execute('''INSERT INTO shows (revision_id, request_namespace, request_id)
                VALUES (?, ?, ?)''', (revision_id, namespace, request_id))
            show_id = cursor.lastrowid
            if spec is not None:
                save_quiet_config(connection, show_id, spec)
        else:
            show_id = row['show_id']
            existing_quiet = load_quiet_config(connection, show_id)
            if (existing_quiet is None) != (spec is None):
                # 开场号绑定是否启用保护及其参数，改参一律 409。
                raise ApiError(409, 'open_request_conflict')
            if spec is not None and (existing_quiet.first_beat != spec.first_beat
                                      or existing_quiet.reference_preset != spec.reference_preset):
                raise ApiError(409, 'open_request_conflict')
            if row['ready']:
                return OpenSession(show_id, revision, quiet=existing_quiet)
        initialize_schedule(connection, show_id, revision)
        if spec is not None and row is None:
            # 参数错误已在解析阶段拒绝；初始无合格档在此回滚整笔开场。
            assert_initial_reference(connection, show_id, spec)
    try:
        register(show_id, revision)
    except Unavailable:
        return None
    with write_transaction(connection):
        connection.execute('UPDATE shows SET ready = 1 WHERE show_id = ?', (show_id,))
    return OpenSession(show_id, revision, quiet=spec)


def get_open_session(connection, show_id):
    integer(show_id, 'show_id')
    row = connection.execute('SELECT * FROM shows WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_show')
    if not row['ready']:
        raise ApiError(409, 'show_preparing')
    return OpenSession(show_id, get_revision(connection, row['revision_id']),
                       quiet=load_quiet_config(connection, show_id))
