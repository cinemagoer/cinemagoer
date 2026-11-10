import pytest

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from imdb.cli import (
    CLIError,
    filter_results,
    get_item,
    list_results,
    search_item,
    sort_results,
)
from imdb.parser.s3.utils import title_soundex

REPO_ROOT = Path(__file__).resolve().parents[1]
PARTIAL_DB = Path(__file__).with_name('partial.db').resolve()


def run_cli(*arguments, uri=PARTIAL_DB, pythonpath=None):
    command = [sys.executable, '-m', 'imdb.cli']
    if uri is not None:
        if '://' not in str(uri):
            uri = f'sqlite:///{uri}'
        command.extend(('--uri', str(uri)))
    command.extend(arguments)
    environment = os.environ.copy()
    environment.pop('CINEMAGOER_S3_URI', None)
    import_paths = [str(REPO_ROOT)]
    if pythonpath is not None:
        import_paths.insert(0, str(pythonpath))
    environment['PYTHONPATH'] = os.pathsep.join(import_paths)
    return subprocess.run(
        command, cwd=REPO_ROOT, env=environment,
        capture_output=True, text=True, check=False,
    )


class _FakeItem:
    def __init__(self, item_id, label, field='name'):
        self.personID = item_id if field == 'name' else None
        self.movieID = item_id if field == 'title' else None
        self._label = label
        self._field = field

    def __getitem__(self, key):
        if key == f'long imdb {self._field}':
            return self._label
        raise KeyError(key)


def test_list_results_aligns_variable_width_ids(capsys):
    items = [
        _FakeItem(12584561, 'Fred Astaire'),
        _FakeItem(1, 'Fred Astaire'),
        _FakeItem(9056407, 'Alistair Ford'),
    ]

    list_results(items, type_='person')

    out = capsys.readouterr().out.splitlines()
    assert out[0] == '  # IMDb id  name'
    assert out[1] == '=== ======== ===='
    assert out[2].startswith('  1 12584561 ')
    assert out[3].startswith('  2        1 ')
    assert out[4].startswith('  3  9056407 ')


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


def _filter_args(**overrides):
    values = {
        'year': None,
        'year_window': 0,
        'kind': None,
        'genre': None,
        'min_rating': None,
        'max_rating': None,
        'min_votes': None,
        'max_votes': None,
        'min_runtime': None,
        'max_runtime': None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_filter_results_matches_start_year_with_window():
    items = [
        _movie(year='1999'),
        _movie(year='2008-2010'),
        _movie(year='2026'),
    ]

    in_window = filter_results(
        items, 'movie', _filter_args(year=2009, year_window=1)
    )
    exact = filter_results(items, 'movie', _filter_args(year=2010))

    assert in_window == [items[1]]
    assert exact == []


def test_filter_results_combines_kind_rating_and_votes():
    items = [
        _movie(year='2000', rating=8.1, votes=5000),
        _movie(year='2000', rating=8.1, votes=5000, kind='short'),
        _movie(year='2000', rating=6.0, votes=5000),
        _movie(year='2000', rating=8.1, votes=50),
    ]

    filtered = filter_results(
        items, 'movie', _filter_args(
            kind=['movie'], min_rating=7.0, min_votes=1000
        )
    )

    assert filtered == [items[0]]


def test_filter_results_applies_rating_and_vote_bounds():
    items = [
        _movie(rating=4.9, votes=50),
        _movie(rating=5.0, votes=100),
        _movie(rating=7.5, votes=5000),
        _movie(rating=9.0, votes=20000),
    ]

    filtered = filter_results(
        items, 'movie', _filter_args(
            min_rating=5.0, max_rating=8.0,
            min_votes=100, max_votes=10000,
        )
    )

    assert filtered == [items[1], items[2]]


def test_filter_results_applies_genre_and_runtime_bounds():
    items = [
        _movie(genres=['Drama'], runtimes=[95]),
        _movie(genres=['horror'], runtimes=[30]),
        _movie(genres=['drama', 'romance'], runtimes=[120]),
        _movie(genres=None, runtimes=None),
    ]

    filtered = filter_results(
        items, 'movie', _filter_args(
            genre=['Drama'], min_runtime=60, max_runtime=100,
        )
    )

    assert filtered == [items[0]]


def test_filter_results_accepts_raw_and_public_kind_names():
    items = [_movie(kind='tv series')]

    assert filter_results(
        items, 'movie', _filter_args(kind=['tvSeries'])
    ) == items
    assert filter_results(
        items, 'movie', _filter_args(kind=['TV SERIES'])
    ) == items


def test_sort_results_orders_by_votes_and_keeps_missing_last():
    items = [
        _movie(votes=100, rating=5.0, title='B'),
        _movie(votes=None, rating=None, title='A'),
        _movie(votes=500, rating=6.0, title='C'),
    ]

    ordered = sort_results(
        items, 'movie', SimpleNamespace(sort='votes', order=None)
    )

    assert ordered == [items[2], items[0], items[1]]


def test_sort_results_orders_by_year_and_title():
    items = [
        _movie(year='2001', title='Beta'),
        _movie(year='1999', title='alpha'),
        _movie(year=None, title='Gamma'),
    ]

    by_year = sort_results(
        items, 'movie', SimpleNamespace(sort='year', order=None)
    )
    by_title = sort_results(
        items, 'movie', SimpleNamespace(sort='title', order='desc')
    )

    assert by_year == [items[1], items[0], items[2]]
    assert by_title == [items[2], items[0], items[1]]


def test_sort_results_rejects_ascending_relevance():
    with pytest.raises(CLIError, match='relevance'):
        sort_results(
            [], 'movie', SimpleNamespace(sort='relevance', order='asc')
        )


class _FakeConnection:
    def __init__(self, error=None):
        self.closed = False
        self.error = error
        self.urls = {
            'movie_main': 'https://www.imdb.com/title/tt%s/',
            'person_main': 'https://www.imdb.com/name/nm%s/',
        }

    def search_movie(self, _key, results=None):
        if self.error is not None:
            raise self.error
        return []

    def get_movie(self, _key):
        return SimpleNamespace(movieID=9, summary=lambda: 'Movie summary')

    def close(self):
        self.closed = True


def test_search_command_closes_connection(monkeypatch):
    connection = _FakeConnection()
    monkeypatch.setattr('imdb.cli.get_connection', lambda _args: connection)
    args = SimpleNamespace(
        type='movie', key='Matrix', first=False, n=5,
    )

    with pytest.raises(CLIError, match='no movie results'):
        search_item(args)

    assert connection.closed is True


def test_search_command_closes_connection_after_error(monkeypatch):
    connection = _FakeConnection(error=RuntimeError('search failed'))
    monkeypatch.setattr('imdb.cli.get_connection', lambda _args: connection)
    args = SimpleNamespace(
        type='movie', key='Matrix', first=False, n=5,
    )

    with pytest.raises(RuntimeError, match='search failed'):
        search_item(args)

    assert connection.closed is True


def test_get_command_closes_connection(monkeypatch, capsys):
    connection = _FakeConnection()
    monkeypatch.setattr('imdb.cli.get_connection', lambda _args: connection)
    args = SimpleNamespace(type='movie', key='9')

    get_item(args)

    out = capsys.readouterr().out
    assert 'IMDb ID: tt9\n' in out
    assert 'IMDb page: https://www.imdb.com/title/tt9/\n' in out
    assert 'Movie summary\n' in out
    assert connection.closed is True


@pytest.mark.parametrize(
    ('arguments', 'expected'),
    [
        (('search', 'movie', 'Miss Jerry', '-n', '1'), 'Miss Jerry (1894)'),
        (('search', 'movie', 'Miss Jerry', '--first'), 'Title: Miss Jerry (1894)'),
        (('get', 'movie', 'tt0000009'), 'Title: Miss Jerry (1894)'),
        (('get', 'person', 'nm0000001'), 'Name: Astaire, Fred'),
        (('search', 'title', 'Miss Jerry', '-n', '1'), 'Miss Jerry (1894)'),
        (('search', 'name', 'Fred Astaire', '-n', '1'), 'Astaire'),
        (('get', 'title', 'tt0000009'), 'Title: Miss Jerry (1894)'),
        (('get', 'name', 'nm0000001'), 'Name: Astaire, Fred'),
        (('search', 'short', 'Carmencita', '-n', '1'), 'short Carmencita'),
        (('search', 'MOVIE', 'Miss Jerry', '-n', '1'), 'Miss Jerry (1894)'),
        (('get', 'tvshow', 'tt0000009'), 'Title: Miss Jerry (1894)'),
    ],
)
def test_cli_search_and_get_subprocesses(arguments, expected):
    result = run_cli(*arguments)

    assert result.returncode == 0
    assert expected in result.stdout
    assert result.stderr == ''


def test_cli_search_uses_canonical_public_id():
    result = run_cli('search', 'movie', 'Miss Jerry', '-n', '1')

    assert result.returncode == 0
    assert '  # IMDb id rating votes kind  title' in result.stdout
    assert '  1 0000009    5.2   238 movie Miss Jerry (1894)' in result.stdout
    assert result.stderr == ''


def test_cli_search_can_filter_by_year_and_kind():
    result = run_cli(
        'search', 'movie', 'Miss Jerry',
        '--year', '1894', '--kind', 'movie', '-n', '1',
    )

    assert result.returncode == 0
    assert 'Miss Jerry (1894)' in result.stdout
    assert result.stderr == ''


def test_cli_search_filter_without_matches_is_concise_failure():
    result = run_cli(
        'search', 'movie', 'Miss Jerry', '--year', '1895'
    )

    assert result.returncode == 1
    assert result.stdout == ''
    assert 'matching the filters' in result.stderr
    assert 'Traceback' not in result.stderr


def test_cli_search_can_filter_by_rating_and_votes():
    result = run_cli(
        'search', 'movie', 'Miss Jerry',
        '--min-rating', '5.0', '--max-rating', '6.0',
        '--min-votes', '100', '--max-votes', '1000', '-n', '1',
    )

    assert result.returncode == 0
    assert '0000009' in result.stdout
    assert result.stderr == ''


def test_cli_search_can_filter_by_genre_and_runtime():
    result = run_cli(
        'search', 'movie', 'Miss Jerry',
        '--genre', 'romance', '--min-runtime', '40',
        '--max-runtime', '50', '-n', '1',
    )

    assert result.returncode == 0
    assert '0000009' in result.stdout
    assert result.stderr == ''


def test_cli_year_window_queries_all_years_in_range(tmp_path):
    database = tmp_path / 'year-window.db'
    soundex = title_soundex('The Matrix')
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript(
            '''
            CREATE TABLE title_basics (
                tconst INTEGER,
                titleType TEXT,
                primaryTitle TEXT,
                originalTitle TEXT,
                isAdult INTEGER,
                startYear INTEGER,
                endYear INTEGER,
                runtimeMinutes INTEGER,
                genres TEXT,
                t_soundex TEXT
            );
            CREATE TABLE title_akas (
                titleId INTEGER,
                ordering INTEGER,
                title TEXT,
                t_soundex TEXT
            );
            CREATE TABLE title_ratings (
                tconst INTEGER,
                averageRating REAL,
                numVotes INTEGER
            );
            '''
        )
        rows = [
            (index, 'movie', 'The Matrix', 'The Matrix', 0, year,
             None, 100, 'Sci-Fi', soundex)
            for index, year in enumerate(range(2001, 2031), start=1)
        ]
        rows.extend(
            (index, 'movie', 'The Matrix', 'The Matrix', 0, year,
             None, 100, 'Sci-Fi', soundex)
            for index, year in enumerate((1998, 1999, 2000), start=1001)
        )
        connection.executemany(
            'INSERT INTO title_basics VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            rows,
        )
        connection.executemany(
            'INSERT INTO title_ratings VALUES (?, ?, ?)',
            [(row[0], 7.0, 1000) for row in rows],
        )

    windowed = run_cli(
        'search', 'movie', 'the matrix',
        '--year', '1999', '--year-window', '1', '-n', '5',
        uri=database,
    )
    exact = run_cli(
        'search', 'movie', 'the matrix', '--year', '1999', '-n', '5',
        uri=database,
    )

    assert windowed.returncode == 0
    for year in ('1998', '1999', '2000'):
        assert 'The Matrix (%s)' % year in windowed.stdout
    assert '(2001)' not in windowed.stdout
    assert windowed.stderr == ''

    assert exact.returncode == 0
    assert exact.stdout.count('The Matrix (1999)') == 1
    assert '(1998)' not in exact.stdout
    assert exact.stderr == ''


@pytest.mark.parametrize(
    'arguments',
    [
        ('--max-rating', '5.0'),
        ('--max-votes', '100'),
        ('--min-runtime', '50'),
        ('--genre', 'documentary'),
    ],
)
def test_cli_search_maximum_filters_without_matches(arguments):
    result = run_cli('search', 'movie', 'Miss Jerry', *arguments)

    assert result.returncode == 1
    assert result.stdout == ''
    assert 'matching the filters' in result.stderr
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize(
    'arguments',
    [
        ('search', 'person', 'Fred Astaire', '--sort', 'votes'),
        ('search', 'person', 'Fred Astaire', '--kind', 'person'),
        ('search', 'movie', 'Miss Jerry', '--year-window', '1'),
        ('search', 'movie', 'Miss Jerry', '--sort', 'relevance',
         '--order', 'asc'),
        ('search', 'movie', 'Miss Jerry',
         '--min-rating', '8', '--max-rating', '5'),
        ('search', 'movie', 'Miss Jerry',
         '--min-votes', '10', '--max-votes', '5'),
        ('search', 'movie', 'Miss Jerry',
         '--min-runtime', '100', '--max-runtime', '50'),
    ],
)
def test_cli_rejects_invalid_filter_combinations(arguments):
    result = run_cli(*arguments)

    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr.startswith('usage: cinemagoer')
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize(
    ('arguments', 'expected_id', 'expected_url'),
    [
        (('search', 'movie', 'Miss Jerry', '--first'),
         'IMDb ID: tt0000009',
         'IMDb page: https://www.imdb.com/title/tt0000009/'),
        (('get', 'movie', 'tt0000009'),
         'IMDb ID: tt0000009',
         'IMDb page: https://www.imdb.com/title/tt0000009/'),
        (('get', 'person', 'nm0000001'),
         'IMDb ID: nm0000001',
         'IMDb page: https://www.imdb.com/name/nm0000001/'),
    ],
)
def test_cli_search_and_get_show_public_id_and_page(
    arguments, expected_id, expected_url
):
    result = run_cli(*arguments)

    assert result.returncode == 0
    assert expected_id in result.stdout
    assert expected_url in result.stdout
    assert result.stderr == ''


def test_bin_cli_wrapper_runs_as_executable():
    script = REPO_ROOT / 'bin' / 'cinemagoer-cli'

    assert os.access(script, os.X_OK)
    result = subprocess.run(
        [
            script, '--uri', f'sqlite:///{PARTIAL_DB}',
            'get', 'movie', 'tt0000009',
        ],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    )

    assert result.returncode == 0
    assert 'Title: Miss Jerry (1894)' in result.stdout
    assert result.stderr == ''


def test_cli_no_result_is_concise_failure():
    result = run_cli(
        'search', 'movie', 'a-title-that-does-not-exist', '--first'
    )

    assert result.returncode == 1
    assert result.stdout == ''
    assert result.stderr == (
        "cinemagoer: error: no movie results found for "
        "'a-title-that-does-not-exist'\n"
    )
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize(
    ('item_id', 'message'),
    [
        ('invalid', 'invalid movie IMDb id'),
        ('999999999', 'movie with IMDb id'),
    ],
)
def test_cli_invalid_or_missing_id_is_concise_failure(item_id, message):
    result = run_cli('get', 'movie', item_id)

    assert result.returncode == 1
    assert result.stdout == ''
    assert message in result.stderr
    assert 'Traceback' not in result.stderr


def test_cli_invalid_uri_is_concise_failure(tmp_path):
    result = run_cli('get', 'movie', '9', uri=tmp_path / 'missing.db')

    assert result.returncode == 1
    assert result.stdout == ''
    assert 'SQLite database does not exist or is not a file' in result.stderr
    assert 'Traceback' not in result.stderr


def test_cli_missing_optional_dependency_is_concise_failure(tmp_path):
    (tmp_path / 'sqlalchemy.py').write_text(
        "raise ImportError('blocked for test', name='sqlalchemy')\n",
        encoding='utf-8',
    )
    result = run_cli(
        '--uri', 'postgresql://localhost/cinemagoer',
        'get', 'movie', '9', uri=None, pythonpath=tmp_path,
    )

    assert result.returncode == 1
    assert result.stdout == ''
    assert 'requires the cinemagoer[sqlalchemy] extra' in result.stderr
    assert 'Traceback' not in result.stderr


def test_cli_rejects_non_positive_result_count():
    result = run_cli('search', 'movie', 'Miss Jerry', '-n', '0')

    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr.startswith('usage: cinemagoer search')
    assert 'must be a positive integer' in result.stderr


def test_cli_debug_mode_retains_traceback(tmp_path):
    command = [
        '--debug', '--uri', f'sqlite:///{tmp_path / "missing.db"}',
        'get', 'movie', '9',
    ]
    result = run_cli(*command, uri=None)

    assert result.returncode == 1
    assert 'Traceback (most recent call last)' in result.stderr
    assert 'SQLite database does not exist or is not a file' in result.stderr


def test_cli_expected_error_closes_connection_in_subprocess(tmp_path):
    marker = tmp_path / 'closed.txt'
    script = """
import os
from pathlib import Path

import imdb.cli as cli
from imdb import IMDbError


class Connection:
    def search_movie(self, key, results=None):
        raise IMDbError('forced search failure')

    def close(self):
        Path(os.environ['CINEMAGOER_CLOSE_MARKER']).write_text(
            'closed', encoding='utf-8'
        )


cli.get_connection = lambda args: Connection()
raise SystemExit(cli.main(['cinemagoer', 'search', 'movie', 'anything']))
"""
    environment = os.environ.copy()
    environment['PYTHONPATH'] = str(REPO_ROOT)
    environment['CINEMAGOER_CLOSE_MARKER'] = str(marker)
    result = subprocess.run(
        [sys.executable, '-c', script], cwd=REPO_ROOT, env=environment,
        capture_output=True, text=True, check=False,
    )

    assert result.returncode == 1
    assert result.stdout == ''
    assert result.stderr == 'cinemagoer: error: forced search failure\n'
    assert marker.read_text(encoding='utf-8') == 'closed'


@pytest.mark.parametrize('arguments', [('--help',), ('-h',), ('help',)])
def test_cli_general_help_without_database(arguments):
    result = run_cli('--uri', 'unsupported://unused', *arguments, uri=None)

    assert result.returncode == 0
    assert result.stderr == ''
    assert 'local IMDb dataset database' in result.stdout
    assert 'CINEMAGOER_S3_URI' in result.stdout
    assert 's32cinemagoer.py' in result.stdout
    assert 'search movie "Miss Jerry" -n 5' in result.stdout
    assert 'help COMMAND' in result.stdout


@pytest.mark.parametrize('command', ['search', 'get'])
@pytest.mark.parametrize('help_option', ['--help', '-h', 'help', 'trailing-help'])
def test_cli_command_help_without_database(command, help_option):
    arguments = ('help', command) if help_option == 'help' else (command, help_option)
    if help_option == 'trailing-help':
        arguments = (command, 'help')
    result = run_cli('--uri', 'unsupported://unused', *arguments, uri=None)

    assert result.returncode == 0
    assert result.stderr == ''
    assert f'usage: cinemagoer {command}' in result.stdout
    if command == 'search':
        assert '{movie,tvshow,short,episode,person}' in result.stdout
        assert '--first' in result.stdout
        assert 'default: 20' in result.stdout
    else:
        assert '{movie,person}' in result.stdout
        assert 'movie ids starting with tt' in ' '.join(result.stdout.split())
        assert 'person ids starting with nm' in ' '.join(result.stdout.split())


def test_cli_help_rejects_unknown_topic():
    result = run_cli('help', 'unknown', uri=None)

    assert result.returncode == 2
    assert result.stdout == ''
    assert 'invalid choice' in result.stderr
    assert 'Traceback' not in result.stderr


def test_bin_cli_wrapper_help():
    result = subprocess.run(
        [REPO_ROOT / 'bin' / 'cinemagoer-cli', 'help', 'search'],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    )

    assert result.returncode == 0
    assert 'usage: cinemagoer search' in result.stdout
    assert '--first' in result.stdout
    assert result.stderr == ''


@pytest.mark.parametrize('command', ['search', 'get'])
def test_cli_help_as_key_is_not_a_help_request(monkeypatch, command):
    from imdb.cli import main

    calls = []
    handler = 'search_item' if command == 'search' else 'get_item'
    monkeypatch.setattr(f'imdb.cli.{handler}', calls.append)

    assert main(['cinemagoer', command, 'movie', 'help']) == 0
    assert len(calls) == 1
    assert calls[0].key == 'help'


def test_cli_listing_shows_kind_and_plain_series_titles(dataset_db):
    uri = dataset_db(title_basics=[
        {'tconst': 1, 'primaryTitle': 'Kindred', 'titleType': 'tv series',
         'startYear': 2004, 'endYear': 2006},
        {'tconst': 2, 'primaryTitle': 'Kindred', 'titleType': 'tvMovie',
         'startYear': 2002},
        {'tconst': 3, 'primaryTitle': 'Kindred', 'titleType': None,
         'startYear': 2001},
    ])

    result = run_cli('search', 'movie', 'Kindred', uri=uri)

    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        '  # IMDb id kind      title',
        '=== ======= ========= =====',
        '  1 0000002 tv movie  Kindred (2002)',
        '  2 0000001 tv series Kindred (2004-2006)',
        '  3 0000003 -         Kindred (2001)',
    ]

    result = run_cli('get', 'movie', 'tt1', uri=uri)

    assert result.stdout.splitlines()[2:4] == [
        'Title: Kindred (2004-2006)', 'Kind: tv series.',
    ]


_KIND_ROWS = [
    {'tconst': 1, 'primaryTitle': 'Kindred', 'titleType': 'tv series'},
    {'tconst': 2, 'primaryTitle': 'Kindred', 'titleType': 'tv mini series'},
    {'tconst': 3, 'primaryTitle': 'Kindred', 'titleType': 'short'},
    {'tconst': 4, 'primaryTitle': 'Kindred', 'titleType': 'tv short'},
    {'tconst': 5, 'primaryTitle': 'Kindred', 'titleType': 'episode'},
    {'tconst': 6, 'primaryTitle': 'Kindred', 'titleType': 'movie'},
]


def _listed_ids(result):
    assert result.returncode == 0, result.stderr
    return sorted(line.split()[1] for line in result.stdout.splitlines()[2:])


@pytest.mark.parametrize(
    ('arguments', 'expected'),
    [
        (('movie',), ['0000001', '0000002', '0000003', '0000004',
                      '0000005', '0000006']),
        (('tvshow',), ['0000001', '0000002']),
        (('series',), ['0000001', '0000002']),
        (('short',), ['0000003', '0000004']),
        (('episode',), ['0000005']),
        (('tvshow', '--kind', 'tv mini series'), ['0000002']),
        (('tvshow', '--kind', 'tvSeries', '--kind', 'movie'), ['0000001']),
    ],
)
def test_cli_search_types_imply_title_kinds(dataset_db, arguments, expected):
    uri = dataset_db(title_basics=_KIND_ROWS)

    result = run_cli('search', arguments[0], 'Kindred', *arguments[1:],
                     uri=uri)

    assert _listed_ids(result) == expected


def test_cli_search_type_rejects_disjoint_kind():
    result = run_cli('search', 'tvshow', 'Kindred', '--kind', 'short')

    assert result.returncode == 2
    assert '--kind short does not match a tvshow search' in result.stderr


def test_cli_rejects_unknown_item_type():
    result = run_cli('search', 'company', 'Kindred')

    assert result.returncode == 2
    assert "invalid choice: 'company'" in result.stderr


def test_cli_json_search_matches_the_text_listing():
    arguments = ('search', 'movie', 'Miss Jerry', '-n', '3')
    text = run_cli(*arguments)
    result = run_cli(*arguments, '--format', 'json')

    assert result.returncode == 0
    document = json.loads(result.stdout)
    assert document['type'] == 'movie'
    assert document['query'] == 'Miss Jerry'
    assert [item['movieID'] for item in document['results']] == [
        line.split()[1] for line in text.stdout.splitlines()[2:]
    ]
    first = document['results'][0]
    assert first['imdbID'] == 'tt0000009'
    assert first['kind'] == 'movie'
    assert first['long imdb title'] == 'Miss Jerry (1894)'
    assert first['url'] == 'https://www.imdb.com/title/tt0000009/'


def test_cli_json_person_search_lists_known_for_references(dataset_db):
    uri = dataset_db(
        name_basics=[{
            'nconst': 5, 'primaryName': 'Ann Actor', 'birthYear': 1950,
            'knownForTitles': '1,99',
        }],
        title_basics=[{'tconst': 1, 'primaryTitle': 'Kindred',
                       'startYear': 2001}],
    )

    result = run_cli('search', 'name', 'Ann Actor', '--format', 'json',
                     uri=uri)

    assert json.loads(result.stdout) == {
        'type': 'person',
        'query': 'Ann Actor',
        'results': [{
            'personID': '0000005',
            'imdbID': 'nm0000005',
            'name': 'Ann Actor',
            'birth date': 1950,
            'known for': [{
                'movieID': '0000001', 'imdbID': 'tt0000001',
                'title': 'Kindred', 'year': '2001', 'kind': 'movie',
            }],
            'url': 'https://www.imdb.com/name/nm0000005/',
        }],
    }


@pytest.mark.parametrize(
    'arguments',
    [
        ('get', 'movie', 'tt0000009'),
        ('search', 'movie', 'Miss Jerry', '--first'),
    ],
)
def test_cli_json_single_item_is_one_object(arguments):
    result = run_cli(*arguments, '--format', 'json')

    assert result.returncode == 0
    document = json.loads(result.stdout)
    assert document['imdbID'] == 'tt0000009'
    assert document['url'] == 'https://www.imdb.com/title/tt0000009/'
    assert isinstance(document['cast'], list)


def test_cli_json_search_without_results_prints_empty_list_and_fails():
    result = run_cli('search', 'movie', 'zzzqqq', '--format', 'json')

    assert result.returncode == 1
    assert json.loads(result.stdout) == {
        'type': 'movie', 'query': 'zzzqqq', 'results': [],
    }
    assert 'no movie results found' in result.stderr


def test_cli_json_get_failure_prints_nothing_on_stdout():
    result = run_cli('get', 'movie', 'tt9999999', '--format', 'json')

    assert result.returncode == 1
    assert result.stdout == ''
