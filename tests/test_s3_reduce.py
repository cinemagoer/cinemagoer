import pytest

import gzip
import shutil
import subprocess
from pathlib import Path

from imdb import Cinemagoer
from imdb.parser.s3.importer import DATASET_HEADERS, import_dir

S3_REDUCE = Path(__file__).resolve().parents[1] / 'bin' / 's3-reduce'
NULL = r'\N'

pytestmark = pytest.mark.skipif(
    any(shutil.which(tool) is None
        for tool in ('sh', 'getopt', 'zcat', 'awk', 'gzip')),
    reason='s3-reduce needs a POSIX shell with getopt, zcat, awk and gzip',
)


def _title(number, kind, title):
    return [f'tt{number:07d}', kind, title, title, '0', '2001', NULL, '50',
            'Drama']


DATASET = {
    'title.basics.tsv.gz': [
        _title(1, 'movie', 'Listed Movie'),
        _title(2, 'tvSeries', 'Listed Series'),
        _title(3, 'tvEpisode', 'First'),
        _title(4, 'tvEpisode', 'Second'),
        _title(5, 'tvEpisode', 'Third'),
        _title(6, 'movie', 'Known For'),
        _title(7, 'movie', 'Unrelated'),
        _title(8, 'tvEpisode', 'Listed Episode'),
        _title(9, 'tvSeries', 'Its Series'),
        _title(10, 'movie', 'Last Row'),
    ],
    'name.basics.tsv.gz': [
        ['nm0000001', 'Ann Actor', '1950', NULL, 'actress',
         'tt0000006,tt0000001'],
        ['nm0000002', 'Dan Director', '1940', NULL, 'director', NULL],
        ['nm0000003', 'Una Unrelated', NULL, NULL, NULL, 'tt0000007'],
        ['nm0000004', 'Lars Last', NULL, NULL, NULL, NULL],
    ],
    'title.akas.tsv.gz': [
        ['tt0000001', '1', 'Film in elenco', 'IT', NULL, NULL, NULL, '0'],
        ['tt0000007', '1', 'Altro', 'IT', NULL, NULL, NULL, '0'],
        ['tt0000010', '1', 'Ultimo', 'IT', NULL, NULL, NULL, '0'],
    ],
    'title.crew.tsv.gz': [
        ['tt0000001', 'nm0000002', NULL],
        ['tt0000007', 'nm0000003', NULL],
        ['tt0000010', NULL, NULL],
    ],
    'title.episode.tsv.gz': [
        ['tt0000003', 'tt0000002', '1', '1'],
        ['tt0000004', 'tt0000002', '1', '2'],
        ['tt0000005', 'tt0000002', '1', '3'],
        ['tt0000008', 'tt0000009', '2', '1'],
    ],
    'title.principals.tsv.gz': [
        ['tt0000001', '1', 'nm0000001', 'actress', NULL, '["Hero"]'],
        ['tt0000007', '1', 'nm0000003', 'actress', NULL, NULL],
        ['tt0000010', '1', 'nm0000004', 'actor', NULL, NULL],
    ],
    'title.ratings.tsv.gz': [
        ['tt0000001', '7.5', '1000'],
        ['tt0000006', '6.0', '10'],
        ['tt0000007', '5.0', '5'],
        ['tt0000010', '4.0', '2'],
    ],
}


@pytest.fixture
def datasets(tmp_path):
    directory = tmp_path / 'datasets'
    directory.mkdir()
    for name, rows in DATASET.items():
        with gzip.open(directory / name, 'wt', encoding='utf-8') as stream:
            stream.write('\t'.join(DATASET_HEADERS[name]) + '\n')
            for row in rows:
                stream.write('\t'.join(row) + '\n')
    return directory


def _reduce(directory, *options):
    return subprocess.run(
        ['sh', str(S3_REDUCE), *options, str(directory)],
        capture_output=True, text=True, check=False,
    )


def _ids(directory, name):
    with gzip.open(directory / 'partials' / name, 'rt',
                   encoding='utf-8') as stream:
        lines = stream.read().splitlines()
    assert lines[0] == '\t'.join(DATASET_HEADERS[name])
    return [line.split('\t')[0] for line in lines[1:]]


def test_positional_cut_alone_keeps_unrelated_rows(datasets):
    result = _reduce(datasets, '--lines', '1')

    assert result.returncode == 0, result.stderr
    assert _ids(datasets, 'title.basics.tsv.gz') == ['tt0000010']
    assert _ids(datasets, 'name.basics.tsv.gz') == ['nm0000004']


def test_titles_option_adds_complete_records(datasets, tmp_path):
    titles = tmp_path / 'titles.txt'
    titles.write_text(
        '# cases\ntt0000001  # a movie\n\ntt0000002\ntt0000008\n',
        encoding='utf-8',
    )

    result = _reduce(datasets, '--lines', '1', '--titles', str(titles),
                     '--episodes', '2')

    assert result.returncode == 0, result.stderr
    assert _ids(datasets, 'title.basics.tsv.gz') == [
        'tt0000010', 'tt0000001', 'tt0000002', 'tt0000003', 'tt0000004',
        'tt0000006', 'tt0000008', 'tt0000009',
    ]
    assert _ids(datasets, 'title.ratings.tsv.gz') == [
        'tt0000010', 'tt0000001', 'tt0000006',
    ]
    assert _ids(datasets, 'title.episode.tsv.gz') == [
        'tt0000008', 'tt0000003', 'tt0000004',
    ]
    assert _ids(datasets, 'title.akas.tsv.gz') == ['tt0000010', 'tt0000001']
    assert _ids(datasets, 'title.crew.tsv.gz') == ['tt0000010', 'tt0000001']
    assert _ids(datasets, 'title.principals.tsv.gz') == [
        'tt0000010', 'tt0000001',
    ]
    assert _ids(datasets, 'name.basics.tsv.gz') == [
        'nm0000004', 'nm0000001', 'nm0000002',
    ]

    database = tmp_path / 'reduced.db'
    import_dir(str(datasets / 'partials'), f'sqlite:///{database}')
    with Cinemagoer('s3', uri=f'sqlite:///{database}') as ia:
        movie = ia.get_movie('1')
        series = ia.get_movie('2', info=['main', 'episodes'])
        episode = ia.get_movie('8')
    assert [person['name'] for person in movie['cast']] == ['Ann Actor']
    assert [person['name'] for person in movie['director']] == [
        'Dan Director'
    ]
    assert [m['title'] for m in movie['cast'][0]['known for']] == [
        'Known For', 'Listed Movie',
    ]
    assert movie['votes'] == 1000
    assert series['kind'] == 'tv series'
    assert sorted(series['episodes'][1]) == [1, 2]
    assert series['episodes'][1][2]['title'] == 'Second'
    assert episode['episode of']['title'] == 'Its Series'


@pytest.mark.parametrize(
    ('content', 'message'),
    [
        ('nm0000001\n', 'invalid title id'),
        ('# nothing\n', 'no title ids found'),
    ],
)
def test_titles_option_rejects_unusable_lists(
        datasets, tmp_path, content, message):
    titles = tmp_path / 'titles.txt'
    titles.write_text(content, encoding='utf-8')

    result = _reduce(datasets, '--titles', str(titles))

    assert result.returncode == 1
    assert message in result.stderr


def test_titles_option_needs_every_dataset_file(datasets, tmp_path):
    titles = tmp_path / 'titles.txt'
    titles.write_text('tt0000001\n', encoding='utf-8')
    (datasets / 'title.ratings.tsv.gz').unlink()

    result = _reduce(datasets, '--titles', str(titles))

    assert result.returncode == 1
    assert '--titles needs title.ratings.tsv.gz' in result.stderr
