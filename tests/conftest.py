from pytest import fixture

import logging
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from imdb import Cinemagoer
from imdb.parser.s3.utils import DB_TRANSFORM, name_soundexes, title_soundex

logging.raiseExceptions = False

DELAY = 0

cache_dir = os.path.join(os.path.dirname(__file__), '.cache')
if not os.path.exists(cache_dir):
    os.makedirs(cache_dir)

partial_db = Path(__file__).with_name('partial.db').resolve()
s3_uri = os.getenv('CINEMAGOER_S3_URI', f'sqlite:///{partial_db}')


@fixture(params=['s3'])
def ia(request):
    """Access to IMDb data."""
    if request.param == 's3':
        access = Cinemagoer('s3', uri=s3_uri)
        try:
            yield access
        finally:
            access.close()


DATASET_SCHEMA = {
    'title_basics': (
        'tconst', 'titleType', 'primaryTitle', 'originalTitle', 'isAdult',
        'startYear', 'endYear', 'runtimeMinutes', 'genres', 't_soundex',
    ),
    'name_basics': (
        'nconst', 'primaryName', 'birthYear', 'deathYear',
        'primaryProfession', 'knownForTitles',
        'ns_soundex', 'sn_soundex', 's_soundex',
    ),
    'title_akas': (
        'titleId', 'ordering', 'title', 'region', 'language', 'types',
        'attributes', 'isOriginalTitle', 't_soundex',
    ),
    'title_crew': ('tconst', 'directors', 'writers'),
    'title_episode': (
        'tconst', 'parentTconst', 'seasonNumber', 'episodeNumber',
    ),
    'title_principals': (
        'tconst', 'ordering', 'nconst', 'category', 'job', 'characters',
    ),
    'title_ratings': ('tconst', 'averageRating', 'numVotes'),
}


def build_dataset_db(path, **tables):
    """Create a complete, indexed dataset database from rows given as dicts.

    Soundex columns are computed when a row does not provide them, so tests
    only state the data they are about.
    """
    with closing(sqlite3.connect(path)) as connection, connection:
        for table, columns in DATASET_SCHEMA.items():
            connection.execute('CREATE TABLE "%s" (%s)' % (
                table, ', '.join('"%s"' % column for column in columns)
            ))
            for column, conf in DB_TRANSFORM[table].items():
                if conf.get('index'):
                    connection.execute(
                        'CREATE INDEX "ix_%s_%s" ON "%s" ("%s")'
                        % (table, column, table, column)
                    )
            for row in tables.get(table, ()):
                row = dict(row)
                if table == 'title_basics':
                    row.setdefault('titleType', 'movie')
                    row.setdefault(
                        't_soundex', title_soundex(row['primaryTitle'])
                    )
                elif table == 'title_akas':
                    row.setdefault('t_soundex', title_soundex(row['title']))
                elif table == 'name_basics':
                    soundexes = name_soundexes(row['primaryName'])
                    for column, value in zip(
                            ('ns_soundex', 'sn_soundex', 's_soundex'),
                            soundexes):
                        row.setdefault(column, value)
                connection.execute(
                    'INSERT INTO "%s" (%s) VALUES (%s)' % (
                        table,
                        ', '.join('"%s"' % column for column in row),
                        ', '.join('?' for _ in row),
                    ),
                    list(row.values()),
                )
    return 'sqlite:///%s' % path


@fixture
def dataset_db(tmp_path):
    """Return a factory building a dataset database and yielding its URI."""
    def factory(name='dataset.db', **tables):
        return build_dataset_db(tmp_path / name, **tables)
    return factory
