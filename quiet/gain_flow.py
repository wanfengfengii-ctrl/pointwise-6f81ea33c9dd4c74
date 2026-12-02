"""``/gain`` 在保护场中的办理流程。

普通场直接复用 ``background.fader.set_gain``，行为与原来完全一致。
保护场在原规则（参数、拍界、已播拒调、同号同参复领/异参 409）之上
加入双拍基准裁决：

* allow  → 生效调档并返回调档原执（200）；
* pending → 绑定该原号原参到待办表，返回 202，可原号同参续办；
* reject → 409 且本笔调档不写入 ``preset_changes``（不生效）。

已成功生效的调档仍由 ``preset_changes`` 的同号记录复领，服务重开后亦然。
"""
from dataclasses import asdict

from background.fader import GainReceipt, set_gain
from background.schedule import append_preset
from background.sources import validate_gain_value
from mix.output import get_background_beat
from program.sessions import get_open_session
from quiet.config import (canonical_params, delete_pending_gain, get_pending_gain,
                          load_quiet_config, upsert_pending_gain)
from quiet.engine import ALLOW, REJECT, evaluate_gain
from relay import ApiError, identifier, write_transaction


def _receipt_payload(show_id, request_id, beat, preset):
    return asdict(GainReceipt(show_id, request_id, beat, preset))


def handle_gain_request(connection, show_id, request_id, beat, preset, speech):
    identifier(request_id, 'request_id')
    validate_gain_value(preset)

    config = load_quiet_config(connection, show_id)
    if config is None:
        # 普通场次：原入口、原规则、原返回。
        return asdict(set_gain(connection, show_id, request_id, beat, preset))

    with write_transaction(connection):
        session = get_open_session(connection, show_id)
        session.revision.beats.require(beat)

        # 已成功生效的调档：同号同参复领原执，异参 409（重开后同样命中）。
        previous = connection.execute('''SELECT effective_beat, preset FROM preset_changes
            WHERE show_id = ? AND request_id = ?''', (show_id, request_id)).fetchone()
        if previous is not None:
            if tuple(previous) != (beat, preset):
                raise ApiError(409, 'gain_request_conflict')
            return _receipt_payload(show_id, request_id, beat, preset)

        # 原规则：目标拍已实播后禁止从这一拍新受理调档。
        if get_background_beat(connection, show_id, beat) is not None:
            raise ApiError(409, 'beat_already_played')

        # 保护裁决 202 过的待办按原号原参绑定；改参返回 409。
        staged = get_pending_gain(connection, show_id, request_id)
        if staged is not None and staged['params'] != canonical_params(
                {'beat': beat, 'preset': preset}):
            raise ApiError(409, 'gain_request_conflict')

        decision = evaluate_gain(connection, session, config, beat, preset, speech)
        if decision.verdict == ALLOW:
            append_preset(connection, show_id, request_id, beat, preset)
            delete_pending_gain(connection, show_id, request_id)
            return _receipt_payload(show_id, request_id, beat, preset)
        if decision.verdict == REJECT:
            # 不写入调档记录，操作不生效；待办绑定保留以便同号再次续办时
            # 用最新事实重新裁决。
            raise ApiError(409, decision.code or 'quiet_pair_last_candidate_lost')

        upsert_pending_gain(connection, show_id, request_id, beat,
                            {'beat': beat, 'preset': preset})
        return {
            'status': 'pending',
            'reason': decision.reason,
            'show_id': show_id,
            'request_id': request_id,
            'beat': beat,
            'preset': preset,
            'missing': list(decision.missing),
        }
