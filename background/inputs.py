from dataclasses import dataclass

from background.schedule import preset_at
from mix.output import get_background_beat


@dataclass(frozen=True)
class BackgroundInput:
    source_id: str
    preset: int
    limit: int
    preset_request_id: str | None


def read_background_input(connection, session, beat):
    session.revision.beats.require(beat)
    played = get_background_beat(connection, session.show_id, beat)
    if played is not None:
        return BackgroundInput(played.source_id, played.preset, played.limit, played.preset_request_id)
    selection = preset_at(connection, session.show_id, beat)
    return BackgroundInput(selection.source_id, selection.preset, session.revision.limit, selection.request_id)
