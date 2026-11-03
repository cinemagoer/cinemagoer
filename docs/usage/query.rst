Querying data
=============

Method descriptions:

``search_movie(title, results=None, _episodes=False)``
  Searches for the given title, and returns a list of Movie objects containing
  only basic information like the movie title and year, and with a "movieID"
  instance variable. The return parameter can be set to an integer value to
  specify how many results should be returned by search_movie. If _episodes is
  set to true then episodes containing the title parameter are also returned:

   - ``movieID`` is the identifier to pass to ``get_movie()`` in order to
     retrieve full information about the title. The S3 backend exposes it as a
     zero-padded digit string without the ``tt`` prefix.

``search_episode(title)``
  This is identical to ``search_movie()``, except that it is tailored
  to searching for titles of TV series episodes. Best results are expected
  when searching for just the title of the episode, *without* the title
  of the TV series.

``search_movie_advanced(title=None, adult=None, results=None, sort=None, sort_dir=None, title_types=None, year=None, year_window=0)``
  Adds adult, title-type, and start-year filters. ``adult=True`` selects adult
  titles, ``adult=False`` selects non-adult titles, and ``adult=None`` uses the
  instance's ``adultSearch`` policy. ``title_types`` accepts raw IMDb dataset
  values such as ``tvSeries`` and public values such as ``tv series``. ``year``
  restricts results to that start year, and ``year_window`` widens the range in
  both directions; the bounds are applied by the database query. Custom
  sorting is not supported by the S3 backend; passing ``sort`` or ``sort_dir``
  raises :class:`imdb.IMDbError`.

``get_movie(movieID)``
  This will fetch the needed data and return a Movie object for the movie
  referenced by the given movieID. The Movie class can be found in the Movie
  module. A Movie object presents basically the same interface of a Python's
  dictionary; so you can access, for example, the list of actors and actresses
  using the syntax ``movieObject['cast']``.

The ``search_person(name)``, ``get_person(personID)``,
methods work the same way as ``search_movie(title)`` and
``get_movie(movieID)``. Person IDs use the same canonical representation,
without the ``nm`` prefix. Both retrieval methods accept integers, digit
strings, and appropriately prefixed IMDb IDs as input.

The ``get_imdbID(MovieOrPersonObject)`` method returns the imdbID for
the given Movie or Person object.

The ``get_imdbURL(MovieOrPersonObject)`` method returns a string with the
main IMDb URL for the given Movie or Person object.

The ``update(MovieOrPersonObject)`` method takes an instance of a Movie
or Person class, and retrieves additional available information sets.

Remember that the ``search_*(txt)`` methods return objects with basic
information. In the S3 dataset backend, ``update()`` is mainly used to
retrieve the ``main`` infoset for those objects.

By default, both Movie and Person objects request only the ``main`` infoset.

Example:

.. code-block:: python

   # only basic information like the title will be printed.
   print(first_match.summary())
  # update the information for this movie.
   i.update(first_match)
  # now the object contains the available "main" dataset fields.
   print(first_match.summary())
  # retrieve all available infosets for this backend.
  i.update(first_match, 'all')
