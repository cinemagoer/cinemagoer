def test_person_in_movie(ia):
    movie = ia.get_movie('1')  # Carmencita
    person = movie['cast'][0]
    assert person in movie


def test_key_in_movie(ia):
    movie = ia.get_movie('9')  # Miss Jerry
    assert 'cast' in movie
    assert 'director' in movie


def test_movie_in_person(ia):
    person = ia.get_person('1')  # Fred Astaire
    movie = person['known for'][0]
    assert movie in person


def test_key_in_person(ia):
    person = ia.get_person('1')  # Fred Astaire
    assert 'known for' in person
    assert 'primary profession' in person


def test_key_aliases_in_containers():
    from imdb.Character import Character
    from imdb.Company import Company
    from imdb.Movie import Movie
    from imdb.Person import Person

    movie = Movie(data={'title': 'A Title', 'casting director': [], 'director': []})
    assert 'casting_director' in movie
    assert 'directors' in movie
    assert 'production_designer' not in movie
    assert 'nothing' not in movie

    assert 'bio' in Person(data={'name': 'A Name', 'mini biography': ['text']})
    assert 'bio' in Character(data={'name': 'A Name', 'biography': 'text'})
    assert 'distributor' in Company(data={'name': 'A Name', 'distributors': []})
    assert 'bio' not in Person(data={'name': 'A Name'})
