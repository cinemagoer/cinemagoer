import pytest

import sqlite3
from contextlib import closing

from imdb import Cinemagoer
from imdb._exceptions import IMDbError
from imdb.parser.s3.utils import (
    kind_score_spellings,
    kind_spellings,
    normalize_kind,
    normalize_title_filters,
    scan_titles,
    sort_titles,
    title_matches,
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
    assert found[0]['title'] == 'Life Is Beautiful'
    assert found[0]['akas'] == [{'ordering': 1, 'title': 'La vita è bella'}]
    assert 'akas' not in found[1].data


def _movie(year=None, rating=None, votes=None, kind='movie', title='Title',
           genres=None, runtimes=None):
    data = {
        'year': year,
        'rating': rating,
        'votes': votes,
        'kind': kind,
        'title': title,
    }
    if genres is not None:
        data['genres'] = genres
    if runtimes is not None:
        data['runtimes'] = runtimes
    return data


def _filtered(items, **filters):
    filters = normalize_title_filters(filters)
    return [item for item in items if title_matches(item, filters)]


def _sorted(items, sort=None, sort_dir=None):
    ranked = list(enumerate(items))
    return [item for _, item in sort_titles(ranked, sort, sort_dir)]


def test_title_filters_apply_rating_and_vote_bounds():
    items = [
        _movie(rating=4.9, votes=50),
        _movie(rating=5.0, votes=100),
        _movie(rating=7.5, votes=5000),
        _movie(rating=9.0, votes=20000),
    ]

    filtered = _filtered(
        items, min_rating=5.0, max_rating=8.0,
        min_votes=100, max_votes=10000,
    )

    assert filtered == [items[1], items[2]]


def test_title_filters_apply_genre_and_runtime_bounds():
    items = [
        _movie(genres=['Drama'], runtimes=[95]),
        _movie(genres=['horror'], runtimes=[30]),
        _movie(genres=['drama', 'romance'], runtimes=[120]),
        _movie(genres=None, runtimes=None),
    ]

    filtered = _filtered(
        items, genres=['Drama'], min_runtime=60, max_runtime=100,
    )

    assert filtered == [items[0]]


def test_sort_titles_order_by_votes_and_keeps_missing_last():
    items = [
        _movie(votes=100, rating=5.0, title='B'),
        _movie(votes=None, rating=None, title='A'),
        _movie(votes=500, rating=6.0, title='C'),
    ]

    ordered = _sorted(items, 'votes')

    assert ordered == [items[2], items[0], items[1]]


def test_sort_titles_order_by_year_and_title():
    items = [
        _movie(year='2001', title='Beta'),
        _movie(year='1999', title='alpha'),
        _movie(year=None, title='Gamma'),
    ]

    by_year = _sorted(items, 'year')
    by_title = _sorted(items, 'title', 'desc')

    assert by_year == [items[1], items[0], items[2]]
    assert by_title == [items[2], items[0], items[1]]


def test_sort_titles_reject_ascending_relevance():
    with pytest.raises(IMDbError, match='relevance'):
        sort_titles([], 'relevance', 'asc')


@pytest.mark.parametrize(
    ('filters', 'message'),
    [
        ({'min_votes': 10, 'max_votes': 5}, 'min_votes must not be greater'),
        ({'min_rating': 'high'}, 'invalid value'),
        ({'colour': 'red'}, 'unknown title search filter'),
    ],
)
def test_invalid_title_filters_are_rejected(filters, message):
    with pytest.raises(IMDbError, match=message):
        normalize_title_filters(filters)


@pytest.mark.parametrize(
    ('sort', 'sort_dir'), [('popularity', None), ('year', 'down')],
)
def test_invalid_sort_requests_are_rejected(ia, sort, sort_dir):
    with pytest.raises(IMDbError, match='unknown sort'):
        ia.search_movie_advanced('Miss Jerry', sort=sort, sort_dir=sort_dir)


_FILTER_TITLES = [
    {'tconst': 1, 'primaryTitle': 'Kindred', 'startYear': 2001,
     'runtimeMinutes': 95, 'genres': 'Drama,Romance'},
    {'tconst': 2, 'primaryTitle': 'Kindred', 'startYear': 2002,
     'runtimeMinutes': 30, 'genres': 'Horror'},
    {'tconst': 3, 'primaryTitle': 'Kindred', 'startYear': 2003,
     'runtimeMinutes': 120, 'genres': 'Drama'},
    {'tconst': 4, 'primaryTitle': 'Kindred', 'startYear': 2004},
    {'tconst': 5, 'primaryTitle': 'Kindred Spirits', 'startYear': 2005,
     'runtimeMinutes': 100, 'genres': 'Melodrama'},
    {'tconst': 6, 'primaryTitle': 'Other', 'startYear': 2006,
     'runtimeMinutes': 90, 'genres': 'Drama'},
]
_FILTER_RATINGS = [
    {'tconst': 1, 'averageRating': 7.5, 'numVotes': 5000},
    {'tconst': 2, 'averageRating': 4.0, 'numVotes': 90000},
    {'tconst': 3, 'averageRating': 9.0, 'numVotes': 40},
    {'tconst': 6, 'averageRating': 8.0, 'numVotes': 7000},
]


@pytest.mark.parametrize('scheme', ['sqlite', 'sqlite+pysqlite'])
@pytest.mark.parametrize(
    ('options', 'expected'),
    [
        ({'genres': 'drama'}, ['0000006', '0000001', '0000003']),
        ({'genres': ['horror', 'ROMANCE']}, ['0000002', '0000001']),
        ({'min_runtime': 90, 'max_runtime': 100},
         ['0000006', '0000001']),
        ({'min_rating': 7}, ['0000006', '0000001', '0000003']),
        ({'max_rating': 7.5, 'min_votes': 1000}, ['0000002', '0000001']),
        ({'max_votes': 100}, ['0000003']),
        ({'genres': 'drama', 'min_votes': 100, 'results': 1}, ['0000006']),
        ({'sort': 'year', 'sort_dir': 'desc', 'title_types': ['movie']},
         ['0000006', '0000004', '0000003', '0000002', '0000001']),
        ({'sort': 'rating'},
         ['0000003', '0000006', '0000001', '0000002', '0000004']),
    ],
)
def test_advanced_search_filters_before_the_limit_and_sorts(
        dataset_db, scheme, options, expected):
    if scheme != 'sqlite':
        pytest.importorskip('sqlalchemy')
    uri = dataset_db(
        title_basics=_FILTER_TITLES,
        title_akas=[{'titleId': 6, 'ordering': 1, 'title': 'Kindred'}],
        title_ratings=_FILTER_RATINGS,
    ).replace('sqlite:', scheme + ':', 1)

    with Cinemagoer('s3', uri=uri) as ia:
        found = ia.search_movie_advanced('Kindred', **options)

    # 'Kindred Spirits' is a fuzzy match whose rank is not under test.
    assert [m.movieID for m in found if m.movieID != '0000005'] == expected


@pytest.mark.parametrize('scheme', ['sqlite', 'sqlite+pysqlite'])
@pytest.mark.parametrize('query', ['the 4400', 'THE 4400', 'The 4400', '4400'])
def test_titles_without_soundex_are_found_in_any_capitalization(
        dataset_db, scheme, query):
    if scheme != 'sqlite':
        pytest.importorskip('sqlalchemy')
    uri = dataset_db(
        title_basics=[
            {'tconst': 1, 'primaryTitle': 'The 4400',
             'titleType': 'tv series', 'startYear': 2004},
            {'tconst': 2, 'primaryTitle': '4400', 'startYear': 2021},
            {'tconst': 3, 'primaryTitle': '4401', 'startYear': 2000},
        ],
        title_akas=[{'titleId': 3, 'ordering': 1, 'title': 'The 4400'}],
    ).replace('sqlite:', scheme + ':', 1)

    with Cinemagoer('s3', uri=uri) as ia:
        found = [m.movieID for m in ia.search_movie(query)]

    # With no votes to compare, the movie precedes the series.
    expected = ['0000002'] if query == '4400' else ['0000003', '0000001']
    assert found == expected


@pytest.mark.parametrize('query', ['El', 'el', 'Les'])
def test_titles_that_are_only_an_article_can_be_searched(dataset_db, query):
    uri = dataset_db(title_basics=[
        {'tconst': 1, 'primaryTitle': 'El', 'startYear': 1953},
        {'tconst': 2, 'primaryTitle': 'Les', 'startYear': 1953},
    ])

    with Cinemagoer('s3', uri=uri) as ia:
        found = ia.search_movie(query)

    assert [m['title'].lower() for m in found] == [query.lower()]


def test_partial_database_namesakes_are_ranked_by_votes(ia):
    assert [movie.movieID for movie in ia.search_movie('Lost', results=3)] == ['0411008', '15048606', '0406942']


def test_partial_database_alternative_title_competes_with_namesakes(ia):
    movies = ia.search_movie('Love', results=3)

    assert [movie.movieID for movie in movies] == ['1602620', '3774694', '4061080']
    assert movies[0]['title'] == 'Amour'
    assert [aka['title'] for aka in movies[0]['akas']] == ['Love']
    assert 'akas' not in movies[1]


def test_partial_database_filters_and_sort_apply_to_namesakes(ia):
    by_year = ia.search_movie_advanced('Lost', title_types=['movie'], sort='year')
    assert [movie.movieID for movie in by_year] == ['0406942', '15048606']

    series = ia.search_movie_advanced('Love', title_types=['tv series'])
    assert [movie.movieID for movie in series] == ['4061080']

    in_year = ia.search_movie_advanced('Lost', year=2004)
    assert [movie.movieID for movie in in_year] == ['0411008', '0406942']
