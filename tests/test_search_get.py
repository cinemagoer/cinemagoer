import pytest

from imdb._exceptions import IMDbError


def test_search_and_get_person(ia):
    people = ia.search_person('Fred Astaire', results=5)
    assert people

    person = next(
        item for item in people
        if item.get('name') == 'Fred Astaire' and item.get('primary profession')
    )
    assert person.personID == '0000001'
    assert person['name'] == 'Fred Astaire'
    assert person.current_info == []

    fetched = ia.get_person(str(person.personID))
    assert fetched.personID == person.personID
    assert fetched['name'] == 'Fred Astaire'
    assert fetched['first name'] == 'Fred'
    assert fetched['last name'] == 'Astaire'
    assert fetched['primary profession'] == ['actor', 'miscellaneous', 'producer']
    assert len(fetched['known for']) == 4
    assert all(
        isinstance(movie.movieID, str) and len(movie.movieID) >= 7
        for movie in fetched['known for']
    )
    assert fetched.current_info == ['main', 'filmography', 'biography']


def test_search_and_get_movie(ia):
    movies = ia.search_movie('Miss Jerry', results=5)
    assert movies

    movie = next(
        item for item in movies
        if item.get('title') == 'Miss Jerry' and item.get('year') == '1894'
    )
    assert movie.movieID == '0000009'
    assert movie['title'] == 'Miss Jerry'
    assert movie['year'] == '1894'
    assert movie['rating'] == 5.3
    assert movie['votes'] == 240
    assert movie.current_info == []
    assert ia.get_imdbID(movie) == '0000009'
    assert ia.get_imdbURL(movie).endswith('/title/tt0000009/')

    fetched = ia.get_movie(str(movie.movieID))
    assert fetched.movieID == movie.movieID
    assert fetched == movie
    assert fetched['title'] == 'Miss Jerry'
    assert fetched['kind'] == 'movie'
    assert fetched['year'] == '1894'
    assert len(fetched['cast']) == 4
    assert all(
        isinstance(person.personID, str) and len(person.personID) >= 7
        for person in fetched['cast']
    )
    assert fetched.current_info == ['main', 'plot']


def test_search_aka_results_include_base_title_fields(ia):
    movies = ia.search_movie('The Clown and His Dogs', results=5)

    assert movies
    movie = movies[0]
    assert movie.movieID == '0000002'
    # The result carries the title's own name; the alternative title that
    # matched the query is reported as its only AKA.
    assert movie['title'] == 'Le clown et ses chiens'
    assert movie['akas'][0]['title'] == 'The Clown and His Dogs'
    assert movie['kind'] == 'short'
    assert movie['year'] == '1892'
    assert movie['genres'] == ['animation', 'short']
    assert movie['runtimes'] == [5]


@pytest.mark.parametrize(
    ('getter', 'attribute', 'value', 'expected'),
    [
        ('get_movie', 'movieID', 9, '0000009'),
        ('get_movie', 'movieID', '9', '0000009'),
        ('get_movie', 'movieID', '0000009', '0000009'),
        ('get_movie', 'movieID', 'tt0000009', '0000009'),
        ('get_movie', 'movieID', 'TT0000009', '0000009'),
        ('get_person', 'personID', 1, '0000001'),
        ('get_person', 'personID', '1', '0000001'),
        ('get_person', 'personID', '0000001', '0000001'),
        ('get_person', 'personID', 'nm0000001', '0000001'),
        ('get_person', 'personID', 'NM0000001', '0000001'),
        ('get_movie', 'movieID', 12345678, '12345678'),
        ('get_movie', 'movieID', 'tt12345678', '12345678'),
        ('get_person', 'personID', 12345678, '12345678'),
        ('get_person', 'personID', 'nm12345678', '12345678'),
    ],
)
def test_get_normalizes_supported_imdb_id_inputs(
        ia, getter, attribute, value, expected):
    item = getattr(ia, getter)(value)

    assert getattr(item, attribute) == expected


@pytest.mark.parametrize(
    ('getter', 'value'),
    [
        ('get_movie', 'nm0000001'),
        ('get_movie', 'not-an-id'),
        ('get_person', 'tt0000009'),
        ('get_person', -1),
    ],
)
def test_get_rejects_invalid_imdb_id_inputs(ia, getter, value):
    with pytest.raises(IMDbError, match='invalid .* IMDb id'):
        getattr(ia, getter)(value)


# The titles below are the complete records listed in partial-titles.txt.
@pytest.mark.parametrize(
    ('movie_id', 'kind', 'long_title'),
    [
        ('0133093', 'movie', 'The Matrix (1999)'),
        ('0389564', 'tv series', 'The 4400 (2004-2007)'),
        ('0185906', 'tv mini series', 'Band of Brothers (2001)'),
        ('0067023', 'tv movie', 'Duel (1971)'),
        ('0328832', 'video movie', 'The Animatrix (2003)'),
        ('2140553', 'video game', 'The Last of Us (2013)'),
        ('13623136', 'tv special', 'The Guardians of the Galaxy Holiday Special (2022)'),
        ('0064349', 'tv short', 'Frosty the Snowman (1969)'),
        ('0000417', 'short', 'A Trip to the Moon (1902)'),
        ('15258334', 'tv pilot', 'TV Pilot (1991)'),
        ('0502803', 'episode', 'The 4400: Pilot: Part 2 (2004)'),
    ],
)
def test_get_movie_exposes_public_kinds_and_plain_titles(ia, movie_id, kind, long_title):
    movie = ia.get_movie(movie_id)

    assert movie['kind'] == kind
    assert movie['long imdb title'] == long_title


def test_get_movie_returns_cross_referenced_record(ia):
    movie = ia.get_movie('0133093')

    assert [(person.personID, person['name'], str(person.currentRole)) for person in movie['cast'][:3]] == [
        ('0000206', 'Keanu Reeves', 'Neo'),
        ('0000401', 'Laurence Fishburne', 'Morpheus'),
        ('0005251', 'Carrie-Anne Moss', 'Trinity'),
    ]
    assert [person['name'] for person in movie['director']] == ['Lana Wachowski', 'Lilly Wachowski']
    assert movie['genres'] == ['action', 'sci-fi']
    assert movie['runtimes'] == [136]
    assert movie['rating'] > 8
    assert movie['votes'] > 2_000_000
    assert any(aka['title'] == 'Matrix' for aka in movie['akas'])


def test_get_movie_principal_categories_use_spaces(ia):
    movie = ia.get_movie('0133093')

    assert [person.personID for person in movie['casting director']] == ['0278139', '0938441']
    assert [person.personID for person in movie['production designer']] == ['0665517']
    assert not any('_' in key for key in movie.keys())
    # The underscore spellings of earlier releases still work as aliases.
    assert movie['casting_director'] == movie['casting director']
    assert movie.get('production_designer') == movie['production designer']


def test_primary_profession_is_a_list_with_spaces(ia):
    person = ia.get_person('0000003')
    assert person['primary profession'] == ['actress', 'music department', 'producer']

    found = ia.search_person('Fred Astaire', results=1)[0]
    assert found['primary profession'] == ['actor', 'miscellaneous', 'producer']


def test_series_ended_in_its_start_year_shows_one_year(ia):
    movie = ia.get_movie('0071033')

    assert movie['kind'] == 'tv series'
    assert movie['year'] == '1974'
    assert movie['long imdb title'] == 'Planet of the Apes (1974)'
    found = [item for item in ia.search_movie('Planet of the Apes', results=20) if item.movieID == '0071033']
    assert found and found[0]['year'] == '1974'


def test_get_movie_omits_missing_year_rating_runtime_and_genres(ia):
    movie = ia.get_movie('0121158')

    assert movie['title'] == 'Complica'
    for key in ('year', 'rating', 'votes', 'runtimes', 'genres'):
        assert key not in movie
    assert movie['long imdb title'] == 'Complica (????)'
    assert 'None' not in movie.summary()

    found = ia.search_movie('Complica', results=1)[0]
    assert found.movieID == '0121158'
    assert 'genres' not in found
    assert found['long imdb title'] == 'Complica (????)'


@pytest.mark.parametrize(
    ('query', 'movie_id', 'title', 'matched_aka'),
    [
        ('La vita è bella', '0118799', 'Life Is Beautiful', 'La vita è bella'),
        ('Sen to Chihiro no kamikakushi', '0245429', 'Spirited Away', 'Sen to Chihiro no kamikakushi'),
        ('Amelie', '0211915', 'Amélie', 'Amelie'),
        ('Matrix', '0133093', 'The Matrix', 'Matrix'),
    ],
)
def test_search_alternative_title_reports_primary_title(ia, query, movie_id, title, matched_aka):
    movie = ia.search_movie(query, results=1)[0]

    assert movie.movieID == movie_id
    assert movie['title'] == title
    assert [aka['title'] for aka in movie['akas']] == [matched_aka]


@pytest.mark.parametrize(
    ('query', 'movie_id'),
    [
        ('the 4400', '0389564'),
        ('THE 4400', '0389564'),
        ('$', '0068152'),
        ('el', '0045361'),
    ],
)
def test_search_finds_titles_without_soundex(ia, query, movie_id):
    assert ia.search_movie(query, results=1)[0].movieID == movie_id


def test_search_person_known_for_titles_are_resolved(ia):
    person = ia.search_person('Carrie-Anne Moss', results=1)[0]

    assert person.personID == '0005251'
    known_for = {movie.movieID: movie['long imdb title'] for movie in person['known for']}
    assert known_for['0133093'] == 'The Matrix (1999)'
    assert len(known_for) == 4
    assert all(known_for.values())
