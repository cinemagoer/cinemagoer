# Copyright 2018 Davide Alberani <da@mimante.net>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA

"""
This package provides utilities for the s3 dataset.
"""

import json
import re
from difflib import SequenceMatcher

from imdb._exceptions import IMDbError
from imdb.utils import _unicodeArticles, canonicalName, canonicalTitle

SOUNDEX_LENGTH = 5
RO_THRESHOLD = 0.6
STRING_MAXLENDIFFER = 0.7
re_imdbids = re.compile(r'(nm|tt)')


def transf_imdbid(x):
    return int(x[2:])


def transf_multi_imdbid(x):
    if not x:
        return x
    return re_imdbids.sub('', x)


def transf_multi_character(x):
    if not x:
        return x
    return ' / '.join(json.loads(x))


def transf_int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def transf_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def transf_bool(x):
    try:
        return x == '1'
    except (TypeError, ValueError):
        return None


KIND = {
    'tvEpisode': 'episode',
    'tvMiniSeries': 'tv mini series',
    'tvMovie': 'tv movie',
    'tvPilot': 'tv pilot',
    'tvSeries': 'tv series',
    'tvShort': 'tv short',
    'tvSpecial': 'tv special',
    'video': 'video movie',
    'videoGame': 'video game'
}
_KIND_LOWER = {raw.lower(): public for raw, public in KIND.items()}

# Relevance weight of each public title kind; unlisted kinds weigh 0.
KIND_SCORES = {
    'movie': 6,
    'tv movie': 5,
    'tv series': 4,
    'tv mini series': 4,
    'tv special': 3,
    'tv short': 2,
    'short': 1,
    'video movie': 1,
}


def normalize_kind(value):
    """Return the public kind for a raw or public title kind.

    Databases imported by older releases store some kinds with the raw
    dataset spelling (``tvMovie``, ``video``), so the mapping is applied to
    stored values as well as to user input.  Matching is case-insensitive.
    """
    if not isinstance(value, str):
        return value
    value = value.strip()
    return KIND.get(value) or _KIND_LOWER.get(value.lower(), value.lower())


def kind_spellings(kind):
    """Return every spelling a database may store for a title kind."""
    public = normalize_kind(kind)
    spellings = [public]
    spellings.extend(
        raw for raw, mapped in KIND.items() if mapped == public
    )
    if kind not in spellings:
        spellings.append(kind)
    return spellings


def kind_score_spellings():
    """Return :data:`KIND_SCORES` keyed by every stored spelling."""
    scores = {}
    for kind, score in KIND_SCORES.items():
        for spelling in kind_spellings(kind):
            scores[spelling] = score
    return scores


def transf_kind(x):
    return KIND.get(x, x)


# Database mapping.
# 'type' forces conversion to a neutral database type descriptor.  Adapters
# map these values to their own concrete types.
# 'transform' applies a conversion to the content (changes the data in the database)
# 'rename' is applied when reading the column names (the columns names are unchanged, in the database)
# 'index' mark the columns that need to be indexed
# 'length' is applied to VARCHAR fields
DB_TRANSFORM = {
    'title_basics': {
        'tconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'movieID', 'index': True},
        'titleType': {'type': 'string', 'transform': transf_kind,
                      'rename': 'kind', 'length': 16, 'index': True},
        'primaryTitle': {'rename': 'title', 'index': True},
        'originalTitle': {'rename': 'original title'},
        'isAdult': {'type': 'boolean', 'transform': transf_bool, 'rename': 'adult', 'index': True},
        'startYear': {'type': 'integer', 'transform': transf_int, 'index': True},
        'endYear': {'type': 'integer', 'transform': transf_int},
        'runtimeMinutes': {'type': 'integer', 'transform': transf_int,
                           'rename': 'runtimes', 'index': True},
        't_soundex': {'type': 'string', 'length': 5, 'index': True}
    },
    'name_basics': {
        'nconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'personID', 'index': True},
        'primaryName': {'rename': 'name'},
        'birthYear': {'type': 'integer', 'transform': transf_int,
                      'rename': 'birth date', 'index': True},
        'deathYear': {'type': 'integer', 'transform': transf_int,
                      'rename': 'death date', 'index': True},
        'primaryProfession': {'rename': 'primary profession'},
        'knownForTitles': {'transform': transf_multi_imdbid, 'rename': 'known for'},
        'ns_soundex': {'type': 'string', 'length': 5, 'index': True},
        'sn_soundex': {'type': 'string', 'length': 5, 'index': True},
        's_soundex': {'type': 'string', 'length': 5, 'index': True},
    },
    'title_akas': {
        'titleId': {'type': 'integer', 'transform': transf_imdbid,
                    'rename': 'movieID', 'index': True},
        'ordering': {'type': 'integer', 'transform': transf_int},
        'title': {'index': True},
        'region': {'type': 'string', 'length': 5, 'index': True},
        'language': {'type': 'string', 'length': 5, 'index': True},
        'types': {'type': 'string', 'length': 31, 'index': True},
        'attributes': {'type': 'string', 'length': 127},
        'isOriginalTitle': {'type': 'boolean', 'transform': transf_bool,
                            'rename': 'original', 'index': True},
        't_soundex': {'type': 'string', 'length': 5, 'index': True}
    },
    'title_crew': {
        'tconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'movieID', 'index': True},
        'directors': {'transform': transf_multi_imdbid, 'rename': 'director'},
        'writers': {'transform': transf_multi_imdbid, 'rename': 'writer'}
    },
    'title_episode': {
        'tconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'movieID', 'index': True},
        'parentTconst': {'type': 'integer', 'transform': transf_imdbid, 'index': True},
        'seasonNumber': {'type': 'integer', 'transform': transf_int,
                         'rename': 'seasonNr'},
        'episodeNumber': {'type': 'integer', 'transform': transf_int,
                          'rename': 'episodeNr'}
    },
    'title_principals': {
        'tconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'movieID', 'index': True},
        'ordering': {'type': 'integer', 'transform': transf_int},
        'nconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'personID', 'index': True},
        'category': {'type': 'string', 'length': 64},
        'job': {'type': 'string', 'length': 1024},
        'characters': {'type': 'string', 'length': 1024,
                       'transform': transf_multi_character}
    },
    'title_ratings': {
        'tconst': {'type': 'integer', 'transform': transf_imdbid,
                   'rename': 'movieID', 'index': True},
        'averageRating': {'type': 'float', 'transform': transf_float,
                          'rename': 'rating', 'index': True},
        'numVotes': {'type': 'integer', 'transform': transf_int,
                     'rename': 'votes', 'index': True}
    }
}


_translate = dict(B='1', C='2', D='3', F='1', G='2', J='2', K='2', L='4',
                    M='5', N='5', P='1', Q='2', R='6', S='2', T='3', V='1',
                    X='2', Z='2')
_translateget = _translate.get
_re_non_ascii = re.compile(r'^[^a-z]*', re.I)


def soundex(s, length=SOUNDEX_LENGTH):
    """Return the soundex code for the given string.

    :param s: the string to convert to soundex
    :type s: str
    :param length: length of the soundex code to generate
    :type length: int
    :returns: the soundex code
    :rtype: str"""
    s = _re_non_ascii.sub('', s)
    if not s:
        return None
    s = s.upper()
    soundCode = s[0]
    count = 1
    for c in s[1:]:
        if count >= length:
            break
        cw = _translateget(c, '0')
        if cw != '0' and soundCode[-1] != cw:
            soundCode += cw
            count += 1
    return soundCode or None


def title_soundex(title):
    """Return the soundex code for the given title; the (optional) starting article is pruned.

    :param title: movie title
    :type title: str
    :returns: soundex of the title (without the article, if any)
    :rtype: str
    """
    if not title:
        return None
    title = canonicalTitle(title)
    ts = title.split(', ')
    if ts[-1].lower() in _unicodeArticles:
        title = ', '.join(ts[:-1])
    return soundex(title)


def title_spellings(titles):
    """Return common capitalizations of the given titles, without duplicates.

    Titles that have no soundex ("The 4400", "$") can only be looked up
    through the title index, which is case-sensitive; trying the usual
    capitalizations finds them however the query was typed.
    """
    spellings = []
    for title in titles:
        if not title:
            continue
        for spelling in (
                title, title.title(), title[:1].upper() + title[1:],
                title.lower(), title.upper()):
            if spelling not in spellings:
                spellings.append(spelling)
    return spellings


def name_soundexes(name):
    """Return three soundex codes for the given name.
    :param name: person name
    :type name: str
    :returns: tuple of soundex codes: (S(Name Surname), S(Surname Name), S(Surname))
    :rtype: tuple
    """
    if not name:
        return None, None, None
    s1 = soundex(name)
    canonical_name = canonicalName(name)
    s2 = soundex(canonical_name)
    if s1 == s2:
        s2 = None
    s3 = soundex(canonical_name.split(', ')[0])
    if s3 and s3 in (s1, s2):
        s3 = None
    return s1, s2, s3


def ratcliff(s1, s2, sm):
    """Ratcliff-Obershelp similarity.

    :param s1: first string to compare
    :type s1: str
    :param s2: second string to compare
    :type s2: str
    :param sm: sequence matcher to use for the comparison
    :type sm: :class:`difflib.SequenceMatcher`
    :returns: 0.0-1.0 similarity
    :rtype: float"""
    s1len = len(s1)
    s2len = len(s2)
    if not s1len or not s2len:
        return 0.0
    if s1len < s2len:
        threshold = float(s1len) / s2len
    else:
        threshold = float(s2len) / s1len
    if threshold < STRING_MAXLENDIFFER:
        return 0.0
    sm.set_seq2(s2.lower())
    return sm.ratio()


def scan_names(name_list, name, results=0, ro_threshold=RO_THRESHOLD):
    """Scan a list of names, searching for best matches against some variations.

    :param name_list: list of (personID, {person_data}) tuples
    :type name_list: list
    :param name: searched name
    :type name: str
    :results: returns at most as much results (all, if 0)
    :type results: int
    :param ro_threshold: ignore results with a score lower than this value
    :type ro_threshold: float
    :returns: list of results sorted by similarity
    :rtype: list"""
    canonical_name = canonicalName(name).replace(',', '')
    sm1 = SequenceMatcher()
    sm2 = SequenceMatcher()
    sm1.set_seq1(name.lower())
    sm2.set_seq1(canonical_name.lower())
    exact_name = name.strip().lower()
    exact_canonical_name = canonical_name.strip().lower()
    resd = {}
    for i, n_data in name_list:
        nil = n_data['name']
        # Distance with the canonical name.
        ratios = [ratcliff(name, nil, sm1) + 0.1,
                  ratcliff(name, canonicalName(nil).replace(',', ''), sm2)]
        ratio = max(ratios)
        if exact_name == nil.lower() or exact_canonical_name == nil.lower():
            ratio = max(ratio, 2.0)
        if ratio >= ro_threshold:
            if i in resd:
                if ratio > resd[i][0]:
                    resd[i] = (ratio, (i, n_data))
            else:
                resd[i] = (ratio, (i, n_data))
    res = list(resd.values())
    res.sort()
    res.reverse()
    if results > 0:
        res[:] = res[:results]
    return res


def strip_article(title):
    no_article_title = canonicalTitle(title)
    t2s = no_article_title.split(', ')
    # A title that is nothing but an article ("El", "Les") keeps it.
    if len(t2s) > 1 and t2s[-1].lower() in _unicodeArticles:
        no_article_title = ', '.join(t2s[:-1])
    return no_article_title


def scan_titles(titles_list, title, results=0, ro_threshold=RO_THRESHOLD):
    """Scan a list of titles, searching for best matches amongst some variations.

    :param titles_list: list of (movieID, {movie_data}) tuples
    :type titles_list: list
    :param title: searched title
    :type title: str
    :results: returns at most as much results (all, if 0)
    :type results: int
    :param ro_threshold: ignore results with a score lower than this value
    :type ro_threshold: float
    :returns: list of results sorted by similarity
    :rtype: list"""
    no_article_title = strip_article(title)
    sm1 = SequenceMatcher()
    sm1.set_seq1(title.lower())
    sm2 = SequenceMatcher()
    sm2.set_seq1(no_article_title.lower())
    resd = {}

    def _sort_score(t_data):
        kind = normalize_kind(t_data.get('kind'))
        year = t_data.get('year')
        try:
            votes = int(t_data.get('votes') or 0)
        except (TypeError, ValueError):
            votes = 0
        # Among equally similar titles popularity is the strongest signal;
        # kind and a known year only order titles with the same votes.
        return (
            votes,
            KIND_SCORES.get(kind, 0),
            1 if year not in (None, '', 'None') else 0,
        )

    for i, t_data in titles_list:
        til = t_data['title']
        ratios = [ratcliff(title, til, sm1) + 0.1,
                  ratcliff(no_article_title, strip_article(til), sm2)]
        ratio = max(ratios)
        if normalize_kind(t_data.get('kind')) == 'episode':
            ratio -= .2
        if ratio >= ro_threshold:
            if i in resd:
                if ratio > resd[i][0]:
                    resd[i] = (ratio, (i, t_data))
            else:
                resd[i] = (ratio, (i, t_data))
    res = list(resd.values())
    res.sort(key=lambda item: (item[0],) + _sort_score(item[1][1]), reverse=True)
    if results > 0:
        res[:] = res[:results]
    return res


SORT_FIELDS = ('relevance', 'year', 'title', 'rating', 'votes')
SORT_DEFAULT_DIRECTION = {
    'relevance': 'desc',
    'year': 'asc',
    'title': 'asc',
    'rating': 'desc',
    'votes': 'desc',
}
TITLE_FILTERS = (
    'genres', 'min_rating', 'max_rating', 'min_votes', 'max_votes',
    'min_runtime', 'max_runtime',
)


def normalize_title_filters(filters):
    """Validate title search filters and return only those that are set.

    ``genres`` becomes a set of case-folded names; the bounds become
    numbers.  Unknown names and inverted ranges raise :class:`IMDbError`.
    """
    normalized = {}
    for name, value in (filters or {}).items():
        if name not in TITLE_FILTERS:
            raise IMDbError('unknown title search filter %r' % name)
        if value is None:
            continue
        if name == 'genres':
            if isinstance(value, str):
                value = [value]
            value = {
                str(genre).strip().casefold() for genre in value
                if str(genre).strip()
            }
            if value:
                normalized[name] = value
            continue
        try:
            normalized[name] = float(value) if name.endswith('rating') \
                else int(value)
        except (TypeError, ValueError) as exc:
            raise IMDbError(
                'invalid value %r for title search filter %s' % (value, name)
            ) from exc
    for field in ('rating', 'votes', 'runtime'):
        minimum = normalized.get('min_' + field)
        maximum = normalized.get('max_' + field)
        if minimum is not None and maximum is not None and minimum > maximum:
            raise IMDbError(
                'min_%s must not be greater than max_%s' % (field, field)
            )
    return normalized


def _number(value, convert):
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    try:
        return convert(value)
    except (TypeError, ValueError):
        return None


def title_matches(data, filters):
    """Return whether public title *data* satisfies normalized *filters*.

    A title without the value a filter tests (no rating, no runtime, no
    genres) does not match that filter.
    """
    genres = filters.get('genres')
    if genres:
        title_genres = data.get('genres') or []
        if isinstance(title_genres, str):
            title_genres = [title_genres]
        if not genres.intersection(
                str(genre).casefold() for genre in title_genres):
            return False
    for field, key, convert in (
            ('rating', 'rating', float),
            ('votes', 'votes', int),
            ('runtime', 'runtimes', int)):
        minimum = filters.get('min_' + field)
        maximum = filters.get('max_' + field)
        if minimum is None and maximum is None:
            continue
        value = _number(data.get(key), convert)
        if value is None:
            return False
        if minimum is not None and value < minimum:
            return False
        if maximum is not None and value > maximum:
            return False
    return True


def _year_range(value):
    years = [int(year) for year in re.findall(r'\d{4}', str(value or ''))]
    return (min(years), max(years)) if years else None


def _title_sort_key(data, field):
    if field == 'year':
        return _year_range(data.get('year'))
    if field == 'title':
        title = data.get('title')
        return str(title).casefold() if title else None
    # Rating and votes use each other as a tie-breaker.
    rating = _number(data.get('rating'), float)
    votes = _number(data.get('votes'), int)
    if field == 'rating':
        return None if rating is None else (rating, votes or 0)
    return None if votes is None else (votes, rating or 0)


def normalize_title_sort(sort=None, sort_dir=None):
    """Validate a sort request and return its (field, direction)."""
    field = sort or 'relevance'
    if field not in SORT_FIELDS:
        raise IMDbError(
            'unknown sort field %r; choose from %s'
            % (field, ', '.join(SORT_FIELDS))
        )
    direction = sort_dir or SORT_DEFAULT_DIRECTION[field]
    if direction not in ('asc', 'desc'):
        raise IMDbError(
            "unknown sort direction %r; choose 'asc' or 'desc'" % direction
        )
    if field == 'relevance' and direction == 'asc':
        raise IMDbError('ascending order cannot be used with relevance sorting')
    return field, direction


def sort_titles(titles, sort=None, sort_dir=None):
    """Return relevance-ordered (movieID, data) tuples in the given order.

    Titles without the sort value keep their relative order at the end.
    """
    field, direction = normalize_title_sort(sort, sort_dir)
    if field == 'relevance':
        return list(titles)
    present = []
    missing = []
    for item in titles:
        key = _title_sort_key(item[1], field)
        if key is None:
            missing.append(item)
        else:
            present.append((key, item))
    present.sort(key=lambda entry: entry[0], reverse=direction == 'desc')
    return [item for _, item in present] + missing
