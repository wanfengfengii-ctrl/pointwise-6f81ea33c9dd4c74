from dataclasses import dataclass

from background.schedule import append_preset
from background.sources import validate_gain_value
from mix.output import get_background_beat
from program.sessions import get_open_session
from relay import ApiError, identifier, write_transaction


@dataclass(frozen=True)
class GainReceipt:
    show_id: int
    request_id: str
    beat: int
    preset: int


def install_fader_schema(connection):
    connection.execute('CREATE UNIQUE INDEX IF NOT EXISTS fader_request ON preset_changes(show_id, request_id)')


def set_gain(connection, show_id, request_id, beat, preset):
    identifier(request_id, 'request_id')
    validate_gain_value(preset)
    with write_transaction(connection):
        session = get_open_session(connection, show_id)
        session.revision.beats.require(beat)
        previous = connection.execute('''SELECT effective_beat, preset FROM preset_changes
            WHERE show_id = ? AND request_id = ?''', (show_id, request_id)).fetchone()
        if previous is not None:
            if tuple(previous) != (beat, preset):
                raise ApiError(409, 'gain_request_conflict')
        else:
            if get_background_beat(connection, show_id, beat) is not None:
                raise ApiError(409, 'beat_already_played')
            append_preset(connection, show_id, request_id, beat, preset)
    return GainReceipt(show_id, request_id, beat, preset)
