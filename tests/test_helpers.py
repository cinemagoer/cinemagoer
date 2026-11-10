import pytest

import json
from pathlib import Path

import imdb.helpers as helpers
from imdb._exceptions import IMDbError
from imdb.Character import Character
from imdb.Company import Company
from imdb.helpers import (
    akasLanguages,
    get_byURL,
    getAKAsInLanguage,
    makeModCGILinks,
    makeObject2Txt,
    makeTextNotes,
    resizeImage,
    sortAKAsBySimilarity,
    toDict,
)
from imdb.Movie import Movie
from imdb.Person import Person
from imdb.utils import analyze_title, build_title

PARTIAL_DB = Path(__file__).with_name('partial.db').resolve()


def test_aka_helpers_support_structured_and_legacy_records():
    movie = Movie(
        data={
            'title': 'Original',
            'akas': [
                {'title': 'English title', 'language': 'en', 'region': 'US'},
                {'title': 'Titolo italiano', 'region': 'Italy'},
                {'title': 'English title', 'language': 'en', 'region': 'GB'},
            ],
            'akas from release info': [
                'Legacy title (Italian title)',
                'Unannotated title',
            ],
        }
    )

    assert akasLanguages(movie) == [
        ('en', 'English title'),
        ('Italian', 'Titolo italiano'),
        ('Italian', 'Legacy title'),
        (None, 'Unannotated title'),
    ]
    assert getAKAsInLanguage(movie, 'en') == ['English title']
    assert getAKAsInLanguage(
        movie, 'Italian', _searchedTitle='Legacy title'
    ) == ['Legacy title', 'Titolo italiano']


def test_sort_akas_handles_equal_titles_with_different_languages():
    movie = Movie(
        data={
            'title': 'Same title',
            'akas': [
                {'title': 'Same title', 'language': 'en'},
                {'title': 'Same title', 'language': 'it'},
            ],
        }
    )

    scores = sortAKAsBySimilarity(movie, 'Same title', _titlesOnly=False)

    assert scores == [
        (1.0, 'Same title', None),
        (1.0, 'Same title', 'en'),
        (1.0, 'Same title', 'it'),
    ]
    assert sortAKAsBySimilarity(
        movie, 'Same title', _preferredLang='it'
    )[0] == 'Same title'


def test_text_and_container_formatters_work_with_caller_data():
    text_notes = makeTextNotes(
        '%(text)s<if notes> [%(notes)s]</if notes>'
    )
    assert text_notes('A summary::A source') == 'A summary [A source]'
    assert text_notes('A summary') == 'A summary'

    formatter = makeObject2Txt(
        movieTxt='%(title)s [%(movieID)s]',
        personTxt='%(name)s [%(personID)s]',
        characterTxt='%(name)s [%(characterID)s]',
        companyTxt='%(name)s [%(companyID)s]',
    )
    objects = [
        Movie(movieID='0000009', data={'title': 'Miss Jerry'}),
        Person(personID='0000001', data={'name': 'Fred Astaire'}),
        Character(characterID='1', data={'name': 'Hero'}),
        Company(companyID='2', data={'name': 'Example Studio'}),
    ]

    assert formatter(objects) == (
        'Miss Jerry [0000009] / Fred Astaire [0000001] / '
        'Hero [1] / Example Studio [2]'
    )


def test_reference_link_formatter_works_with_explicit_reference_maps():
    formatter = makeModCGILinks(
        movieTxt='<movie id="%(movieID)s">%(title)s</movie>',
        personTxt='<person id="%(personID)s">%(name)s</person>',
    )
    titles = {
        'Miss Jerry (1894)': Movie(
            movieID='0000009', data={'title': 'Miss Jerry', 'year': 1894}
        ),
    }
    names = {
        'Fred Astaire': Person(
            personID='0000001', data={'name': 'Fred Astaire'}
        ),
    }

    formatted = formatter(
        "_Miss Jerry (1894)_ (qv) and 'Fred Astaire' (qv)",
        titles,
        names,
    )

    assert formatted == (
        '<movie id="0000009">Miss Jerry (1894)</movie> and '
        '<person id="0000001">Fred Astaire</person>'
    )


@pytest.mark.parametrize(
    ('url', 'attribute', 'expected'),
    [
        ('https://www.imdb.com/title/tt0000009/', 'movieID', '0000009'),
        ('https://www.imdb.com/name/nm0000001/', 'personID', '0000001'),
        ('https://www.imdb.com/title/tt123456789/', 'movieID', '123456789'),
    ],
)
def test_get_by_url_uses_current_s3_retrieval(url, attribute, expected):
    item = get_byURL(
        url,
        kwds={'accessSystem': 's3', 'uri': f'sqlite:///{PARTIAL_DB}'},
    )

    assert getattr(item, attribute) == expected


def test_get_by_url_rejects_unsupported_container_urls():
    with pytest.raises(
        IMDbError,
        match='unsupported IMDb URL type for S3 access system: ch',
    ):
        get_byURL('https://www.imdb.com/character/ch0000001/')


def test_resize_image_operates_on_a_caller_provided_url():
    image = 'https://m.media-amazon.com/images/M/MV5Bexample._V1_.jpg'

    assert resizeImage(image, width=320) == (
        'https://m.media-amazon.com/images/M/MV5Bexample._V1_SX320_.jpg'
    )


def test_web_parser_only_full_size_cover_helper_was_removed():
    assert not hasattr(helpers, 'fullSizeCoverURL')


def test_character_and_company_remain_usable_compatibility_containers():
    movie = Movie(movieID='0000009', data={'title': 'Miss Jerry'})
    character = Character(
        characterID='1',
        data={
            'name': 'The Hero',
            'akas': ['Hero'],
            'filmography': [movie],
        },
    )
    company = Company(
        companyID='2',
        data={
            'name': 'Example Studio',
            'production companies': [movie],
        },
    )

    assert character['also known as'] == ['Hero']
    assert character['long imdb name'] == 'The Hero'
    assert movie in character
    assert company['production company'] == [movie]
    assert company['long imdb name'] == 'Example Studio'
    assert movie in company


@pytest.mark.parametrize(
    ('kind', 'plain', 'ptdf'),
    [
        ('movie', 'X (1999)', 'X (1999)'),
        ('tv series', 'X (1999)', '"X" (1999)'),
        ('tv mini series', 'X (1999)', '"X" (1999) (mini)'),
        ('tv movie', 'X (1999)', 'X (1999) (TV)'),
        ('video movie', 'X (1999)', 'X (1999) (V)'),
        ('video game', 'X (1999)', 'X (1999) (VG)'),
    ],
)
def test_build_title_only_decorates_the_plain_text_data_file_format(
        kind, plain, ptdf):
    data = {'title': 'X', 'kind': kind, 'year': '1999'}

    assert build_title(data) == plain
    assert build_title(data, ptdf=True) == ptdf


def test_build_title_separates_series_and_episode_without_quotes():
    episode = {
        'title': 'Ep', 'kind': 'episode', 'year': '2001',
        'season': 2, 'episode': 5,
        'episode of': {'title': 'X', 'kind': 'tv series', 'year': '1999'},
    }

    assert build_title(episode) == 'X: Ep (2001)'
    assert build_title(episode, ptdf=True) == '"X" (1999) {Ep (#2.5)}'


def test_analyze_title_still_accepts_quoted_series_input():
    assert analyze_title('"X" (1999)') == {
        'title': 'X', 'year': 1999, 'kind': 'tv series',
    }
    episode = analyze_title('"X" Ep (2001)')
    assert episode['kind'] == 'episode'
    assert episode['episode of'] == {'title': 'X', 'kind': 'tv series'}


def test_same_title_comparison_still_distinguishes_kinds():
    series = Movie(data={'title': 'X', 'kind': 'tv series', 'year': '1999'})
    movie = Movie(data={'title': 'X', 'kind': 'movie', 'year': '1999'})

    assert series['long imdb title'] == movie['long imdb title']
    assert not series.isSameTitle(movie)
    assert series.isSameTitle(Movie(data=dict(series.data)))


def test_to_dict_expands_one_level_and_references_nested_containers():
    known = Movie(movieID='0000002', data={
        'title': 'Other', 'year': '1990', 'kind': 'movie', 'genres': ['x'],
    })
    actor = Person(
        personID='0000007', data={'name': 'Ann Actor', 'known for': [known]},
        currentRole=['Hero', 'Villain'], billingPos=1, notes='uncredited',
    )
    movie = Movie(movieID='0000001', data={
        'title': 'Main', 'year': '1999', 'kind': 'tv series',
        'cast': [actor], 'rating': 7.5,
    })

    data = toDict(movie)

    assert data == {
        'movieID': '0000001',
        'imdbID': 'tt0000001',
        'title': 'Main',
        'year': '1999',
        'kind': 'tv series',
        'cast': [{
            'personID': '0000007',
            'imdbID': 'nm0000007',
            'name': 'Ann Actor',
            'currentRole': ['Hero', 'Villain'],
            'notes': 'uncredited',
            'billingPos': 1,
        }],
        'rating': 7.5,
        'long imdb title': 'Main (1999)',
    }
    assert json.loads(json.dumps(data)) == data
    nested = toDict(movie, depth=2)['cast'][0]['known for']
    assert nested == [{
        'movieID': '0000002', 'imdbID': 'tt0000002',
        'title': 'Other', 'year': '1990', 'kind': 'movie',
    }]


def test_to_dict_serializes_episode_structure_with_string_keys():
    episode = Movie(movieID='0000003', data={
        'title': 'Ep', 'kind': 'episode', 'seasonNr': 1, 'episodeNr': 2,
        'rating': 8.0, 'votes': 10, 'genres': ['drama'],
    })
    series = Movie(movieID='0000001', data={
        'title': 'Main', 'episodes': {1: {2: episode}},
    })

    assert toDict(series)['episodes'] == {'1': {'2': {
        'movieID': '0000003', 'imdbID': 'tt0000003', 'title': 'Ep',
        'kind': 'episode', 'seasonNr': 1, 'episodeNr': 2,
        'rating': 8.0, 'votes': 10,
    }}}


def test_to_dict_of_retrieved_movie_and_person_is_json_serializable(ia):
    movie = ia.get_movie('9', info=['main', 'episodes'])
    person = ia.get_person('1')

    assert toDict(movie)['imdbID'] == 'tt0000009'
    assert toDict(person)['imdbID'] == 'nm0000001'
    json.dumps([toDict(movie, depth=3), toDict(person, depth=3)])
