# Cinemagoer improvement plan

Written 2026-11-10 against `master` at `66abe6d` (version `2026.11.03`).
Baseline at that commit: `uv run pytest` → 213 passed, 1 skipped.

This document plans the open GitHub issues of type "Feature" and records other
improvements found while reading the code and documentation. Section 0 records
what has been implemented since; sections 1 to 5 are the plan as approved.

Statements are marked where they are not direct observations:

- **Observed**: read in the source, or reproduced against `tests/partial.db`.
- **Derived**: follows from the source, but not reproduced on a full dataset
  database (none was available; `CINEMAGOER_S3_URI` was unset).
- **Unverified**: needs measurement or an external check before acting.

## 0. Status on 2026-11-10

Decisions taken by the maintainer on 2026-11-10: section 5 items 1 and 2 as
recommended; item 3 `--format`; item 4 accepted; item 5 replace the file.

Implemented on `master`, not pushed (`66abe6d..48495b4`). Checks at
`48495b4`: `uv run pytest` 296 passed, 1 skipped (267 passed without
SQLAlchemy); coverage 76%; Ruff clean; Sphinx `-W` clean; sdist and wheel
verified with `tools/verify_distributions.py`. Search behaviour was also
checked by hand on a full 2026-08-25 SQLite database, on both adapters.

| Plan item | Commit | Notes |
| --- | --- | --- |
| 2.1 canonical kinds | `c923980` | Confirmed on the full database: `tvMovie` 155,801 rows, `video` 330,527, `tvPilot` 1 |
| 2.2 #576 | `218d095`, `6f0432d` | `isSameTitle` still compares the decorated form, so kinds stay distinct |
| 2.4 a #573 presets | `36efcbc` | Also added `episode`; type words are case-insensitive |
| 2.3 #574 | `2d2471e` | `--format {text,json}`; `imdb.helpers.toDict` |
| 2.4 b #573 ranking | `1064f10` | See deviation 1 |
| 2.4 c #573 filters | `ba95f56` | See deviations 2 and 3 |
| 4.4 SQLite import swap | `e983f91` | Build file is `<database>.importing` |
| 4.5 fixture tooling | `459466b` | `s3-reduce --titles`, `tests/partial-titles.txt`, `dataset_db` test fixture |
| 4.2 no-soundex lookup, 4.6 README | `48495b4` | See below |

(Commit hashes are abbreviated; check `git log` if history is rewritten.)

Deviations from the plan as written, all visible to users:

1. *Ranking.* Votes are compared before the kind weight, not after it.
   With the planned order, `search movie lost` listed three films before the
   series with 680,114 votes. Similarity still comes first.
2. *AKA matches.* A title found through an alternative title is now reported
   under its primary title, with the matched alternative title as its single
   `akas` entry; the CLI prints `Amour (2012) [aka Love]`. Before, `title` was
   the alternative title, which made unrelated-looking rows and wrong JSON.
   `tests/test_search_get.py::test_search_aka_results_include_base_title_fields`
   was changed accordingly. AKA matches are also ranked with their real kind,
   year and votes, which they previously lacked at ranking time.
3. *Sorting.* `sort`/`sort_dir` reorder the `results` most relevant titles
   that pass the filters. Sorting the whole candidate pool was rejected: the
   pool holds every title with similarity ≥ 0.6, so a votes sort would put
   loosely similar blockbusters first.
4. *Search result data.* Person search results carry `known for` as `Movie`
   objects (one batched lookup); `movieID`, `personID` and soundex values no
   longer leak into result data; `adult` is a boolean.

Found and fixed while testing on the full database:

- A title without soundex (`The 4400`, `$`) was only found with the exact
  stored capitalization. The lookup now tries the usual capitalizations
  through the title index.
- Searching a title that is only an article (`El`, `Les`) raised
  `ZeroDivisionError`.

Fixture rebuild (2026-11-10): `tests/partial.db` was regenerated from the
2026-11-10 dataset snapshot with `s3-reduce --titles tests/partial-titles.txt`
(2,118 titles, 24 of them listed as complete records; the file grew from
188 KB to 1.1 MB). `tt0055086` no longer lacks year, rating and runtime in
that snapshot and was replaced by `tt0121158`; namesakes of "Lost" and "Love"
were added. Tests that read the listed records were added to
`test_search_get.py`, `test_search_ranking.py` and `test_s3_episodes.py`.
The rebuild exposed two bugs, both fixed: a title without year printed as
`Complica (None)` (now `(????)`), and a title without genres had
`genres == ['']` (now the key is absent).

Not done:

- No SQLite import of a full dataset was timed by this work; the swap is
  covered by tests with small archives only.
- Everything else in section 4: person filmography, batched lookups in
  `get_movie_main`, empty names in `Movie.summary()`, person-search columns
  and filters, `get movie --info episodes`, `db` subcommands, the metadata
  table, non-Latin search, the remaining documentation items.
- GitHub: nothing was closed or commented. #576 and #574 are fixed by the
  commits above; #573 can be closed; #557 is already resolved.

New observations, not yet planned:

- `get_movie` exposes the principal categories `casting_director` and
  `production_designer` with their raw underscore spelling; the other keys
  use spaces.
- `primary profession` is a comma-separated string, not a list.
- A director's `notes` is the literal job text (`director`), which is noise.
- Episode search results have no `episode of`, so the CLI lists an episode as
  `Lost (2001)` without its series.
- A series that started and ended in the same year prints as `2021-2021`.
- `s3-reduce --episodes N` keeps the first N episodes in file (id) order, not
  in season order: the fixture has 10 episodes of "The 4400" spread over
  seasons 1 and 2.
- Done on 2026-11-10: `Movie.summary()` and `Person.summary()` print plain
  titles and names; `summary(canonical=True)` and the CLI option
  `--canonical` (on `search` and `get`) give the canonical forms.
- Correction to 4.6: `docs/devel/test.rst` is current; the "older Makefile/tox
  setups" remark in `CLAUDE.md` is what is stale.

## 1. Project goals used to judge the work

From `README.rst`, `docs/` and `CLAUDE.md`:

- Since April 2026 the only data source is IMDb's non-commercial datasets,
  imported into a local SQL database and queried through the `s3` backend. Web
  parsing is out of scope (issue #557; `cinemagoerng` covers it).
- The base package has no third-party runtime dependency. Canonical `sqlite:`
  URIs use the standard-library `sqlite3`; other dialects need the
  `sqlalchemy` extra. Query and import adapters must stay in parity.
- The public surface (`imdb` package names, dictionary-like `Movie`/`Person`
  containers, key aliases, XML round trip) is preserved.
- The `cinemagoer` CLI is a first-class interface and is used for automation
  (`search ... --first`), which is where all three open Feature issues come
  from.

Consequences for this plan: features must work on both adapters, must not add
dependencies, must not require a reimport unless stated, and any change to
strings produced by public helpers is a compatibility decision, not a detail.

## 2. Open Feature issues

`gh issue list --state open` on 2026-11-10 returned four issues. Three have
type "Feature"; #557 has type "Task" and is effectively resolved by its last
comment (see 4.7).

| Issue | Title | State of the code |
| --- | --- | --- |
| #576 | Stop using old decorators for TV Series | Not started |
| #574 | JSON output of cinemagoer-cli | Not started |
| #573 | introduce sorting and filters on searches | Filters and sorting shipped in `39ae3fb`; follow-up requests in the comments are open |

A shared prerequisite (2.1) comes first because all three depend on a reliable
`kind` value.

### 2.1 Prerequisite: one canonical set of title kinds

**Problem (derived).** `KIND` in `imdb/parser/s3/utils.py:70` maps six dataset
`titleType` values (`tvEpisode`, `tvMiniSeries`, `tvSeries`, `tvShort`,
`tvSpecial`, `videoGame`). `transf_kind` passes anything else through, so
`tvMovie`, `video` and `tvPilot` are stored and exposed in their raw dataset
spelling. The rest of the code expects the legacy public spellings:

- `scan_titles` (`imdb/parser/s3/utils.py:333`), the SQL `CASE` in
  `SQLiteAdapter.search_titles` (`imdb/parser/s3/adapters.py:329`) and its
  SQLAlchemy counterpart (`sqlalchemy_adapter.py:276`) rank `'tv movie'` at 5.
  A row stored as `tvMovie` gets 0, the same as an episode.
- `build_title` (`imdb/utils.py:558`) tests `'tv movie'` and `'video movie'`.
- `cinemagoer search movie X --kind "tv movie"` matches nothing, because
  `normalize_kind` in `imdb/cli.py:133` has no entry for it.

`tests/partial.db` only contains `movie` and `short` rows, so the suite cannot
see this. Confirm on a full database before starting:

```sql
SELECT titleType, COUNT(*) FROM title_basics GROUP BY 1;
```

**Plan.**

1. Extend `KIND` with `tvMovie → 'tv movie'`, `video → 'video movie'` and
   `tvPilot → 'tv pilot'`. The first two are the spellings `analyze_title` and
   `build_title` already use. `'tv pilot'` is new; it follows the existing
   pattern.
2. Apply the mapping when reading as well as when importing: call it from
   `IMDbS3AccessSystem._normalize_title_data`, so databases imported before
   the change expose the canonical kind without a reimport. The search path
   already sends both spellings to SQL (`_search_movie`,
   `imdb/parser/s3/__init__.py:443`); keep that.
3. Make the ranking tables accept both spellings: one shared
   `KIND_SCORES` constant in `imdb/parser/s3/utils.py`, used by `scan_titles`
   and by both adapters to build their `CASE` expression, with raw aliases
   generated from `KIND`.
4. Replace `cli.normalize_kind`'s private alias table with the shared helper.

**Tests.** Unit tests for the mapping and for `scan_titles` ordering with
`tvMovie` input (`tests/test_search_ranking.py`); an adapter-parity test in
`tests/test_s3_optional_sqlalchemy.py` using a temporary database built from
small TSV inputs, rather than new rows in `tests/partial.db`.

**Compatibility.** Callers comparing `movie['kind'] == 'tvMovie'` break. Note
it in `CHANGELOG.txt`.

### 2.2 Issue #576: stop decorating TV series titles

**Request.** Drop the historical `"The Series Title" (1999)` quoting and show
the kind as a column in `cinemagoer-cli` output.

**Current behaviour (observed).** `build_title` (`imdb/utils.py:472`) produces:

| kind | output for title `X`, year 1999 |
| --- | --- |
| `tv series` | `"X" (1999)` |
| `tv mini series` | `"X" (1999) (mini)` |
| `tv movie` | `X (1999) (TV)` |
| `video movie` | `X (1999) (V)` |
| `video game` | `X (1999) (VG)` |
| episode `Ep` (2001) of series `X` | `"X" Ep (2001)` |

`build_title` feeds `long imdb title`, `long imdb canonical title`,
`Movie.__repr__`, `Movie.summary()` and therefore every CLI line. The CLI
listing (`list_results`, `imdb/cli.py:324`) has no kind column and
`Movie.summary()` prints no kind.

**Decisions to take before coding.** These change public strings, so they are
the maintainer's call. Recommendations are given.

1. *Scope of the change.* Recommended: change `build_title` itself, so the
   library, `repr` and CLI agree. Changing only the CLI would leave
   `long imdb title` quoted and the issue half done.
2. *Kind suffixes `(TV)`, `(V)`, `(mini)`, `(VG)`.* They are the same family
   of decoration. Recommended: drop them from the default output too, since
   `kind` is available as a key and, after this issue, as a column. Today only
   `(mini)` and `(VG)` can appear with dataset data (see 2.1), so the visible
   change is small.
3. *Episode titles.* Without quotes, `X Ep (2001)` is ambiguous.
   Recommended: `X: Ep (2001)`. Alternative: keep quotes for the series part
   of episode titles only; this is less consistent but keeps
   `analyze_title(build_title(x))` round-tripping.
4. *`ptdf=True`.* This flag is documented as the plain-text-data-file format,
   which is quoted by definition. Recommended: leave it unchanged.
5. *Parsing.* `analyze_title` must keep accepting the quoted forms as input
   (`imdb/utils.py:420`), so existing callers and search strings such as
   `"The 4400" (2004)` still work. Only the output changes.

**Implementation.**

1. `imdb/utils.py`: in `build_title`, stop quoting series and, per decision 2,
   stop appending kind suffixes when `ptdf` is false. Apply decision 3 in the
   episode branch. Keep the `appendKind` parameter accepted for signature
   compatibility.
2. `imdb/Movie.py`: add a `Kind:` line to `summary()` after the title.
3. `imdb/cli.py`: add a `kind` column to `list_results` for movie searches,
   sized like the existing columns, with `-` for a missing kind.
4. Docs: `docs/usage/series.rst` (reprs at lines showing `_"The 4400"
   (2004)_`, and the "Titles" section describing the display format),
   `docs/usage/cli.rst` (sample output), `CHANGELOG.txt`.

**Tests.** `build_title` cases for each kind and for episodes, both `ptdf`
values; `analyze_title` still parses quoted input; `tests/test_cli.py` listing
header and row with the kind column; `tests/test_xml.py` still round-trips.

**Risk.** Downstream code that parses `long imdb title` to detect series.
Mitigation: changelog entry stating that `kind` is the supported signal.

### 2.3 Issue #574: `--json` output for the CLI

**Request.** A JSON output format for `cinemagoer-cli`.

**Current behaviour (observed).** Output is text only: a fixed-width table for
searches, `summary()` plus two `IMDb ...` lines for `get` and `--first`.
The containers have `asXML()` but no plain-data serializer.

**Design.**

1. *Serializer in the library, not in the CLI.* Add a public helper in
   `imdb/helpers.py` (next to the XML helpers), for example
   `toDict(obj, depth=1)`, returning JSON-safe data. This is useful to library
   users independently of the CLI and keeps `imdb/cli.py` to formatting.
   - Top-level `Movie`: its data keys unchanged (public keys keep their
     spaces, e.g. `"original title"`), plus `movieID`, `imdbID` (`tt…`) and
     `long imdb title`.
   - Nested `Person` in a movie: `personID`, `imdbID`, `name`, and when
     present `currentRole`, `notes`, `billingPos`. Nested `Movie` in a person
     (`known for`): `movieID`, `imdbID`, `title`, `year`, `kind`.
   - Nesting stops at `depth`. This matters: a movie's people carry
     `known for` movies, which would otherwise recurse.
   - `episodes` serializes as `{season: {episode: compact movie}}` with string
     keys, since JSON object keys cannot be integers.
2. *CLI flag.* Add `--json` to `search` and `get`, as the issue asks. A
   `--format` option is only worth it if a second machine format is planned.
3. *Shapes.*
   - `search`: `{"type": "movie", "query": "...", "results": [...]}`. An
     object rather than a bare array leaves room for fields such as applied
     filters without breaking consumers. Each result carries the fields the
     table shows (`imdbID`, `title`, `year`, `kind`, `rating`, `votes`) plus
     the other search-result keys.
   - `get` and `search --first`: one object for the item, including `url`.
4. *Errors and exit status.* Unchanged: messages go to standard error, exit
   statuses stay as documented in `docs/usage/cli.rst`. A search with no
   results still exits 1; with `--json` it also prints an empty `results`
   list so a consumer can parse standard output unconditionally.
5. *Encoding.* `json.dumps(..., ensure_ascii=False, indent=2)`; no key
   sorting, so field order follows the serializer.

**Tests.** `tests/test_helpers.py` for the serializer (depth limit, IDs,
roles, `json.dumps` succeeds on a fully updated movie). `tests/test_cli.py`:
`search --json`, `search --first --json`, `get --json`, the no-result case,
and that `--json` output parses and matches the text listing's IDs and order.

**Docs.** `docs/usage/cli.rst` (new section with a sample document and a `jq`
example), `docs/usage/helpers.rst`, `CHANGELOG.txt`.

### 2.4 Issue #573: remaining search requests

Commit `39ae3fb` added the filters and sort options. The issue is still open
with two follow-ups from the reporter, and the original complaint is only
addressed by opt-in flags.

**a. Search-type presets (requested in the comments).** Add `tvshow` and
`short` as search types that imply a kind set.

- The reporter assumed the plain `movie` search already restricts kinds. It
  does not (observed): `_search_movie` adds no kind condition unless
  `title_types` is passed, so `search movie` returns every kind, with episodes
  penalised in ranking. Presets are therefore additive and `movie` should stay
  unrestricted for compatibility.
- Implementation in `imdb/cli.py`: replace `_ITEM_TYPE_ALIASES` with a table
  mapping each accepted word to `(item type, kinds or None)`:
  `movie`/`title` → no restriction; `tvshow`/`series` → `tv series`,
  `tv mini series`; `short` → `short`, `tv short`; `person`/`name`. The parsed
  kinds are passed as `title_types` to `search_movie_advanced`, the path
  `--kind` already uses.
- With an explicit `--kind`: narrow the preset to the intersection and report
  an argument error if it is empty.
- `get` accepts the same words as plain aliases of `movie`, for symmetry with
  #575.
- Depends on 2.1, otherwise `tvshow` and future presets such as TV movies
  match the wrong spellings.

**b. Popularity in default ranking (the original report).** The example was
`"the uprising"` listing three titles with about 100 votes before the 2026
title with 13,000. `scan_titles` orders by similarity, then kind, then
"has a year"; votes are not used, and ratings are attached only after the
result list is cut to `results` (`imdb/parser/s3/__init__.py:487-514`).

- Change: fetch ratings for the ranked candidates before truncation and add
  votes as the next sort key after kind. Equal-similarity titles then order by
  popularity with no flags. Cost: one batched `get_ratings` call over at most
  the candidate pool (1,000 by default) instead of over `results` rows.
- This reorders results for every caller of `search_movie`. Add regression
  tests in `tests/test_search_ranking.py`, and keep exact-title/year, AKA and
  result-limit behaviour, as `CLAUDE.md` requires.

**c. Filters applied after the result limit (documented limitation).**
`--genre`, rating, vote and runtime filters and `--sort` run in the CLI on the
`-n` rows already returned (`filter_results`, `imdb/cli.py:166`);
`docs/usage/cli.rst` tells users to raise `-n`. Only year and kind are pushed
into SQL.

- Move these filters into `search_movie_advanced` and both adapters'
  `search_titles`: rating and votes through a join on `title_ratings`, runtime
  on `title_basics.runtimeMinutes` (indexed), genre as a match on the
  comma-separated `genres` column, re-checked in Python to avoid substring
  false positives.
- Implement `sort`/`sort_dir`, which `_search_movie_advanced` currently
  rejects with an error, so the library gets what the CLI has.
- The CLI then calls the API and drops its own filtering code.
- Measure with `tools/benchmark_search.py` before and after: the joins run
  inside one soundex group, but the plan should be checked on a full snapshot.

Close #573 after (a); (b) and (c) can be tracked as separate issues.

## 3. Sequencing

The flow below shows the dependency order between the work items in section 2;
each node is one reviewable change with its own tests and changelog entry.

```mermaid
flowchart TD
    A["2.1 canonical kinds"] --> B["#576 undecorated titles, kind column"]
    A --> C["#573a tvshow / short presets"]
    B --> D["#574 JSON output"]
    C --> D
    A --> E["#573b votes in ranking"]
    E --> F["#573c filters and sort in SQL"]
```

#574 comes after #576 so the JSON `long imdb title` and `kind` fields are
defined once. 2.1, #576 and #573a are small; #574 is medium; #573c is the
largest because it touches both adapters.

Checks for each step, from `CLAUDE.md`: `uv run pytest`,
`uv run ruff check --preview imdb tests`, and
`uv run sphinx-build -b html docs docs/_build` when docs or docstrings change.
For 2.1 and #573c also run `tests/test_s3_optional_sqlalchemy.py` and, because
adapter SQL changes, exercise one real non-SQLite dialect.

## 4. Other improvements

Ordered by value within each group. None of these is requested by an open
issue.

### 4.1 Data exposed by the backend

**Person filmography (high value).** `get_person_main`
(`imdb/parser/s3/__init__.py:397`) reads only `name_basics`, so a person has
`known for` (at most a few titles) and nothing else. `get_person_infoset()`
still lists `filmography`, and `docs/usage/data-interface.rst` says
filmographies are "not present in the downloadable datasets". That is only
partly true: `title_principals` links `nconst` to `tconst` with a `category`,
and `title_principals.nconst` is already indexed, so a filmography of
principal credits can be built without a schema change. `Person.summary()`
already prints `director` and `actor`/`actress` lists when present.

- Implement `get_person_filmography` as a real infoset: one query on
  `title_principals` by `nconst`, one batched `get_titles`, grouped by
  category into the legacy keys (`actor`, `actress`, `director`, `writer`,
  …), ordered by year descending.
- State the limit in the docs: principal credits only, not full credits.
- Keep it out of `main`; prolific people have thousands of rows.

**N+1 queries in `get_movie_main` (medium).** Each principal triggers one
`get_row` on `name_basics`, and each of that person's `known for` titles
triggers one `get_row` on `title_basics`
(`_base_person_info`, `imdb/parser/s3/__init__.py:190`). A title with ten
principals costs roughly 50 single-row queries; on the native adapter each
opens a new connection (`_fetchall`, `adapters.py:118`). Collect the IDs
first and use batched lookups (`get_titles` exists; add `get_people`). Derived
from the code; measure on a full database to size the gain.

**Missing people render as empty names (low).** Against `tests/partial.db`,
`cinemagoer get movie tt0000009` prints `Director: .` and
`Cast:  (Miss Geraldine Holbrook), …` (observed). The fixture has no
`name_basics` row for any principal, but the same happens for any dangling
`nconst`. Skip people without a name in `Movie.summary()`, or print the `nm`
ID.

### 4.2 Search quality

**Non-Latin and accented titles (unverified impact).** `soundex`
(`imdb/parser/s3/utils.py:177`) strips leading characters outside `a-z` and
codes only ASCII consonants. A title with no ASCII letters has no soundex and
is found only by exact match, capped at 100 rows; accented letters are treated
as vowels. Options, in increasing cost: Unicode-fold (NFKD, drop combining
marks) before computing soundex, which needs a reimport because `t_soundex` is
stored; or an optional SQLite FTS5 index built at import and used when
present. FTS5 depends on how the interpreter's SQLite was compiled, so it can
only be an optional path. Quantify first: count rows with
`t_soundex IS NULL` in `title_basics` and `title_akas` on a full snapshot.

**Unordered fuzzy candidate pool (unverified impact).** In `_bounded_rows`
(`adapters.py:226`) the non-exact candidates are fetched with `LIMIT` and no
`ORDER BY`. For a soundex group larger than the pool, which rows get scored is
decided by storage order, not relevance or popularity.
`docs/devel/search-performance.rst` documents the truncation but not this
consequence. Ordering the pool by votes needs a join or a denormalised vote
count on `title_basics`; evaluate with `tools/benchmark_search.py` together
with 2.4 b.

**Person search has no disambiguation (medium).** The CLI person listing shows
only the name. `name_basics` has birth year, death year and primary
profession; show them as columns and add `--born`, `--profession` filters.
Rank ties by number of principal credits or by known-for votes instead of
`nconst DESC` (`adapters.py:426`).

**Episode search in the CLI (low).** `search_episode` exists in the API; the
CLI cannot reach it. Add it as a search type together with 2.4 a.

### 4.3 CLI

- `get movie --info episodes` (or `--episodes`) to print a series' episode
  list; the infoset is implemented and tested but unreachable from the CLI.
  With #574 this gives scripted access to episode ratings, the subject of the
  closed issue #553.
- `cinemagoer db info`: print dataset date, row counts, and the Cinemagoer
  version that imported the database. This needs the metadata table in 4.4.
- `cinemagoer db download` and `cinemagoer db import` as subcommands wrapping
  the existing logic. `bin/download-from-s3` is a POSIX shell script that
  requires `wget` (observed), while the README lists "platform-independent" as
  a feature. A standard-library `urllib` downloader with conditional requests
  removes that gap. Keep the current scripts as thin wrappers, as was done for
  `bin/cinemagoer-cli`. Tests must use local fixtures, not the network.

### 4.4 Import

**Build into a new file, then swap (high value, SQLite).** `SQLiteImporter`
drops and recreates tables inside the destination database
(`importer.py:368`). The transaction protects against a failed import, but the
database is locked for the whole run, which the docs put at about an hour, and
`CLAUDE.md` has to warn against running the importer on an existing database.
Importing into `<name>.db.tmp` and finishing with `os.replace` gives an atomic
switch and keeps the old database readable during the import. Query adapters
open file databases read-only with short-lived connections (observed), so
readers pick up the new file on the next query. It also allows bulk-load
`PRAGMA` settings on the temporary file, which are unsafe on a live database.
Non-SQLite dialects keep the staging-database procedure already documented in
`docs/usage/s3.rst`.

**Metadata table (medium).** Import facts are written only to
`cinemagoer-import-manifest.json` in the dataset directory. The database
itself does not record its schema version, source dates or the importing
version, so the library cannot detect an old-format database (the cast
character fix in the changelog needed a manual reimport notice) or a stale
one. Add a small `cinemagoer_meta` key/value table written at the end of the
import and read lazily; treat its absence as "unknown" so existing databases
keep working.

**Import time (unverified).** Preflight decompresses and validates every
archive completely before the import reads them again (`preflight_directory`,
`importer.py:194`). That is deliberate for safety. With the swap above, the
destination is disposable until the final rename, so a single pass becomes
safe for SQLite. Profile before changing; the Python-level row transforms may
dominate.

### 4.5 Tests and fixture

- `tests/partial.db` has 99 rows per table cut from the head of each file
  (`bin/s3-reduce`). Observed: 0 of its 99 `title_principals` rows resolve to
  a `name_basics` row, and `title_basics` has only `movie` and `short` kinds.
  Cast names, kind handling, presets and series titles are therefore not
  covered end to end.
- For the work in section 2, prefer small databases built in `tmp_path` from
  inline TSV rows through `SQLiteImporter`; this follows the repository rule
  about not growing the fixture, and exercises the importer too.
- Longer term, generate the fixture from an explicit list of title IDs with a
  checked-in script that follows references (principals → names, episodes →
  parents, ratings, AKAs), so it stays small, deterministic and consistent.
- Coverage gate is `fail_under = 60`. Raise it as the new tests land.

### 4.6 Documentation

Observed defects, cheap to fix:

- `README.rst`: the Python example mixes three- and four-space indentation
  inside one `code-block`, so the copied code has stray leading spaces and
  fails with an `IndentationError`. The "Revamp notice" body has the same
  mixed indentation.
- `README.rst`: the `CONTRIBUTOR_GUIDE.rst` link targets a personal fork
  branch (`ethorne2/cinemagoer/blob/documentation-add-contributor-guide/`);
  point it at the file in this repository. The `please help with it!` target
  is unused.
- `README.rst` "Main features" is generic. Replace with what the package now
  does: local database, SQLite with no dependencies, CLI, search filters.
- `docs/usage/index.rst` still warns that "the code is the final
  documentation".
- `docs/devel/index.rst` describes a `venv` + `pip install -e .` setup, while
  the project is managed with `uv`; `docs/devel/test.rst` describes older
  Makefile/tox setups (already noted in `CLAUDE.md`).
- `docs/usage/data-interface.rst`: correct the filmography statement when
  4.1 lands.
- `docs/usage/s3.rst` links the datasets description to
  `https://www.imdb.com/interfaces/`. Unverified: check whether IMDb still
  serves that page or has moved it.
- `CLAUDE.md` says the tox list covers Python 3.10–3.13; `pyproject.toml` has
  `py3{10,11,12,13,14}`.
- `pyproject.toml`: `description = "Retrieve data from IMDb."` predates the
  dataset-only scope.

Missing pages worth adding: a keys reference generated from `DB_TRANSFORM`
(which keys exist per infoset, their types, e.g. `birth date` is an integer
year), and a migration note for users coming from the web-parser releases
listing what is no longer available (plots, full credits, companies,
keywords, images).

### 4.7 Housekeeping

- Close #557: its last comment states it is resolved.
- Close #573 once 2.4 a is merged, and open separate issues for 2.4 b, 2.4 c
  and the items in section 4 that are accepted, so each has its own
  discussion.
- No `py.typed` marker or annotations exist (observed). Typing the access
  system methods and the helper functions would help users; the dictionary-like
  containers limit what can be expressed, so treat this as low priority.

## 5. Open decisions

1. #576: change `build_title` globally or only the CLI; drop kind suffixes;
   episode title format (2.2, decisions 1–3).
2. 2.1: public spellings for `video` (`'video movie'` recommended) and
   `tvPilot`.
3. #574: `--json` flag only, or a `--format` option; envelope object versus
   bare array for search results.
4. 2.4 b: accept a default-ranking change for all `search_movie` callers.
5. 4.4: adopt build-then-swap for SQLite imports, which changes the importer's
   contract from "rebuild in place" to "replace the file".
