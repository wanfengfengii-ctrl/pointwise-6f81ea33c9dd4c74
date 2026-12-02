"""保护对配置、开场参数校验与待办绑定。"""
from dataclasses import dataclass
import json

from background.sources import validate_gain_value
from relay import ApiError, integer

# 调用方未提供 quiet_pair 字段时使用的哨兵；显式 null 属于参数错误。
UNSET = object()


@dataclass(frozen=True)
class QuietPairConfig:
    first_beat: int
    reference_preset: int

    def pair_beats(self):
        """被保护的相邻两拍：``first_beat`` 与紧接的下一拍。"""
        return (self.first_beat, self.first_beat + 1)

    def canonical(self):
        return {'first_beat': self.first_beat, 'reference_preset': self.reference_preset}


def install_quiet_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS quiet_pair_config (
            show_id INTEGER PRIMARY KEY REFERENCES shows(show_id),
            first_beat INTEGER NOT NULL,
            reference_preset INTEGER NOT NULL CHECK (reference_preset BETWEEN 0 AND 100)
        );
        CREATE TABLE IF NOT EXISTS quiet_pending_requests (
            show_id INTEGER NOT NULL REFERENCES shows(show_id),
            kind TEXT NOT NULL CHECK (kind IN ('gain')),
            request_id TEXT NOT NULL,
            beat INTEGER NOT NULL,
            params TEXT NOT NULL,
            created_seq INTEGER PRIMARY KEY AUTOINCREMENT,
            UNIQUE (show_id, kind, request_id)
        );
    ''')


def parse_quiet_pair(value, revision):
    """解析并校验 ``/open`` 的 ``quiet_pair`` 参数。

    ``UNSET`` 表示请求未携带该字段，返回 ``None``（普通开场）。
    其余任何不符合契约的值抛出 400。
    """
    if value is UNSET:
        return None
    if not isinstance(value, dict):
        raise ApiError(400, 'invalid_quiet_pair')
    if 'first_beat' not in value or 'reference_preset' not in value:
        raise ApiError(400, 'invalid_quiet_pair')
    first_beat = integer(value['first_beat'], 'first_beat')
    reference_preset = validate_gain_value(value['reference_preset'], 'reference_preset')
    # 两拍都须在固定稿拍界内（拍界包含首末拍）。
    revision.beats.require(first_beat)
    revision.beats.require(first_beat + 1)
    return QuietPairConfig(first_beat=first_beat, reference_preset=reference_preset)


def assert_initial_reference(connection, show_id, config):
    """初始至少一拍的开场原设须等于参考档。

    开场时尚无任何调档，两拍原设即背景计划默认档；这里仍按调度表
    实际选择核对，语义与“开场原设”一致。
    """
    from background.schedule import preset_at

    for beat in config.pair_beats():
        if preset_at(connection, show_id, beat).preset == config.reference_preset:
            return
    raise ApiError(400, 'quiet_reference_not_at_open')


def save_quiet_config(connection, show_id, config):
    connection.execute('''INSERT INTO quiet_pair_config (show_id, first_beat, reference_preset)
        VALUES (?, ?, ?)''', (show_id, config.first_beat, config.reference_preset))


def load_quiet_config(connection, show_id):
    row = connection.execute('''SELECT first_beat, reference_preset FROM quiet_pair_config
        WHERE show_id = ?''', (show_id,)).fetchone()
    if row is None:
        return None
    return QuietPairConfig(row['first_beat'], row['reference_preset'])


def canonical_params(params):
    return json.dumps(params, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


def upsert_pending_gain(connection, show_id, request_id, beat, params):
    connection.execute('''INSERT INTO quiet_pending_requests (show_id, kind, request_id, beat, params)
        VALUES (?, 'gain', ?, ?, ?)
        ON CONFLICT(show_id, kind, request_id) DO UPDATE SET beat = excluded.beat, params = excluded.params''',
                       (show_id, request_id, beat, canonical_params(params)))


def get_pending_gain(connection, show_id, request_id):
    row = connection.execute('''SELECT beat, params FROM quiet_pending_requests
        WHERE show_id = ? AND kind = 'gain' AND request_id = ?''',
                             (show_id, request_id)).fetchone()
    return None if row is None else {'beat': row['beat'], 'params': row['params']}


def delete_pending_gain(connection, show_id, request_id):
    connection.execute('''DELETE FROM quiet_pending_requests
        WHERE show_id = ? AND kind = 'gain' AND request_id = ?''', (show_id, request_id))
