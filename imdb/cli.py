# Copyright 2017 H. Turgut Uyar <uyar@tekir.org>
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
This module provides the command line interface for Cinemagoer.
"""

import json
import os
import re
import sys
from argparse import (
    ArgumentParser,
    ArgumentTypeError,
    RawDescriptionHelpFormatter,
)

from imdb import VERSION, IMDb, IMDbError
from imdb.helpers import toDict
from imdb.parser.s3.utils import normalize_kind
from imdb.utils import analyze_title

DEFAULT_RESULT_SIZE = 20
OUTPUT_FORMATS = ('text', 'json')
EXIT_ERROR = 1
ID_PREFIX = {'movie': 'tt', 'person': 'nm'}
SORT_FIELDS = ('relevance', 'year', 'title', 'rating', 'votes')
DEFAULT_ORDER = {
    'relevance': 'desc',
    'year': 'asc',
    'title': 'asc',
    'rating': 'desc',
    'votes': 'desc',
}
# Accepted item type words: (canonical type, implied title kinds or None).
ITEM_TYPES = {
    'movie': ('movie', None),
    'title': ('movie', None),
    'tvshow': ('movie', ('tv series', 'tv mini series')),
    'series': ('movie', ('tv series', 'tv mini series')),
    'short': ('movie', ('short', 'tv short')),
    'episode': ('movie', ('episode',)),
    'person': ('person', None),
    'name': ('person', None),
}
_ITEM_TYPE_METAVAR = '{movie,tvshow,short,episode,person}'


class CLIError(Exception):
    """An expected command-line failure with a concise user-facing message."""


def positive_int(value):
    """Return a positive integer for argparse options."""
    try:
        value = int(value)
    except ValueError as exc:
        raise ArgumentTypeError('must be a positive integer') from exc
    if value < 1:
        raise ArgumentTypeError('must be a positive integer')
    return value


def item_type_word(value):
    """Validate an item type word for argparse, ignoring its case."""
    word = value.lower()
    if word not in ITEM_TYPES:
        raise ArgumentTypeError(
            'invalid choice: %r (choose from %s)'
            % (value, ', '.join(ITEM_TYPES))
        )
    return word


def search_kinds(type_word, kinds):
    """Return the title kinds to search for, or None for every kind.

    *type_word* may imply a set of kinds (``tvshow``, ``short``, ...); an
    explicit *kinds* list narrows that set and must overlap with it.
    """
    implied = ITEM_TYPES[type_word][1]
    kinds = list(dict.fromkeys(normalize_kind(kind) for kind in kinds or ()))
    if implied is None:
        return kinds or None
    if not kinds:
        return list(implied)
    narrowed = [kind for kind in kinds if kind in implied]
    if not narrowed:
        raise CLIError(
            '--kind %s does not match a %s search (%s)'
            % (', '.join(kinds), type_word, ', '.join(implied))
        )
    return narrowed


def normalize_imdb_id(type_, value):
    """Validate a movie or person IMDb ID and remove its optional prefix."""
    original_value = value
    prefix = ID_PREFIX[type_]
    if value.startswith(prefix):
        value = value[len(prefix):]
    if not value.isdigit():
        raise CLIError(
            'invalid %s IMDb id %r; expected digits or a %s-prefixed id'
            % (type_, original_value, prefix)
        )
    return value


def non_negative_int(value):
    """Return a non-negative integer for argparse options."""
    try:
        value = int(value)
    except ValueError as exc:
        raise ArgumentTypeError('must be a non-negative integer') from exc
    if value < 0:
        raise ArgumentTypeError('must be a non-negative integer')
    return value


def rating_value(value):
    """Return a rating between 0 and 10 for argparse options."""
    try:
        value = float(value)
    except ValueError as exc:
        raise ArgumentTypeError(
            'must be a rating between 0 and 10'
        ) from exc
    if not 0 <= value <= 10:
        raise ArgumentTypeError('must be a rating between 0 and 10')
    return value


def get_connection(args):
    uri = args.uri or os.getenv('CINEMAGOER_S3_URI')
    if uri:
        return IMDb('s3', uri=uri)
    return IMDb()


def _item_value(item, key):
    """Return a field from a result item without requiring it to be present."""
    getter = getattr(item, 'get', None)
    if getter is not None:
        return getter(key)
    try:
        return item[key]
    except (KeyError, TypeError):
        return None


def parse_year_range(value):
    """Return the first and last year from a movie result year value."""
    years = [int(year) for year in re.findall(r'\d{4}', str(value or ''))]
    if not years:
        return None
    return min(years), max(years)


def has_movie_filters(args):
    """Return whether any movie filter was requested."""
    return (
        getattr(args, 'year', None) is not None or
        bool(getattr(args, 'year_window', 0)) or
        bool(getattr(args, 'kind', None)) or
        bool(getattr(args, 'genre', None)) or
        getattr(args, 'min_rating', None) is not None or
        getattr(args, 'max_rating', None) is not None or
        getattr(args, 'min_votes', None) is not None or
        getattr(args, 'max_votes', None) is not None or
        getattr(args, 'min_runtime', None) is not None or
        getattr(args, 'max_runtime', None) is not None
    )


def has_movie_only_options(args):
    """Return whether movie-only filters or sorting options were requested."""
    return (
        has_movie_filters(args) or
        (getattr(args, 'sort', None) or 'relevance') != 'relevance' or
        getattr(args, 'order', None) is not None
    )


def filter_results(items, type_, args, kinds=None):
    """Return movie results that match the requested filters.

    *kinds* overrides the kinds named by ``args.kind``.
    """
    if type_ != 'movie':
        return list(items)
    year = getattr(args, 'year', None)
    year_window = getattr(args, 'year_window', 0) or 0
    min_rating = getattr(args, 'min_rating', None)
    max_rating = getattr(args, 'max_rating', None)
    min_votes = getattr(args, 'min_votes', None)
    max_votes = getattr(args, 'max_votes', None)
    min_runtime = getattr(args, 'min_runtime', None)
    max_runtime = getattr(args, 'max_runtime', None)
    if kinds is None:
        kinds = getattr(args, 'kind', None) or []
    kinds = {normalize_kind(kind) for kind in kinds}
    genres = {
        str(genre).strip().casefold()
        for genre in (getattr(args, 'genre', None) or [])
        if str(genre).strip()
    }
    if year is None and not kinds and not genres and \
            min_rating is None and max_rating is None and \
            min_votes is None and max_votes is None and \
            min_runtime is None and max_runtime is None:
        return list(items)

    matched = []
    for item in items:
        if year is not None:
            item_years = parse_year_range(_item_value(item, 'year'))
            if item_years is None:
                continue
            if item_years[0] < year - year_window or \
                    item_years[0] > year + year_window:
                continue
        if kinds:
            kind = normalize_kind(_item_value(item, 'kind'))
            if kind not in kinds:
                continue
        if genres and not genres.intersection(_item_genres(item)):
            continue
        if min_runtime is not None or max_runtime is not None:
            runtime = _item_runtime(item)
            if runtime is None:
                continue
            if min_runtime is not None and runtime < min_runtime:
                continue
            if max_runtime is not None and runtime > max_runtime:
                continue
        if min_rating is not None or max_rating is not None:
            rating = _item_value(item, 'rating')
            try:
                rating = float(rating)
            except (TypeError, ValueError):
                continue
            if min_rating is not None and rating < min_rating:
                continue
            if max_rating is not None and rating > max_rating:
                continue
        if min_votes is not None or max_votes is not None:
            votes = _item_value(item, 'votes')
            try:
                votes = int(votes)
            except (TypeError, ValueError):
                continue
            if min_votes is not None and votes < min_votes:
                continue
            if max_votes is not None and votes > max_votes:
                continue
        matched.append(item)
    return matched


def _sort_key(item, field):
    if field == 'year':
        return parse_year_range(_item_value(item, 'year'))
    if field == 'title':
        title = _item_value(item, 'title')
        return str(title).casefold() if title else None
    if field == 'rating':
        rating = _item_value(item, 'rating')
        if rating is None:
            return None
        try:
            rating = float(rating)
            votes = int(_item_value(item, 'votes') or 0)
        except (TypeError, ValueError):
            return None
        return (rating, votes)
    votes = _item_value(item, 'votes')
    if votes is None:
        return None
    try:
        votes = int(votes)
        rating = float(_item_value(item, 'rating') or 0)
    except (TypeError, ValueError):
        return None
    return (votes, rating)


def sort_results(items, type_, args):
    """Return movie results ordered by the requested sort field."""
    if type_ != 'movie':
        return list(items)
    field = getattr(args, 'sort', None) or 'relevance'
    order = getattr(args, 'order', None) or DEFAULT_ORDER[field]
    if field not in SORT_FIELDS:
        raise CLIError('unknown sort field %r' % field)
    if field == 'relevance':
        if order == 'asc':
            raise CLIError(
                '--order asc cannot be used with relevance sorting'
            )
        return list(items)

    present = []
    missing = []
    for item in items:
        key = _sort_key(item, field)
        if key is None:
            missing.append(item)
        else:
            present.append((key, item))
    present.sort(key=lambda entry: entry[0], reverse=order == 'desc')
    return [item for _, item in present] + missing


def _item_genres(item):
    genres = _item_value(item, 'genres') or []
    if isinstance(genres, str):
        genres = [genres]
    return {str(genre).casefold() for genre in genres}


def _item_runtime(item):
    runtimes = _item_value(item, 'runtimes')
    if isinstance(runtimes, (list, tuple)):
        runtimes = runtimes[0] if runtimes else None
    try:
        return int(runtimes)
    except (TypeError, ValueError):
        return None


def _format_rating(value):
    if value is None:
        return '-'
    try:
        return '%.1f' % float(value)
    except (TypeError, ValueError):
        return str(value)


def _format_votes(value):
    return '-' if value is None else str(value)


def list_results(items, type_, n=None):
    field = 'title' if type_ == 'movie' else 'name'
    items = items[:n]
    show_ratings = type_ == 'movie' and any(
        _item_value(item, 'rating') is not None or
        _item_value(item, 'votes') is not None
        for item in items
    )
    imdb_id_width = max(
        len('IMDb id'),
        *(len(str(getattr(item, type_ + 'ID'))) for item in items),
    ) if items else len('IMDb id')
    rating_width = max(
        [len('rating')] + [
            len(_format_rating(_item_value(item, 'rating')))
            for item in items
        ]
    ) if show_ratings else 0
    votes_width = max(
        [len('votes')] + [
            len(_format_votes(_item_value(item, 'votes')))
            for item in items
        ]
    ) if show_ratings else 0

    show_kind = type_ == 'movie'
    kinds = [
        str(_item_value(item, 'kind') or '-') for item in items
    ] if show_kind else []
    kind_width = max([len('kind')] + [len(kind) for kind in kinds])

    header = ['  #', 'IMDb id'.ljust(imdb_id_width)]
    rule = ['===', '=' * imdb_id_width]
    if show_ratings:
        header.extend(('rating'.rjust(rating_width),
                       'votes'.rjust(votes_width)))
        rule.extend(('=' * rating_width, '=' * votes_width))
    if show_kind:
        header.append('kind'.ljust(kind_width))
        rule.append('=' * kind_width)
    header.append(field)
    rule.append('=' * len(field))
    print(' '.join(header))
    print(' '.join(rule))

    for i, item in enumerate(items):
        imdb_id = str(getattr(item, type_ + 'ID'))
        row = ['%3d' % (i + 1), imdb_id.rjust(imdb_id_width)]
        if show_ratings:
            row.append(
                _format_rating(_item_value(item, 'rating'))
                .rjust(rating_width)
            )
            row.append(
                _format_votes(_item_value(item, 'votes'))
                .rjust(votes_width)
            )
        if show_kind:
            row.append(kinds[i].ljust(kind_width))
        row.append(item['long imdb ' + field])
        print(' '.join(row))


def print_item(item, type_, urls):
    """Print an item's summary followed by its IMDb id and web page."""
    imdb_id = getattr(item, type_ + 'ID')
    summary = item.summary()
    print(summary, end='' if summary.endswith('\n') else '\n')
    print('IMDb ID: %s%s' % (ID_PREFIX[type_], imdb_id))
    print('IMDb page: %s' % (urls[type_ + '_main'] % imdb_id))


def item_document(item, type_, urls):
    """Return an item as JSON-ready data, with its IMDb page URL."""
    document = toDict(item)
    document['url'] = urls[type_ + '_main'] % getattr(item, type_ + 'ID')
    return document


def print_json(document):
    print(json.dumps(document, ensure_ascii=False, indent=2))


def search_item(args):
    type_ = ITEM_TYPES[args.type][0]
    year = getattr(args, 'year', None)
    year_window = getattr(args, 'year_window', 0) or 0
    if type_ != 'movie' and has_movie_only_options(args):
        raise CLIError(
            'filters and sorting are only supported for movie searches'
        )
    kinds = search_kinds(args.type, getattr(args, 'kind', None)) \
        if type_ == 'movie' else None

    count = getattr(args, 'n', None) or DEFAULT_RESULT_SIZE
    connection = get_connection(args)
    try:
        if type_ == 'movie':
            query = args.key
            if year is not None:
                try:
                    query_year = analyze_title(query).get('year')
                except IMDbError:
                    query_year = None
                if query_year is not None and query_year != year:
                    raise CLIError(
                        'title query specifies year %s but --year is %s'
                        % (query_year, year)
                    )
            if year is not None or kinds:
                items = connection.search_movie_advanced(
                    query, results=count, title_types=kinds or None,
                    year=year, year_window=year_window,
                )
            else:
                items = connection.search_movie(query, results=count)
        else:
            items = connection.search_person(args.key, results=count)

        if type_ == 'movie':
            items = filter_results(items, type_, args, kinds)
            items = sort_results(items, type_, args)

        as_json = getattr(args, 'format', 'text') == 'json'
        first = getattr(args, 'first', False)
        if not items:
            if as_json and not first:
                # Keep standard output parseable when nothing matches.
                print_json({
                    'type': type_, 'query': args.key, 'results': [],
                })
            filtered = type_ == 'movie' and (
                has_movie_filters(args) or bool(kinds)
            )
            raise CLIError(
                'no %s results found for %r%s' % (
                    type_, args.key,
                    ' matching the filters' if filtered else '',
                )
            )
        if first:
            connection.update(items[0])
            if as_json:
                print_json(item_document(items[0], type_, connection.urls))
            else:
                print_item(items[0], type_, connection.urls)
        elif as_json:
            print_json({
                'type': type_,
                'query': args.key,
                'results': [
                    item_document(item, type_, connection.urls)
                    for item in items[:count]
                ],
            })
        else:
            list_results(items, type_=type_, n=count)
    finally:
        connection.close()


def get_item(args):
    type_ = ITEM_TYPES[args.type][0]
    item_id = normalize_imdb_id(type_, args.key)
    connection = get_connection(args)
    try:
        if type_ == 'movie':
            item = connection.get_movie(item_id)
        else:
            item = connection.get_person(item_id)
        if not item:
            raise CLIError(
                '%s with IMDb id %r was not found' % (type_, args.key)
            )
        if getattr(args, 'format', 'text') == 'json':
            print_json(item_document(item, type_, connection.urls))
        else:
            print_item(item, type_, connection.urls)
    finally:
        connection.close()


def add_format_option(command_parser):
    command_parser.add_argument(
        '--format', choices=OUTPUT_FORMATS, default='text',
        help='output format (default: text); json prints one JSON document '
             'on standard output',
    )


class CommandParser(ArgumentParser):
    """Accept a bare help topic as an alias for the help option."""

    def parse_known_args(self, args=None, namespace=None):
        if args == ['help']:
            args = ['--help']
        return super().parse_known_args(args, namespace)


def make_parser(prog='cinemagoer'):
    parser = ArgumentParser(
        prog, description=(
            'Search and retrieve movies and people from a local IMDb '
            'dataset database.'
        ),
        formatter_class=RawDescriptionHelpFormatter,
        epilog=(
            'Database setup:\n'
            '  Import downloaded IMDb datasets with s32cinemagoer.py first.\n'
            '  Set --uri before the command or use CINEMAGOER_S3_URI.\n\n'
            'Examples:\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search movie "Miss Jerry" -n 5\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search person "Fred Astaire" --first\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search movie "the uprising" --year 2026 --sort votes\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search movie "matrix" --kind movie --min-votes 1000 '
            '--sort rating --first\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search movie "love" --genre drama --max-rating 6 '
            '--sort votes\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search tvshow "the 4400" --first\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'get movie tt0000009\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'get person nm0000001\n'
            f'  {prog} --uri sqlite:///cinemagoer.db '
            'search movie "the matrix" --format json\n\n'
            f'Use "{prog} help COMMAND" or "{prog} COMMAND --help" '
            f'or "{prog} COMMAND help" for command details.'
        ),
    )
    parser.add_argument('--version', action='version', version='%(prog)s ' + VERSION)
    parser.add_argument('--uri', default=os.getenv('CINEMAGOER_S3_URI'),
                        help='database URI (defaults to CINEMAGOER_S3_URI)')
    parser.add_argument('--debug', action='store_true',
                        help='show a traceback for expected runtime errors')

    command_parsers = parser.add_subparsers(
        metavar='command', dest='command', parser_class=CommandParser
    )
    command_parsers.required = True

    command_search_parser = command_parsers.add_parser(
        'search', help='search for movies or people',
        description='Search by movie title or person name.',
    )
    command_search_parser.add_argument(
        'type', type=item_type_word, metavar=_ITEM_TYPE_METAVAR,
        help='what to search for: movie (or title) for titles of any kind, '
             'tvshow (or series) for TV series and mini series, short for '
             'shorts, episode for TV episodes, person (or name) for people',
    )
    command_search_parser.add_argument('key', help='title or name of item to search for')
    command_search_parser.add_argument(
        '-n', type=positive_int, metavar='COUNT',
        help='maximum results to consider (default: 20)'
    )
    command_search_parser.add_argument('--first', action='store_true', help='display the full summary of the first result after filtering and sorting')
    add_format_option(command_search_parser)

    filter_options = command_search_parser.add_argument_group(
        'movie filters',
        'Filters apply to movie results before sorting and display.',
    )
    filter_options.add_argument(
        '--year', type=positive_int, metavar='YEAR',
        help='only movies whose start year is YEAR',
    )
    filter_options.add_argument(
        '--year-window', type=non_negative_int, default=0,
        metavar='YEARS',
        help='allow results within +/- YEARS of --year (default: 0)',
    )
    filter_options.add_argument(
        '--kind', action='append', metavar='KIND',
        help='only this title kind; may be repeated '
             '(e.g. movie, short, "tv series")',
    )
    filter_options.add_argument(
        '--genre', action='append', metavar='GENRE',
        help='only movies with this genre; may be repeated '
             '(matches any listed genre)',
    )
    filter_options.add_argument(
        '--min-rating', type=rating_value, metavar='RATING',
        help='only movies rated at least RATING (0-10)',
    )
    filter_options.add_argument(
        '--max-rating', type=rating_value, metavar='RATING',
        help='only movies rated at most RATING (0-10)',
    )
    filter_options.add_argument(
        '--min-votes', type=non_negative_int, metavar='VOTES',
        help='only movies with at least VOTES votes',
    )
    filter_options.add_argument(
        '--max-votes', type=non_negative_int, metavar='VOTES',
        help='only movies with at most VOTES votes',
    )
    filter_options.add_argument(
        '--min-runtime', type=positive_int, metavar='MINUTES',
        help='only movies at least MINUTES long',
    )
    filter_options.add_argument(
        '--max-runtime', type=positive_int, metavar='MINUTES',
        help='only movies at most MINUTES long',
    )

    sort_options = command_search_parser.add_argument_group(
        'movie sorting',
        'Sorting applies to movie results before display.',
    )
    sort_options.add_argument(
        '--sort', choices=SORT_FIELDS, default='relevance',
        help='sort key (default: relevance)',
    )
    sort_options.add_argument(
        '--order', choices=('asc', 'desc'),
        help='sort direction (default: asc for year and title, '
             'desc for relevance, rating, and votes)',
    )
    command_search_parser.set_defaults(func=search_item)

    command_get_parser = command_parsers.add_parser(
        'get', help='retrieve a movie or person by IMDb id',
        description=(
            'Display a movie or person summary, IMDb id, and IMDb page URL. '
            'Use digits, movie ids starting with tt, or person ids starting '
            'with nm.'
        ),
    )
    command_get_parser.add_argument(
        'type', type=item_type_word, metavar='{movie,person}',
        help='type of item to retrieve: movie (or title, tvshow, series, '
             'short, episode) for any title, person (or name) for people',
    )
    command_get_parser.add_argument(
        'key', help='IMDb id (digits or the appropriate tt/nm prefix)'
    )
    add_format_option(command_get_parser)
    command_get_parser.set_defaults(func=get_item)

    help_topics = {
        'search': command_search_parser,
        'get': command_get_parser,
    }
    command_help_parser = command_parsers.add_parser(
        'help', help='show general or command-specific help',
        description='Show help without connecting to a database.',
    )
    command_help_parser.add_argument(
        'topic', nargs='?', choices=help_topics,
        help='command to explain (default: general help)',
    )
    command_help_parser.set_defaults(
        func=lambda args: help_topics.get(args.topic, parser).print_help()
    )

    return parser


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    parser = make_parser()
    arguments = parser.parse_args(argv[1:])
    if arguments.command == 'search':
        if arguments.year_window and arguments.year is None:
            parser.error('--year-window requires --year')
        for minimum_name, maximum_name in (
            ('min_rating', 'max_rating'),
            ('min_votes', 'max_votes'),
            ('min_runtime', 'max_runtime'),
        ):
            minimum = getattr(arguments, minimum_name)
            maximum = getattr(arguments, maximum_name)
            if minimum is not None and maximum is not None and \
                    minimum > maximum:
                parser.error(
                    '--%s must not be greater than --%s' % (
                        minimum_name.replace('_', '-'),
                        maximum_name.replace('_', '-'),
                    )
                )
        if arguments.order == 'asc' and arguments.sort == 'relevance':
            parser.error(
                '--order asc cannot be used with --sort relevance'
            )
        if ITEM_TYPES[arguments.type][0] != 'movie':
            if has_movie_only_options(arguments):
                parser.error(
                    'filters and sorting are only supported for movie '
                    'searches'
                )
        else:
            try:
                search_kinds(arguments.type, arguments.kind)
            except CLIError as exc:
                parser.error(str(exc))
    try:
        arguments.func(arguments)
    except (CLIError, IMDbError) as exc:
        if arguments.debug:
            raise
        print('%s: error: %s' % (parser.prog, exc), file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
