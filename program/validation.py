from dataclasses import dataclass

from background.sources import BackgroundSource, get_source, validate_gain_value
from program.timeline import BeatRange, make_beat_range
from relay import ApiError, identifier


@dataclass(frozen=True)
class PublicationInput:
    program_id: str
    beats: BeatRange
    source: BackgroundSource
    default_preset: int
    limit: int
    desks: tuple[str, str]


def validate_publication(connection, body):
    program_id = identifier(body.get('program_id'), 'program_id')
    beats = make_beat_range(body.get('first_beat'), body.get('last_beat'))
    source = get_source(connection, body.get('source_id'))
    preset = validate_gain_value(body.get('default_preset', source.default_preset), 'default_preset')
    limit = validate_gain_value(body.get('limit'), 'limit')
    desks = body.get('desks', ['A', 'B'])
    if not isinstance(desks, list) or len(desks) != 2:
        raise ApiError(400, 'two_desks_required')
    first, second = (identifier(desk, 'desk') for desk in desks)
    if first == second:
        raise ApiError(400, 'desks_must_be_distinct')
    return PublicationInput(program_id, beats, source, preset, limit, (first, second))
