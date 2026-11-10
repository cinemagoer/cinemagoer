import pytest

import sqlite3
from contextlib import closing

from imdb import Cinemagoer
from imdb._exceptions import IMDbError
from imdb.parser.s3.utils import (
    kind_score_spellings,
    kind_spellings,
    normalize_kind,
    scan_titles,
    title_soundex,
)


def test_exact_movie_title_ranks_before_aka_and_no_year_noise():
    candidates = [
        (40123928, {'title': 'The Matrix', 'kind': 'short', 'year': '2022'}),
        (31444806, {'title': 'The Matrix'}),
        (133093, {'title': 'The Matrix', 'kind': 'movie', 'year': '1999'}),
        (9851526, {'title': 'The Matrix', 'kind': 'short', 'year': '2004'}),
    ]

    ranked = scan_titles(candidates, 'The Matrix', results=10)

    assert [item[1][0] for item in ranked[:3]] == [133093, 40123928, 9851526]


@pytest.mark.parametrize(
    ('query', 'matching_title', 'competing_title'),
    [
        ('Matrix, The', 'The Matrix', 'Matrix Reloaded'),
        ('Vita è bella, La', 'La vita è bella', 'Vita da cani'),
        ('Himmel über Berlin, Der', 'Der Himmel über Berlin', 'Himmel ohne Sterne'),
        (
            'Fabuleux destin d’Amélie Poulain, Le',
            'Le fabuleux destin d’Amélie Poulain',
            'Fabuleux voyage',
        ),
    ],
)
def test_canonical_article_queries_rank_leading_article_titles_first(
        query, matching_title, competing_title):
    candidates = [
        (1, {'title': matching_title, 'kind': 'movie'}),
        (2, {'title': competing_title, 'kind': 'movie'}),
    ]

    ranked = scan_titles(candidates, query)

    assert ranked[0][1][0] == 1


def test_article_insensitive_ranking_preserves_deduplication_kind_and_limits():
    candidates = [
        (1, {'title': 'The Matrix', 'kind': 'episode', 'year': '1999'}),
        (2, {'title': 'The Matrix', 'kind': 'short', 'year': '1999'}),
        (3, {'title': 'The Matrix', 'kind': 'movie', 'year': '1999'}),
        # An AKA-style duplicate for the same title ID must not add a result.
        (3, {'title': 'Matrix, The'}),
    ]

    ranked = scan_titles(candidates, 'Matrix', results=2)

    assert [item[1][0] for item in ranked] == [3, 2]


def test_title_query_year_is_respected_in_search(tmp_path):
    database = tmp_path / 'ranking.db'
    matrix_soundex = title_soundex('The Matrix')
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript(
            '''
            CREATE TABLE title_basics (
                tconst INTEGER,
                primaryTitle TEXT,
                titleType TEXT,
                startYear INTEGER,
                t_soundex TEXT
            );
            CREATE TABLE title_akas (
                titleId INTEGER,
                title TEXT,
                t_soundex TEXT
            );
            '''
        )
        connection.executemany(
            'INSERT INTO title_basics VALUES (?, ?, ?, ?, ?)',
            [
                (133093, 'The Matrix', 'movie', 1999, matrix_soundex),
                (9642498, 'The Matrix', 'movie', 2016, matrix_soundex),
            ],
        )

    with Cinemagoer('s3', uri=f'sqlite:///{database}') as ia:
        movies = ia.search_movie('Matrix, The (2016)', results=5)

    assert movies[0].movieID == '9642498'
    assert movies[0]['title'] == 'The Matrix'
    assert movies[0]['year'] == '2016'


@pytest.mark.parametrize('scheme', ['sqlite', 'sqlite+pysqlite'])
def test_advanced_search_year_window_filters_in_query(tmp_path, scheme):
    if scheme == 'sqlite+pysqlite':
        pytest.importorskip('sqlalchemy')
    database = tmp_path / 'year-window.db'
    matrix_soundex = title_soundex('The Matrix')
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript(
            '''
            CREATE TABLE title_basics (
                tconst INTEGER,
                primaryTitle TEXT,
                titleType TEXT,
                startYear INTEGER,
                t_soundex TEXT
            );
            CREATE TABLE title_akas (
                titleId INTEGER,
                title TEXT,
                t_soundex TEXT
            );
            '''
        )
        connection.executemany(
            'INSERT INTO title_basics VALUES (?, ?, ?, ?, ?)',
            [
                (199801, 'The Matrix', 'movie', 1998, matrix_soundex),
                (199901, 'The Matrix', 'movie', 1999, matrix_soundex),
                (199902, 'The Matrix', 'movie', 1999, matrix_soundex),
                (200001, 'The Matrix', 'movie', 2000, matrix_soundex),
                (200101, 'The Matrix', 'movie', 2001, matrix_soundex),
            ],
        )

    with Cinemagoer('s3', uri=f'{scheme}:///{database}') as ia:
        exact = ia.search_movie_advanced(
            'The Matrix', year=1999, results=10
        )
        windowed = ia.search_movie_advanced(
            'The Matrix', year=1999, year_window=1, results=10
        )

    assert [movie['year'] for movie in exact] == ['1999', '1999']
    assert sorted(movie['year'] for movie in windowed) == [
        '1998', '1999', '1999', '2000',
    ]


def _search_options_database(path):
    shared_soundex = title_soundex('Shared Title')
    series_soundex = title_soundex('Example Series')
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(
            '''
            CREATE TABLE title_basics (
                tconst INTEGER,
                primaryTitle TEXT,
                titleType TEXT,
                isAdult INTEGER,
                t_soundex TEXT
            );
            CREATE TABLE title_akas (
                titleId INTEGER,
                title TEXT,
                t_soundex TEXT
            );
            '''
        )
        connection.executemany(
            'INSERT INTO title_basics VALUES (?, ?, ?, ?, ?)',
            [
                (1, 'Shared Title', 'movie', 0, shared_soundex),
                (2, 'Shared Title', 'movie', 1, shared_soundex),
                (3, 'Example Series', 'tv series', 0, series_soundex),
                (4, 'Example Series', 'tvSeries', 0, series_soundex),
            ],
        )


def test_adult_search_constructor_sets_default_policy(tmp_path):
    database = tmp_path / 'search-options.db'
    _search_options_database(database)

    with Cinemagoer(
        's3', uri=f'sqlite:///{database}', adultSearch=False
    ) as restricted:
        default_results = restricted.search_movie('Shared Title')
        adult_results = restricted.search_movie_advanced(
            'Shared Title', adult=True
        )
    with Cinemagoer('s3', uri=f'sqlite:///{database}') as unrestricted:
        all_results = unrestricted.search_movie('Shared Title')
        nonadult_results = unrestricted.search_movie_advanced(
            'Shared Title', adult=False
        )

    assert {movie.movieID for movie in default_results} == {'0000001'}
    assert {movie.movieID for movie in adult_results} == {'0000002'}
    assert {movie.movieID for movie in all_results} == {
        '0000001', '0000002',
    }
    assert {movie.movieID for movie in nonadult_results} == {'0000001'}


@pytest.mark.parametrize('title_types', [['tvSeries'], 'tv series'])
def test_title_type_filter_supports_raw_and_transformed_values(
        tmp_path, title_types):
    database = tmp_path / 'search-options.db'
    _search_options_database(database)

    with Cinemagoer('s3', uri=f'sqlite:///{database}') as ia:
        results = ia.search_movie_advanced(
            'Example Series', title_types=title_types
        )

    assert {movie.movieID for movie in results} == {'0000003', '0000004'}


@pytest.mark.parametrize(
    'options',
    [
        {'sort': 'year'},
        {'sort_dir': 'asc'},
        {'sort': 'title', 'sort_dir': 'desc'},
    ],
)
def test_advanced_search_rejects_unsupported_sort_options(ia, options):
    with pytest.raises(
        IMDbError,
        match='sort and sort_dir are not supported.*omit both arguments',
    ):
        ia.search_movie_advanced('Miss Jerry', **options)


def test_reversed_person_name_query_ranks_the_intended_person_first(ia):
    normal_people = ia.search_person('Fred Astaire', results=5)
    reversed_people = ia.search_person('Astaire Fred', results=5)

    assert normal_people[0]['name'] == 'Fred Astaire'
    assert reversed_people[0]['name'] == 'Fred Astaire'
    assert reversed_people[0].personID == normal_people[0].personID


@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        ('tvMovie', 'tv movie'),
        ('TVMOVIE', 'tv movie'),
        ('tv movie', 'tv movie'),
        ('video', 'video movie'),
        ('tvPilot', 'tv pilot'),
        ('tvSeries', 'tv series'),
        (' Short ', 'short'),
        ('movie', 'movie'),
    ],
)
def test_normalize_kind_maps_raw_and_public_spellings(value, expected):
    assert normalize_kind(value) == expected


def test_kind_spellings_cover_values_stored_by_older_imports():
    assert set(kind_spellings('tv movie')) == {'tv movie', 'tvMovie'}
    assert set(kind_spellings('video')) == {'video movie', 'video'}
    assert kind_score_spellings()['tvMovie'] == 5


def test_raw_tv_movie_kind_ranks_like_its_public_spelling():
    candidates = [
        (1, {'title': 'The Matrix', 'kind': 'short', 'year': '1999'}),
        (2, {'title': 'The Matrix', 'kind': 'tvMovie', 'year': '1999'}),
        (3, {'title': 'The Matrix', 'kind': 'tv special', 'year': '1999'}),
    ]

    ranked = scan_titles(candidates, 'The Matrix')

    assert [item[1][0] for item in ranked] == [2, 3, 1]


@pytest.mark.parametrize('scheme', ['sqlite', 'sqlite+pysqlite'])
def test_raw_stored_kinds_are_exposed_filtered_and_ranked_as_public(
        dataset_db, scheme):
    if scheme != 'sqlite':
        pytest.importorskip('sqlalchemy')
    uri = dataset_db(title_basics=[
        {'tconst': 1, 'primaryTitle': 'Kindred', 'titleType': 'short',
         'startYear': 2001},
        {'tconst': 2, 'primaryTitle': 'Kindred', 'titleType': 'tvMovie',
         'startYear': 2002},
        {'tconst': 3, 'primaryTitle': 'Kindred', 'titleType': 'video',
         'startYear': 2003},
        {'tconst': 4, 'primaryTitle': 'Kindred', 'titleType': 'tv series',
         'startYear': 2004},
    ]).replace('sqlite:', scheme + ':', 1)

    with Cinemagoer('s3', uri=uri) as ia:
        found = ia.search_movie('Kindred')
        assert [(m.movieID, m['kind']) for m in found[:2]] == [
            ('0000002', 'tv movie'), ('0000004', 'tv series'),
        ]
        assert {m['kind'] for m in found} == {
            'short', 'tv movie', 'video movie', 'tv series',
        }
        for requested in ('tv movie', 'tvMovie'):
            only = ia.search_movie_advanced(
                'Kindred', title_types=[requested]
            )
            assert [m.movieID for m in only] == ['0000002']
        assert ia.get_movie('3')['kind'] == 'video movie'


def test_votes_order_equally_similar_titles_before_kind_and_year():
    candidates = [
        (1, {'title': 'Lost', 'kind': 'movie', 'year': '2004', 'votes': 1900}),
        (2, {'title': 'Lost', 'kind': 'tv series', 'year': '2004',
             'votes': 680000}),
        (3, {'title': 'Lost', 'kind': 'movie', 'year': '1983'}),
        (4, {'title': 'Lost', 'kind': 'short', 'year': '1992'}),
        (5, {'title': 'Lost', 'kind': 'movie'}),
        # A closer title still wins over a more popular, less similar one.
        (6, {'title': 'Lost Highway', 'kind': 'movie', 'year': '1997',
             'votes': 900000}),
    ]

    ranked = scan_titles(candidates, 'Lost')

    assert [item[1][0] for item in ranked[:5]] == [2, 1, 3, 5, 4]
    assert 6 not in [item[1][0] for item in ranked[:5]]


@pytest.mark.parametrize('scheme', ['sqlite', 'sqlite+pysqlite'])
def test_search_ranks_popular_and_aka_matched_titles_first(
        dataset_db, scheme):
    if scheme != 'sqlite':
        pytest.importorskip('sqlalchemy')
    uri = dataset_db(
        title_basics=[
            {'tconst': 1, 'primaryTitle': 'La vita è bella',
             'startYear': 1943},
            {'tconst': 2, 'primaryTitle': 'La vita è bella',
             'startYear': 1979},
            {'tconst': 3, 'primaryTitle': 'Life Is Beautiful',
             'startYear': 1997},
            {'tconst': 4, 'primaryTitle': 'La vita è bella',
             'titleType': 'short', 'startYear': 2001},
        ],
        title_akas=[
            {'titleId': 3, 'ordering': 1, 'title': 'La vita è bella'},
        ],
        title_ratings=[
            {'tconst': 1, 'averageRating': 6.7, 'numVotes': 155},
            {'tconst': 2, 'averageRating': 6.4, 'numVotes': 221},
            {'tconst': 3, 'averageRating': 8.6, 'numVotes': 820926},
        ],
    ).replace('sqlite:', scheme + ':', 1)

    with Cinemagoer('s3', uri=uri) as ia:
        found = ia.search_movie('La vita è bella')
        limited = ia.search_movie('La vita è bella', results=1)

    assert [m.movieID for m in found] == [
        '0000003', '0000002', '0000001', '0000004',
    ]
    assert [m.movieID for m in limited] == ['0000003']
    assert found[0]['kind'] == 'movie'
    assert found[0]['votes'] == 820926
    assert 'movieID' not in found[0].data
    assert 't_soundex' not in found[0].data
