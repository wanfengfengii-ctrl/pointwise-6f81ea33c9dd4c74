from dataclasses import dataclass


@dataclass(frozen=True)
class GainDecision:
    gain: int | None


def decide_background_gain(preset, limit, outcomes):
    limited = min(preset, limit)
    if 'sent' in outcomes:
        return GainDecision(limited)
    if 'pending' in outcomes and limited != preset:
        return GainDecision(None)
    return GainDecision(preset)
