from dataclasses import dataclass

from mix.output import BackgroundReceipt, list_background_beats
from mix.receipts import ReceiptKind, lookup_receipt, submitted_deliveries
from speech.delivery import BeatSpeech


@dataclass(frozen=True)
class BeatEvidence:
    background: BackgroundReceipt
    speech: tuple[BeatSpeech, BeatSpeech]
    originals: tuple[dict, ...]


@dataclass(frozen=True)
class ShowFactSet:
    beats: tuple[BeatEvidence, ...]
    missing: tuple[str, ...]


def collect_show_facts(connection, session, speech):
    show_id = session.show_id
    played = {item.beat: item for item in list_background_beats(connection, show_id)}
    complete = []
    missing = []
    for beat in session.revision.beats.iter_beats():
        background = played.get(beat)
        if background is None:
            missing.append(f'{beat}:background')
            continue
        observations = []
        originals = []
        before = len(missing)
        for desk in session.revision.desks:
            submitted = submitted_deliveries(connection, show_id, desk, beat)
            observed = speech.read_normal_beat(show_id, desk, beat, submitted)
            observations.append(observed)
            if observed.outcome == 'pending':
                missing.append(f'{beat}:speech:{desk}')
            elif observed.request_id is not None:
                original = lookup_receipt(connection, show_id, ReceiptKind.SPEECH, observed.request_id, speech)
                if original['status'] == 'pending':
                    missing.append(f'{beat}:original:{desk}')
                else:
                    originals.append(original)
        if len(missing) == before:
            complete.append(BeatEvidence(background, tuple(observations), tuple(originals)))
    return ShowFactSet(tuple(complete), tuple(missing))
