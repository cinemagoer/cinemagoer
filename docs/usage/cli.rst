Command-line interface
======================

The installed :command:`cinemagoer` command searches and retrieves movies and
people from a populated dataset database. Select the database with ``--uri``,
the ``CINEMAGOER_S3_URI`` environment variable, or the normal Cinemagoer
configuration file::

  cinemagoer --uri sqlite:///cinemagoer.db search movie "Miss Jerry" -n 5
  cinemagoer --uri sqlite:///cinemagoer.db search person "Fred Astaire" --first
  cinemagoer --uri sqlite:///cinemagoer.db get movie tt0000009
  cinemagoer --uri sqlite:///cinemagoer.db get person nm0000001

The repository also provides :file:`bin/cinemagoer-cli`, a thin executable
wrapper around the same implementation. It is useful when working from a
source checkout and is installed as :command:`cinemagoer-cli` for distributors
that use the declared script files. The :command:`cinemagoer` console entry
point remains the preferred installed command::

  uv run ./bin/cinemagoer-cli --uri sqlite:///cinemagoer.db get movie tt0000009

Help is available without a configured database. Use ``help``, ``--help``, or
``-h`` for an overview, database setup guidance, and examples. For details of a
command, use ``help COMMAND``, ``COMMAND help``, or put ``--help`` (or ``-h``)
after its name::

  cinemagoer --help
  cinemagoer help search
  cinemagoer search -h
  cinemagoer help get
  cinemagoer search help
  cinemagoer get help

The same help forms work with :command:`cinemagoer-cli`. Help exits with status
``0``; an unknown help topic exits with status ``2``. Global options such as
``--uri`` and ``--debug`` go before the command.

``-n`` must be a positive integer. Movie and person IDs can be supplied as
digits or with their usual ``tt`` and ``nm`` prefixes.

Item types
----------

The first argument of ``search`` and ``get`` says what to look for. IMDb
stores every kind of title, series and episodes included, as a "movie", so
``search movie`` returns titles of any kind. The other title words restrict a
search to the kinds they imply:

====================== ====================================
Type                   Searched kinds
====================== ====================================
``movie``, ``title``   every kind of title
``tvshow``, ``series`` ``tv series`` and ``tv mini series``
``short``              ``short`` and ``tv short``
``episode``            ``episode``
``person``, ``name``   people
====================== ====================================

For example::

  cinemagoer --uri sqlite:///cinemagoer.db search tvshow "the 4400" --first
  cinemagoer --uri sqlite:///cinemagoer.db search short "the kid" -n 5

``--kind`` narrows the kinds implied by the type: ``search tvshow lost --kind
"tv mini series"`` only lists mini series. A ``--kind`` outside the implied
set is an argument error. Type words are case-insensitive.

With ``get``, every title word is an alias of ``movie`` and ``name`` is an
alias of ``person``; the IMDb id alone selects the item.

Filtering and sorting
---------------------

Movie searches accept filters and sorting options. They are applied to the
results returned by the search, before ``--first`` selects a result, so a
command can reliably pick a popular or recent match::

  cinemagoer --uri sqlite:///cinemagoer.db \
      search movie "the uprising" --year 2026 --sort votes
  cinemagoer --uri sqlite:///cinemagoer.db \
      search movie "the matrix" --kind movie --min-votes 1000 --first
  cinemagoer --uri sqlite:///cinemagoer.db \
      search movie "love" --genre drama --max-rating 6 --sort votes
  cinemagoer --uri sqlite:///cinemagoer.db \
      search movie "miss jerry" --sort year --order desc -n 5

The filters are:

``--year YEAR``
  Keep results whose start year is ``YEAR``. For a series with a
  ``2008-2010`` range, the start year is ``2008``.

``--year-window YEARS``
  Widen ``--year`` by ``YEARS`` in both directions. The default is ``0``.

``--kind KIND``
  Keep one title kind, such as ``movie``, ``short``, or ``"tv series"``. Repeat
  the option to accept several kinds.

``--genre GENRE``
  Keep results with ``GENRE`` in their genre list. Repeat the option to accept
  several genres; a result matches when it has any of them.

``--min-rating RATING``, ``--max-rating RATING``
  Keep results rated at least or at most ``RATING`` (between ``0`` and
  ``10``). Either bound can be used on its own.

``--min-votes VOTES``, ``--max-votes VOTES``
  Keep results with at least or at most ``VOTES`` votes. Either bound can be
  used on its own.

``--min-runtime MINUTES``, ``--max-runtime MINUTES``
  Keep results whose runtime is within the given bounds. Either bound can be
  used on its own. Results without a runtime are excluded when a runtime
  filter is active.

A minimum bound must not be greater than its matching maximum bound; the
command reports an argument error otherwise.

Start-year bounds are applied by the search query itself, so widening
``--year`` does not lose titles that would fall outside the default relevance
page. The remaining filters and sorting are applied to the results returned by
that query. Combine them with a larger ``-n`` when the database has many
similarly named titles and the wanted result may not be in the default 20
candidates.

The sort options are:

``--sort {relevance,year,title,rating,votes}``
  Select the sort key. The default is ``relevance``, which preserves the
  search engine's similarity ranking.

``--order {asc,desc}``
  Select the sort direction. The default is ascending for ``year`` and
  ``title``, and descending for ``relevance``, ``rating``, and ``votes``.
  Ascending relevance is not meaningful and is rejected.

Results without the sort key are placed last. Rating and vote sorts use the
other value as a tie-breaker. Movie listings include ``rating`` and ``votes``
columns when the database has rating data, so the sort order is visible.
Since ``--first`` uses the sorted, filtered order, combining it with
``--sort`` and the filters gives automation a deterministic selection.

Filters and sorting apply only to movie searches.

When an item is displayed on its own, either through ``search ... --first`` or
``get``, the command appends the IMDb id and the IMDb web page URL after the
item summary, so the selected record can be identified without guessing::

  $ cinemagoer --uri sqlite:///cinemagoer.db get movie tt0000009
  Movie
  =====
  Title: Miss Jerry (1894)
  Kind: movie.
  ...
  IMDb ID: tt0000009
  IMDb page: https://www.imdb.com/title/tt0000009/

The plain ``search`` listing already shows the IMDb id for every result. Movie
listings also have a ``kind`` column (``movie``, ``tv series``, ``episode``,
...), because titles are printed without decorations: a series is listed as
``The 4400 (2004-2007)``, not as ``"The 4400" (2004)``::

  $ cinemagoer --uri sqlite:///cinemagoer.db search movie "Miss Jerry" -n 1
    # IMDb id rating votes kind  title
  === ======= ====== ===== ===== =====
    1 0000009    5.2   238 movie Miss Jerry (1894)

Exit status
-----------

The command uses these exit statuses:

* ``0`` when the search or retrieval succeeds;
* ``1`` when a search has no results, an ID is not present, or Cinemagoer
  reports an expected database/runtime error; and
* ``2`` when command-line arguments are invalid.

Expected failures print one concise message to standard error. Add the global
``--debug`` option before the command to retain the exception traceback while
diagnosing a failure::

  cinemagoer --debug --uri sqlite:///cinemagoer.db get movie tt0000009
