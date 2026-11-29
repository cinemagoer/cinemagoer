# Cinemagoer improvement plan

Written 2026-11-10 against `master` at `66abe6d`; updated 2026-11-29 for
release `2026.11.29`. The approved plan for the open Feature issues (#576,
#574, #573) is implemented; section 1 records what shipped and how it deviates
from the plan, section 3 lists the work that is still open. The original plan
text is in the history of this file (`git log -p PLAN_IMPROVEMENTS.md`).

Statements are marked where they are not direct observations:

- **Observed**: read in the source, or reproduced against `tests/partial.db`
  or the full 2026-11-10 dataset database.
- **Derived**: follows from the source, not reproduced.
- **Unverified**: needs measurement or an external check before acting.

## 1. Status on 2026-11-29

Checks at `9826d8d`: `uv run pytest` 342 passed, 1 skipped; coverage 77%;
Ruff clean; Sphinx `-W` clean; sdist and wheel verified with
`tools/verify_distributions.py`. Search and retrieval changes were also
checked on a full 2026-11-10 SQLite database, on both adapters.

| Item | Commits | Notes |
| --- | --- | --- |
| Canonical title kinds | `c923980` | `tvMovie`, `video`, `tvPilot` → `tv movie`, `video movie`, `tv pilot`, also for older databases |
| #576 undecorated titles, kind column | `218d095`, `6f0432d` | `isSameTitle` still compares the decorated form, so kinds stay distinct |
| #573 search-type presets | `36efcbc` | `tvshow`/`series`, `short`, `episode`; type words are case-insensitive |
| #574 JSON output | `2d2471e` | `--format {text,json}`; `imdb.helpers.toDict` |
| #573 votes in ranking | `1064f10` | Deviation 1 |
| #573 filters and sort in the API | `ba95f56` | Deviations 2 and 3 |
| SQLite import into a new file | `e983f91` | Build file is `<database>.importing`, then `os.replace` |
| Fixture tooling and rebuild | `459466b`, `3b76624` | `s3-reduce --titles`, `tests/partial-titles.txt` |
| Titles without soundex; README | `48495b4` | Any capitalization; crash on article-only queries fixed |
| Plain titles and names in summaries | `6808d53`, `1c7fc54` | `summary(canonical=True)`, CLI `--canonical` |
| Principal categories with spaces | `65e275e`, `f561610` | `casting director`, …; underscore forms kept as `Movie` key aliases |
| `primary profession` as a list | `65e275e` | Values with spaces; incompatible, noted in `CHANGELOG.txt` |
| Same-year series show one year | `db05556` | `Band of Brothers (2001)` |
| `episode of` in episode search results | `3d1df27` | One batched lookup per result page (`get_episodes` in both adapters) |
| `in` resolves key aliases | `9826d8d` | All four containers |

(Commit hashes are abbreviated; check `git log` if history is rewritten.)

Deviations from the plan as written, all visible to users:

1. *Ranking.* Votes are compared before the kind weight, not after it.
   With the planned order, `search movie lost` listed three films before the
   series with 680,114 votes. Similarity still comes first.
2. *AKA matches.* A title found through an alternative title is reported
   under its primary title, with the matched alternative title as its single
   `akas` entry; the CLI prints `Amour (2012) [aka Love]`.
3. *Sorting.* `sort`/`sort_dir` reorder the `results` most relevant titles
   that pass the filters. Sorting the whole candidate pool was rejected: the
   pool holds every title with similarity ≥ 0.6, so a votes sort would put
   loosely similar blockbusters first.
4. *Search result data.* Person search results carry `known for` as `Movie`
   objects; `movieID`, `personID` and soundex values no longer leak into
   result data; `adult` is a boolean.

GitHub: #576 and #574 are closed. #573 is implemented and can be closed;
#557 is resolved by its last comment and can be closed.

## 2. Project goals used to judge the work

- The only data source is IMDb's non-commercial datasets, imported into a
  local SQL database and queried through the `s3` backend. Web parsing is out
  of scope (#557; `cinemagoerng` covers it).
- The base package has no third-party runtime dependency. Canonical `sqlite:`
  URIs use the standard-library `sqlite3`; other dialects need the
  `sqlalchemy` extra. Query and import adapters must stay in parity.
- The public surface (`imdb` package names, dictionary-like containers, key
  aliases, XML round trip) is preserved; a change to public keys or strings is
  a compatibility decision.
- The `cinemagoer` CLI is a first-class interface and is used for automation
  (`search ... --first`, `--format json`).

## 3. Open work

Ordered by value within each group. None is requested by an open issue.

### 3.1 Data exposed by the backend

**Person filmography (high).** `get_person_main` reads only `name_basics`, so
a person has `known for` and nothing else, although `get_person_infoset()`
lists `filmography`. `title_principals` links `nconst` to `tconst` with a
`category`, and `title_principals.nconst` is indexed, so principal credits can
be returned without a schema change: one query by `nconst`, one batched
`get_titles`, grouped by category (`actor`, `director`, …), newest first. Keep
it out of `main` (prolific people have thousands of rows) and state in
`docs/usage/data-interface.rst` that only principal credits are available.

**N+1 queries in `get_movie_main` (medium, derived).** Each principal triggers
one `name_basics` lookup and each of their `known for` titles one
`title_basics` lookup, about 50 single-row queries for ten principals; the
native adapter opens a connection per query. Collect the IDs first and use
batched lookups (`get_titles` exists; add `get_people`). Measure on a full
database.

**Missing people render as empty names (low, observed).**
`cinemagoer get movie tt0000009` on `tests/partial.db` prints `Director: .`
and `Cast:  (Miss Geraldine Holbrook), …`: 99 of the fixture's
`title_principals` rows have no `name_basics` row. The same happens for any
dangling `nconst`. Skip people without a name
in `Movie.summary()`, or print the `nm` ID.

**Job notes (low, observed).** A principal's `notes` is the dataset `job`
text, which for most categories repeats the category (`director`,
`producer`). Drop `notes` when it equals the category.

### 3.2 Search quality

**Non-Latin and accented titles (unverified impact).** `soundex` drops
leading characters outside `a-z` and codes only ASCII consonants. A title
with no ASCII letters has no soundex and is found through the exact-title
lookup only. Options: Unicode-fold before computing soundex (needs a
reimport, since `t_soundex` is stored), or an optional SQLite FTS5 index
built at import. Count `t_soundex IS NULL` rows in `title_basics` and
`title_akas` first.

**Unordered fuzzy candidate pool (unverified impact).** In `_bounded_rows`
the non-exact candidates are fetched with `LIMIT` and no `ORDER BY`, so for
a soundex group larger than the pool, storage order decides which rows are
scored. Ordering by votes needs a join or a denormalised vote count; evaluate
with `tools/benchmark_search.py`.

**Person search disambiguation (medium).** The CLI person listing shows only
the name. Show birth year, death year and `primary profession` (now a list)
as columns and add `--born` and `--profession` filters. Rank ties by number
of principal credits or known-for votes instead of `nconst DESC`.

### 3.3 CLI

- `get movie --info episodes` to print a series' episode list; the infoset is
  implemented and tested but unreachable from the CLI.
- `cinemagoer db info` (dataset date, row counts, importing version); needs
  the metadata table in 3.4.
- `cinemagoer db download` and `cinemagoer db import`. `bin/download-from-s3`
  is a POSIX shell script that requires `wget`; a standard-library `urllib`
  downloader with conditional requests makes it platform-independent. Keep
  the current scripts as thin wrappers; tests use local fixtures only.

### 3.4 Import

**Full-dataset timing (unverified).** No full SQLite import with the
build-then-replace path has been timed; it is covered by tests with small
archives only. Time one import before announcing the change widely.

**Metadata table (medium).** The database does not record its schema
version, source dates or importing version, so the library cannot detect an
old-format or stale database. Add a `cinemagoer_meta` key/value table written
at the end of the import and read lazily; treat its absence as unknown.

**Single-pass import (unverified).** Preflight decompresses and validates
every archive before the import reads them again. With the file replacement,
the SQLite destination is disposable until the final rename, so a single pass
is safe there. Profile first; the Python row transforms may dominate.

### 3.5 Tests and tooling

- `s3-reduce --episodes N` keeps the first N episodes in file (id) order, not
  season order: the fixture has 10 episodes of "The 4400" spread over seasons
  1 and 2. Select by season and episode number.
- Coverage gate is `fail_under = 60` with 77% measured; raise it.

### 3.6 Documentation

- A keys reference generated from `DB_TRANSFORM`: which keys exist per
  infoset and their types (`birth date` is an integer year, `primary
  profession` a list).
- A migration note for users of the web-parser releases listing what is no
  longer available (plots, full credits, companies, keywords, images).
- `pyproject.toml` and the docs have no type information; a `py.typed` marker
  and annotations on the access-system methods and helpers are low priority,
  since the dictionary-like containers limit what can be expressed.
