.. _testing:

How to test
===========

Cinemagoer has a test suite based on `pytest`_. Install the locked development
environment and compile the ignored translation catalogs first::

   uv sync --locked --group dev
   uv run python rebuildmo.py

Then run the suite from the top-level directory::

   uv run pytest

You can execute a specific test module::

   uv run pytest tests/test_in_operator.py

Or execute test functions that match a given keyword::

   uv run pytest -k cover


Base package
------------

The default ``dev`` group includes SQLAlchemy so its adapter tests can run. To
test the base package without SQLAlchemy, install only the test tools::

   uv sync --locked --no-default-groups --group test
   uv run --no-default-groups --group test python rebuildmo.py
   uv run --no-default-groups --group test pytest

This is the dependency mode used by the required Python-version and coverage
CI jobs. SQLAlchemy-specific tests are expected to skip in this environment;
native SQLite behavior and the actionable missing-extra error must pass.


Quality checks
--------------

Run the same required quality environments used by CI with::

   uv run --no-default-groups --group tox tox run -e coverage,style,docs

The individual underlying commands are::

   uv run --no-default-groups --group test pytest --cov --cov-report=term-missing
   uv run --no-default-groups --group style ruff check --preview imdb tests build_support.py rebuildmo.py tools
   uv run --no-default-groups --group doc sphinx-build -W --keep-going -b html docs docs/_build


tox
---

The tox configuration covers Python 3.10 through 3.14, coverage, style, and
documentation. Run every configured environment with::

   uv run --no-default-groups --group tox tox

Run a specific Python or quality environment with::

   uv run --no-default-groups --group tox tox run -e py314
   uv run --no-default-groups --group tox tox run -e style

Additional pytest arguments can be passed after ``--``::

   uv run --no-default-groups --group tox tox run -e py314 -- pytest -k cover


S3 dataset
----------

Tests run against the dataset-backed access system. To test with your own
database generated from IMDb non-commercial datasets, define the
``CINEMAGOER_S3_URI`` environment variable::

   CINEMAGOER_S3_URI='sqlite:///cinemagoer.db' \
       uv run --no-default-groups --group test pytest

You can populate this database with :file:`s32cinemagoer.py` before running
the test suite.


Test databases
--------------

Without ``CINEMAGOER_S3_URI`` the suite reads :file:`tests/partial.db`, a small
SQLite database imported from reduced dataset files. Prefer one of these, in
this order, when a test needs data:

#. Rows already in :file:`tests/partial.db`.
#. A database built for the test with the ``dataset_db`` fixture of
   :file:`tests/conftest.py`. It creates a complete, indexed schema from rows
   given as dictionaries and computes the soundex columns, so a test states
   only the data it is about::

      def test_series_are_listed(dataset_db):
          uri = dataset_db(title_basics=[
              {'tconst': 1, 'primaryTitle': 'Kindred',
               'titleType': 'tv series', 'startYear': 2004},
          ])
          with Cinemagoer('s3', uri=uri) as ia:
              ...

#. New rows in :file:`tests/partial.db`, for cases that need real dataset
   records.

:file:`bin/s3-reduce` creates the reduced dataset files. By default it keeps
the first rows of each file; those rows are unrelated to each other, so a
title kept that way usually has no cast, ratings, or episodes among the kept
rows. Its ``--titles`` option adds complete records for chosen titles: their
ratings, alternative titles, crew and principals, the people those name, the
titles the people are known for, the series of a listed episode, and the
first episodes of a listed series (``--episodes N``, 10 by default).

:file:`tests/partial-titles.txt` lists the titles the fixture is meant to
contain and why. To rebuild the fixture from a dataset download::

   bin/s3-reduce --titles tests/partial-titles.txt /path/to/tsv.gz/files/
   bin/s32cinemagoer.py /path/to/tsv.gz/files/partials/ \
       sqlite:///tests/partial.db

``s3-reduce`` writes its output to a :file:`partials` directory inside the
dataset directory. The checked-in fixture was built from the dataset snapshot
of 2026-11-10.

Ratings, vote counts, and the rows at the head of each file change between
dataset snapshots, so tests that assert such values need to be reviewed after
a rebuild. A listed title can also stop being an example of its case (a title
without a year may gain one): check the comments in
:file:`tests/partial-titles.txt` against the new data.


.. _pytest: https://pytest.org/
