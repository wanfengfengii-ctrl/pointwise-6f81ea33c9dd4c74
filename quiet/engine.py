"""双拍基准裁决引擎。

合格基准拍的条件（QUIET_PAIR.md）：

1. 两席均无**实际送入**（``sent``）；
2. 背景为参考档：已播拍以背景首执快照的原设为准，未播拍按该次操作
   生效后调度表的实际覆盖计算（包括从保护对之前生效的调档）。

在途口述请求的结局不可观察时，把对应“席×拍”槽位视为不确定：它在
最坏世界里可能已实送。裁决只需比较最坏世界（所有不确定槽位都兑现为
实送）与最乐观世界（都未实送）：

* 最坏世界仍有合格拍 → 任何在途结局下都保得住基准 → ``allow``；
* 最坏世界没有、但最乐观世界有 → 欠据可能改变裁决 → ``pending``；
* 最乐观世界也没有 → 确定消灭最后候选 → ``reject``。

裁决只读事实，不补办任何实送或推进。
"""
from dataclasses import dataclass

from background.schedule import preset_at
from mix.output import get_background_beat
from mix.receipts import submitted_deliveries
from relay import ApiError, Unavailable

SENT = 'sent'
UNKNOWN = 'unknown'
CLEAR = 'clear'

ALLOW = 'allow'
PENDING = 'pending'
REJECT = 'reject'

REJECT_CODE = 'quiet_pair_last_candidate_lost'
PENDING_REASON = 'quiet_pair_evidence_pending'


@dataclass(frozen=True)
class QuietDecision:
    verdict: str
    code: str | None = None
    reason: str | None = None
    missing: tuple[str, ...] = ()


def _preset_after_change(connection, show_id, beat, effective_beat, preset):
    """计算追加一笔生效拍为 ``effective_beat`` 的调档后，``beat`` 的原设。

    新行的 sequence 取全表下一值（与实际插入一致），因此它只在生效拍
    严格大于当前胜出记录的生效拍时才会被更具体的旧调档压过。
    """
    next_sequence = connection.execute(
        'SELECT COALESCE(MAX(sequence), 0) + 1 FROM preset_changes').fetchone()[0]
    row = connection.execute('''
        SELECT preset FROM (
            SELECT effective_beat, sequence, preset FROM preset_changes
            WHERE show_id = ? AND effective_beat <= ?
            UNION ALL
            SELECT ?, ?, ? WHERE ? <= ?
        )
        ORDER BY effective_beat DESC, sequence DESC
        LIMIT 1
    ''', (show_id, beat, effective_beat, next_sequence, preset,
          effective_beat, beat)).fetchone()
    if row is not None:
        return row['preset']
    plan = connection.execute('SELECT default_preset FROM background_plans WHERE show_id = ?',
                             (show_id,)).fetchone()
    return plan['default_preset'] if plan is not None else preset


def _background_at_reference(connection, session, config, beat, override=None):
    """返回 (背景是否为参考档, 背景原设, 是否已播, 首执号)。"""
    played = get_background_beat(connection, session.show_id, beat)
    if played is not None:
        # 已播拍以原背景首执为准（快照不可变，后续调档不影响）。
        return played.preset == config.reference_preset, played.preset, True, played.receipt_id
    if override is None:
        selection = preset_at(connection, session.show_id, beat)
        preset = selection.preset
        receipt_id = selection.request_id
    else:
        effective_beat, preset_value = override
        preset = _preset_after_change(connection, session.show_id, beat,
                                      effective_beat, preset_value)
        receipt_id = None
    return preset == config.reference_preset, preset, False, receipt_id


def collect_desk_states(connection, session, config, speech):
    """枚举保护对各席各拍的实际送入状态。

    以混音库已绑定的 deliver 请求号为线索，逐笔查口述端原执：

    * 任一笔原执为 ``sent`` → 该槽位 ``sent``（硬事实）；
    * 某笔原执不可得（服务不可用、回包被扣或口述库尚无此号）→ ``unknown``；
    * 全部原执已知且均非实送（或根本没有绑定送入）→ ``clear``。

    这里只查原执，不调用会固定静音的 ``/internal/beat``，避免裁决本身
    改变口述事实。
    """
    states = {}
    for beat in config.pair_beats():
        for desk in session.revision.desks:
            request_ids = submitted_deliveries(connection, session.show_id, desk, beat)
            state = CLEAR
            for request_id in request_ids:
                try:
                    receipt = speech.read_original(session.show_id, request_id)
                except Unavailable:
                    if state != SENT:
                        state = UNKNOWN
                    continue
                except ApiError as error:
                    if error.status == 404:
                        if state != SENT:
                            state = UNKNOWN
                        continue
                    raise
                if receipt.outcome == 'sent':
                    state = SENT
            states[(beat, desk)] = state
    return states


def decide(config, background_ref, states, proposal_slot=None):
    """纯裁决：``background_ref`` 为各拍在操作生效后的参考档匹配，
    ``states`` 为各 (拍, 席) 槽位状态；``proposal_slot`` 表示本笔待办
    是一笔将按首次实送成立的送入 ``(beat, desk)``，在模型中强制为 sent。
    """
    modeled = dict(states)
    if proposal_slot is not None:
        proposal_beat, proposal_desk = proposal_slot
        modeled[(proposal_beat, proposal_desk)] = SENT

    worst_beats = []
    best_beats = []
    for beat in config.pair_beats():
        if not background_ref.get(beat, False):
            continue
        # states 覆盖保护对每拍、每席一个槽位。
        beat_states = [state for (b, _desk), state in modeled.items() if b == beat]
        if all(state == CLEAR for state in beat_states):
            worst_beats.append(beat)
        if not any(state == SENT for state in beat_states):
            best_beats.append(beat)

    unknown = tuple(f'{beat}:speech:{desk}'
                    for (beat, desk), state in sorted(modeled.items())
                    if state == UNKNOWN)
    if worst_beats:
        return QuietDecision(ALLOW)
    if best_beats:
        return QuietDecision(PENDING, reason=PENDING_REASON, missing=unknown)
    return QuietDecision(REJECT, code=REJECT_CODE, reason=PENDING_REASON, missing=unknown)


def evaluate_gain(connection, session, config, target_beat, preset, speech):
    """裁决一笔调档在保护对上的实际覆盖。"""
    states = collect_desk_states(connection, session, config, speech)
    background_ref = {}
    for beat in config.pair_beats():
        matches, _preset, _played, _receipt = _background_at_reference(
            connection, session, config, beat, override=(target_beat, preset))
        background_ref[beat] = matches
    return decide(config, background_ref, states)


def evaluate_delivery(connection, session, config, desk, beat, speech):
    """裁决一笔首次送入；该送入本身按“会实送”计入最坏模型。"""
    states = collect_desk_states(connection, session, config, speech)
    background_ref = {}
    for pair_beat in config.pair_beats():
        matches, _preset, _played, _receipt = _background_at_reference(
            connection, session, config, pair_beat)
        background_ref[pair_beat] = matches
    return decide(config, background_ref, states, proposal_slot=(beat, desk))
