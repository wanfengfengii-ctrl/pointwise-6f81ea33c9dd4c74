from dataclasses import dataclass

from relay import ApiError, integer


@dataclass(frozen=True)
class BeatRange:
    first: int
    last: int

    def contains(self, beat):
        return type(beat) is int and self.first <= beat <= self.last

    def iter_beats(self):
        return range(self.first, self.last + 1)

    def require(self, beat):
        integer(beat, 'beat')
        if not self.contains(beat):
            raise ApiError(400, 'beat_out_of_range')
        return beat


def make_beat_range(first, last):
    integer(first, 'first_beat')
    integer(last, 'last_beat')
    if first > last:
        raise ApiError(400, 'reversed_beat_range')
    return BeatRange(first, last)
