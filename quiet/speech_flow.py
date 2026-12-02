"""``/speech/actions`` 的双拍保护接入。

绑定与口述原执仍由 ``mix.receipts.route_speech_action`` 按原规则完成；
本模块只在保护场的 ``deliver`` 上、转发口述端之前加入裁决：

* 该席该拍已有实送原执（含本号复领）或已固定静音/结束边界时，原规则
  会把本笔结案为 sent 复领或 not_sent，保护层不拦截，照常转发；
* 否则按在途事实做三态裁决：allow 照常转发；pending 不转发、返回 202，
  混音库已绑定的原号原参可续办；reject 返回 409 且不转发、不生效。

``end`` 不产生实送，只可能固定静音，按原路径办理。
"""
from quiet.config import load_quiet_config
from quiet.engine import ALLOW, REJECT, evaluate_delivery
from relay import ApiError


def guard_delivery(connection, session, request, speech):
    """返回 ``('forward', None)`` 或 ``('pending', payload)``。

    确定性拒绝直接抛 ``ApiError(409, ...)``。
    """
    config = load_quiet_config(connection, session.show_id)
    if config is None:
        return 'forward', None

    show_id = request['show_id']
    desk = request['desk']
    beat = request['beat']
    request_id = request['request_id']

    # 保护只约束选定的相邻两拍；落在对之外的送入按原规则直接办理，
    # 不参与对内向裁决（调档则相反：生效拍在对之外也可能覆盖保护对）。
    if beat not in config.pair_beats():
        return 'forward', None

    # 用既有拍观察通道判断本笔在原规则下是否已有定论。submitted_ids 含
    # 本号（绑定行已提交），因此未达口述端时观察结果为 pending，不会
    # 提前把空拍固定成 idle 静音。
    from mix.receipts import submitted_deliveries
    submitted = submitted_deliveries(connection, show_id, desk, beat)
    own = speech.read_normal_beat(show_id, desk, beat, submitted)
    if own.outcome in ('sent', 'silent'):
        # 已实送（含同号复领或席次被占）或拍已闭合（静音/结束）：
        # 原规则照常结案，保护层不改变其结局。
        return 'forward', None

    decision = evaluate_delivery(connection, session, config, desk, beat, speech)
    if decision.verdict == ALLOW:
        return 'forward', None
    if decision.verdict == REJECT:
        raise ApiError(409, decision.code or 'quiet_pair_last_candidate_lost')

    payload = {
        'status': 'pending',
        'reason': decision.reason,
        'show_id': show_id,
        'request_id': request_id,
        'desk': desk,
        'beat': beat,
        'action': 'deliver',
        'missing': list(decision.missing),
    }
    return 'pending', payload
