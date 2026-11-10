Series
======

As on the IMDb site, each TV series and also each of a TV series' episodes is
treated as a regular title, just like a movie. The ``kind`` key can be used
to distinguish series and episodes from movies:

.. code-block:: python

   >>> series = ia.get_movie('0389564')
   >>> series
   <Movie id:0389564[s3] title:_The 4400 (2004-2007)_>
   >>> series['kind']
   'tv series'
   >>> episode = ia.get_movie('0502803')
   >>> episode
   <Movie id:0502803[s3] title:_The 4400: Pilot: Part 2 (2004)_>
   >>> episode['kind']
   'episode'

The S3 dataset backend provides the ``episodes`` infoset, which expands a
series into nested season/episode dictionaries:

.. code-block:: python

   >>> series = ia.get_movie('0988824', info=['episodes'])
   >>> series['number of episodes']
   501
   >>> numbered_episodes = series['episodes'][1]
   >>> numbered_episodes[500]['title']
   'Iwai no kotoba'

Episodes without a season number are grouped under ``'unknown season'``.
Within a season, episodes normally use their episode number as the dictionary
key. If the number is missing or duplicates another entry, the IMDb title ID
(for example, ``'tt6163054'``) is used so that no episode is discarded.

Use :meth:`imdb.IMDbBase.update_series_seasons` to retrieve only selected
seasons. Episode years come from ``title.basics.tsv.gz``, so callers can also
group the returned objects by their ``year`` key without fetching separate
year pages.

If you already know an episode IMDb id, you can retrieve it directly and read
its episode metadata fields from ``title.episode.tsv.gz`` (for example,
``seasonNr`` and ``episodeNr`` when present).

The title of the episode doesn't contain the title of the series:

.. code-block:: python

   >>> episode['title']
   'Fear Itself'
   >>> episode.get('kind')
   'episode'

Depending on imported rows, episode objects can also include a reference to
their parent series.


Titles
------

Long titles are plain: ``build_title()``, and therefore the ``long imdb title``
key and the string form of a :class:`Movie <imdb.Movie.Movie>`, return
``The Series (2004)`` for a series and ``The Series: An Episode (2005)`` for
an episode. The kind of a title is not encoded in the string; read the
``kind`` key instead.

.. note::

   Earlier releases quoted TV series (``"The Series" (2004)``), wrote episodes
   as ``"The Series" An Episode (2005)`` and appended ``(TV)``, ``(V)``,
   ``(mini)`` or ``(VG)`` for some kinds. Code that inspected the long title
   to recognize a series must use ``movie['kind']``.

``build_title()`` takes an optional ``ptdf`` argument. When it is true, the
historical format of the plain text data files is produced, with its
decorations: ``"The Series" (2004)`` for a series, ``"The Series" (2004)
{An Episode (#2.5)}`` for an episode, and the kind suffixes.

``analyze_title()`` still accepts the quoted forms as input, both the old
display format (``"The Series" The Episode (2005)``) and the plain text data
files format (``"The Series" (2004) {The Episode (#ser.epi)}``).

For example, if you call the function::

  analyze_title('"The Series" The Episode (2005)')

the result will be::

  {
      'kind': 'episode',        # kind is set to 'episode'
      'year': 2005,             # release year of this episode
      'title': 'The Episode',   # episode title
      'episode of': {           # 'episode of' will contain
          'kind': 'tv series',  # information about the series
          'title': 'The Series'
      }
  }


The ``episode of`` key can be a dictionary or a ``Movie`` instance
with the same information.


Person-level episode breakdown infosets are not available in the S3 dataset
backend.
