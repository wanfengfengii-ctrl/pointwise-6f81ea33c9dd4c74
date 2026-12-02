from dataclasses import dataclass

from relay import ApiError
from speech.endings import find_effective_end
from speech.receipts import SpeechReceipt, check_replay, find_speech_request, save_speech_result


@dataclass(frozen=True)
class BeatSpeech:
    show_id: int
    desk: str
    beat: int
    outcome: str
    source: str | None
    request_id: str | None


def actual_delivery(connection, desk, beat):
    return connection.execute('''SELECT request_id FROM speech_requests
        WHERE show_id = ? AND desk = ? AND beat = ? AND action = 'deliver' AND outcome = 'sent' ''',
        (desk.show_id, desk.desk, beat)).fetchone()


def quiet_at(connection, desk, beat):
    return connection.execute('''SELECT source, request_id FROM quiet_beats
        WHERE show_id = ? AND desk = ? AND beat = ?''', (desk.show_id, desk.desk, beat)).fetchone()


def accept_delivery(connection, desk, beat, request_id):
    previous = check_replay(connection, desk, request_id, beat, 'deliver')
    if previous is not None:
        return previous
    reason = None
    if find_effective_end(connection, desk, beat) is not None:
        reason = 'ended'
    elif quiet_at(connection, desk, beat) is not None:
        reason = 'beat_closed'
    elif actual_delivery(connection, desk, beat) is not None:
        reason = 'slot_taken'
    outcome = 'sent' if reason is None else 'not_sent'
    return save_speech_result(connection, SpeechReceipt(desk.show_id, request_id, desk.desk, beat,
                                                        'deliver', outcome, reason))


def read_beat_deliveries(connection, desk, beat, submitted_ids):
    identity = (desk.show_id, desk.desk, beat)
    delivery = actual_delivery(connection, desk, beat)
    if delivery is not None:
        return BeatSpeech(*identity, 'sent', 'delivery', delivery['request_id'])
    quiet = quiet_at(connection, desk, beat)
    if quiet is not None:
        return BeatSpeech(*identity, 'silent', quiet['source'], quiet['request_id'])
    ending = find_effective_end(connection, desk, beat)
    if ending is None:
        for request_id in submitted_ids:
            receipt = find_speech_request(connection, desk.show_id, request_id)
            if receipt is None:
                return BeatSpeech(*identity, 'pending', None, None)
            if (receipt.desk, receipt.beat, receipt.action) != (desk.desk, beat, 'deliver'):
                raise ApiError(409, 'speech_observation_conflict')
        source, request_id = 'idle', None
    else:
        source, request_id = 'end', ending.request_id
    connection.execute('INSERT INTO quiet_beats VALUES (?, ?, ?, ?, ?)', (*identity, source, request_id))
    return BeatSpeech(*identity, 'silent', source, request_id)
