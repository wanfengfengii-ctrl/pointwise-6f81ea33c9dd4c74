from dataclasses import dataclass

from program.timeline import BeatRange, make_beat_range
from program.validation import validate_publication
from relay import ApiError, integer


@dataclass(frozen=True)
class FixedRevision:
    revision_id: int
    program_id: str
    beats: BeatRange
    source_id: str
    default_preset: int
    limit: int
    desks: tuple[str, str]

    def public(self):
        return {
            'revision_id': self.revision_id, 'program_id': self.program_id,
            'first_beat': self.beats.first, 'last_beat': self.beats.last,
            'source_id': self.source_id, 'default_preset': self.default_preset,
            'limit': self.limit, 'desks': list(self.desks),
        }


def install_revision_schema(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS fixed_revisions (
        revision_id INTEGER PRIMARY KEY,
        program_id TEXT NOT NULL,
        first_beat INTEGER NOT NULL,
        last_beat INTEGER NOT NULL,
        source_id TEXT NOT NULL REFERENCES background_sources(source_id),
        default_preset INTEGER NOT NULL,
        gain_limit INTEGER NOT NULL,
        desk_a TEXT NOT NULL,
        desk_b TEXT NOT NULL
    )''')


def publish(connection, body):
    entry = validate_publication(connection, body)
    cursor = connection.execute('''INSERT INTO fixed_revisions
        (program_id, first_beat, last_beat, source_id, default_preset, gain_limit, desk_a, desk_b)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (entry.program_id, entry.beats.first, entry.beats.last, entry.source.source_id,
         entry.default_preset, entry.limit, *entry.desks))
    return get_revision(connection, cursor.lastrowid)


def get_revision(connection, revision_id):
    integer(revision_id, 'revision_id')
    row = connection.execute('SELECT * FROM fixed_revisions WHERE revision_id = ?', (revision_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_revision')
    return FixedRevision(row['revision_id'], row['program_id'],
                         make_beat_range(row['first_beat'], row['last_beat']),
                         row['source_id'], row['default_preset'], row['gain_limit'],
                         (row['desk_a'], row['desk_b']))
