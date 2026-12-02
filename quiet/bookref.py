"""封册时选取保护场的 ``quiet_reference``。

候选必须是保护对中**已实播**（场册每行对应一个背景首执）且：

* 该行原设（背景首执快照）等于开场参考档；
* 两席口述事实均为 ``silent``（实送即不合格，档位相等不能替代静音）。

取拍号最小的一行，``speech`` 直接沿用场册对应行的两席事实形状与顺序。
"""


def select_quiet_reference(config, rows):
    if config is None:
        return None
    pair = set(config.pair_beats())
    chosen = None
    for row in rows:
        if row.beat not in pair:
            continue
        if row.preset != config.reference_preset:
            continue
        if not all(fact['outcome'] == 'silent' for fact in row.speech):
            continue
        if chosen is None or row.beat < chosen.beat:
            chosen = row
    if chosen is None:
        # 保护裁决保证封册时至少留下一个合格实播拍；走到这里说明状态
        # 不变量被破坏，交由收场层按 409 处理而不是签发缺字段的场册。
        raise QuietReferenceMissing()
    return {
        'beat': chosen.beat,
        'reference_preset': config.reference_preset,
        'background_receipt_id': chosen.background_receipt_id,
        'speech': [dict(fact) for fact in chosen.speech],
    }


class QuietReferenceMissing(Exception):
    """保护场证据齐备却找不到合格基准拍。"""
