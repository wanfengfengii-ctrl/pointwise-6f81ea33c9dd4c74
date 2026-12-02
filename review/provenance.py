from dataclasses import dataclass

from mix.gain import decide_background_gain
from relay import ApiError


@dataclass(frozen=True)
class BookRow:
    beat: int
    source_id: str
    preset: int
    limit: int
    gain: int
    preset_request_id: str | None
    background_receipt_id: str
    speech: tuple[dict, ...]


def verify_provenance(session, evidence):
    background = evidence.background
    revision = session.revision
    if (background.show_id != session.show_id or background.source_id != revision.source_id
            or background.limit != revision.limit or not revision.beats.contains(background.beat)
            or not 0 <= background.preset <= 100):
        raise ApiError(409, 'background_provenance_mismatch')
    if tuple(fact.desk for fact in evidence.speech) != revision.desks:
        raise ApiError(409, 'speech_desk_mismatch')
    originals = {receipt['request_id']: receipt for receipt in evidence.originals}
    for fact in evidence.speech:
        if (fact.show_id, fact.beat) != (session.show_id, background.beat):
            raise ApiError(409, 'speech_beat_mismatch')
        if fact.outcome == 'silent' and fact.source == 'idle' and fact.request_id is None:
            continue
        original = originals.get(fact.request_id)
        if original is None or (original['show_id'], original['desk']) != (session.show_id, fact.desk):
            raise ApiError(409, 'speech_original_mismatch')
        if fact.outcome == 'sent' and fact.source == 'delivery':
            if (original['action'], original['outcome'], original['beat']) == ('deliver', 'sent', fact.beat):
                continue
        if fact.outcome == 'silent' and fact.source == 'end':
            if (original['action'], original['outcome']) == ('end', 'ended') and original['beat'] <= fact.beat:
                continue
        raise ApiError(409, 'speech_original_mismatch')
    outcomes = [fact.outcome for fact in evidence.speech]
    if decide_background_gain(background.preset, background.limit, outcomes).gain != background.gain:
        raise ApiError(409, 'background_gain_mismatch')


def build_book_rows(session, facts):
    rows = []
    for evidence in facts.beats:
        verify_provenance(session, evidence)
        background = evidence.background
        speech = tuple({'desk': fact.desk, 'outcome': fact.outcome, 'source': fact.source,
                        'request_id': fact.request_id} for fact in evidence.speech)
        rows.append(BookRow(background.beat, background.source_id, background.preset, background.limit,
                            background.gain, background.preset_request_id, background.receipt_id, speech))
    return rows
