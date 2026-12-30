import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Mapping

from django.conf import settings
from django.core.cache import cache


class ProviderError(Exception):
    """Raised when a search provider cannot fulfil a request."""


def _http_get_json(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(
            request, timeout=settings.PROVIDER_TIMEOUT
        ) as response:
            raw = response.read(settings.PROVIDER_MAX_RESPONSE_BYTES + 1)
            if len(raw) > settings.PROVIDER_MAX_RESPONSE_BYTES:
                raise ProviderError(
                    'The search provider response was too large.'
                )
            return json.loads(raw.decode('utf-8'))
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        TimeoutError,
        OSError,
        ValueError,
    ) as error:
        raise ProviderError(
            'The search provider is unavailable right now.'
        ) from error


@dataclass(frozen=True)
class SearchField:
    """An extra search input declared by a provider."""

    name: str
    label: str
    placeholder: str = ''
    max_length: int = 200
    required: bool = False


@dataclass(frozen=True)
class ExternalRatingSource:
    """How a provider exposes a per-item external rating."""

    max_value: Decimal
    endpoint: str = ''
    extract: Callable[[Any], Any] | None = None
    build_params: Callable[[], Mapping[str, str]] | None = None
    build_headers: Callable[[], Mapping[str, str]] | None = None


@dataclass(frozen=True)
class ProviderSpec:
    """Everything needed to search, validate, and credit a subject provider.

    Register a spec below and seed a ``Subject`` whose ``provider`` is its key;
    search, validation, and UI behavior need no branches elsewhere. Add a
    setting in ``settings.py`` only when the provider needs API credentials or
    a provider-specific rate limit.
    """

    key: str
    name: str
    subject_type: str
    endpoint: str
    query_label: str
    query_placeholder: str
    external_url_pattern: str
    external_id_pattern: str
    build_params: Callable[[str, int, Mapping[str, str]], Mapping[str, str]]
    parse_results: Callable[[Any, int], list[dict[str, Any]]]
    attribution: str = ''
    homepage: str = ''
    build_headers: Callable[[Mapping[str, str]], Mapping[str, str]] | None = None
    search_fields: tuple[SearchField, ...] = ()
    image_hosts: tuple[str, ...] = ()
    supports_images: bool = False
    allows_incomplete: bool = False
    incomplete_name_fields: tuple[str, ...] = ()
    config_setting: str = ''
    config_error: str = ''
    rate_limit_scope: str = ''
    rate_limit_setting: str = 'PROVIDER_THROTTLE_SECONDS'
    footer_attribution_prefix: str = ''
    footer_url: str = ''
    footer_link_text: str = ''
    footer_attribution_suffix: str = ''
    external_rating: ExternalRatingSource | None = None


def _tmdb_params(query, limit, values):
    return {
        'api_key': settings.TMDB_API_KEY,
        'query': query,
        'include_adult': 'false',
        'language': 'en-US',
        'page': 1,
    }


def _tmdb_rating_params():
    return {
        'api_key': settings.TMDB_API_KEY,
        'language': 'en-US',
    }


def _tmdb_extract_rating(data):
    if not isinstance(data, dict):
        return None
    try:
        vote_count = int(data.get('vote_count') or 0)
    except (TypeError, ValueError):
        return None
    if vote_count <= 0:
        return None
    return data.get('vote_average')


def _parse_tmdb_results(data, limit):
    results = []
    for movie in (data or {}).get('results', [])[:limit]:
        movie_id = movie.get('id')
        if movie_id is None:
            continue
        title = movie.get('title') or movie.get('original_title') or 'Untitled'
        year = (movie.get('release_date') or '')[:4]
        name = f'{title} ({year})' if year else title
        poster_path = movie.get('poster_path') or ''
        image_url = (
            f'https://image.tmdb.org/t/p/w185{poster_path}'
            if poster_path
            else ''
        )
        results.append(
            {
                'name': name[:200],
                'external_url': f'https://www.themoviedb.org/movie/{movie_id}',
                'external_id': str(movie_id),
                'subtitle': f'{year or "unknown year"} · movie',
                'image_url': image_url,
                'external_rating': _tmdb_extract_rating(movie),
            }
        )
    return results


def _nominatim_params(query, limit, values):
    search = query
    suburb = (values.get('suburb') or '').strip()
    if suburb:
        search = f'{query}, {suburb}'
    return {
        'format': 'json',
        'limit': limit,
        'q': search,
        'addressdetails': 1,
        'accept-language': 'en',
    }


def _nominatim_headers(values):
    return {'User-Agent': settings.NOMINATIM_USER_AGENT}


def _parse_nominatim_results(data, limit):
    results = []
    for place in (data or [])[:limit]:
        name = place.get('name') or (
            (place.get('display_name') or '').split(',')[0].strip()
        )
        address = place.get('address') or {}
        suburb = (
            address.get('suburb')
            or address.get('city')
            or address.get('town')
            or address.get('village')
        )
        display_name = (
            f'{name}, {suburb}'
            if (name and suburb)
            else (name or 'Unknown place')
        )
        osm_type = place.get('osm_type')
        osm_id = place.get('osm_id')
        if not osm_type or osm_id is None:
            continue
        full_address = (place.get('display_name') or '').strip()
        results.append(
            {
                'name': display_name.strip()[:200],
                'external_url': (
                    f'https://www.openstreetmap.org/{osm_type}/{osm_id}'
                ),
                'external_id': f'{osm_type}/{osm_id}',
                'subtitle': full_address[:255],
                'address': full_address[:255],
            }
        )
    return results


TMDB = ProviderSpec(
    key='tmdb',
    name='TMDB',
    subject_type='movie',
    endpoint='https://api.themoviedb.org/3/search/movie',
    query_label='Movie title',
    query_placeholder='e.g. Jaws',
    external_url_pattern=r'https://www\.themoviedb\.org/movie/\d+/?',
    external_id_pattern=r'\d+',
    build_params=_tmdb_params,
    parse_results=_parse_tmdb_results,
    attribution=(
        'This product uses the TMDB API but is not endorsed, certified, or '
        'otherwise approved by TMDB.'
    ),
    homepage='https://www.themoviedb.org/',
    image_hosts=('image.tmdb.org',),
    supports_images=True,
    external_rating=ExternalRatingSource(
        max_value=Decimal('10'),
        endpoint='https://api.themoviedb.org/3/movie/{external_id}',
        build_params=_tmdb_rating_params,
        extract=_tmdb_extract_rating,
    ),
    config_setting='TMDB_API_KEY',
    rate_limit_scope='tmdb',
    rate_limit_setting='PROVIDER_THROTTLE_SECONDS',
    footer_attribution_prefix='Movie search via ',
    footer_link_text='TMDB',
    footer_attribution_suffix=(
        ' — this product uses the TMDB API but is not endorsed or certified '
        'by TMDB.'
    ),
)

NOMINATIM = ProviderSpec(
    key='nominatim',
    name='OpenStreetMap Nominatim',
    subject_type='cafe',
    endpoint='https://nominatim.openstreetmap.org/search',
    query_label='Cafe name',
    query_placeholder='e.g. Lisa Cafe',
    external_url_pattern=(
        r'https://www\.openstreetmap\.org/(?:node|way|relation)/\d+/?'
    ),
    external_id_pattern=r'(?:node|way|relation)/\d+',
    build_params=_nominatim_params,
    parse_results=_parse_nominatim_results,
    attribution=(
        'Search results © OpenStreetMap contributors, available under the '
        'Open Database License (ODbL).'
    ),
    homepage='https://www.openstreetmap.org/',
    build_headers=_nominatim_headers,
    search_fields=(
        SearchField(
            name='suburb',
            label='Suburb',
            placeholder='e.g. Brunswick',
        ),
    ),
    allows_incomplete=True,
    incomplete_name_fields=('suburb',),
    config_setting='NOMINATIM_USER_AGENT',
    rate_limit_scope='nominatim',
    rate_limit_setting='PROVIDER_THROTTLE_SECONDS',
    footer_attribution_prefix='Cafe search data © ',
    footer_url='https://www.openstreetmap.org/copyright',
    footer_link_text='OpenStreetMap contributors',
    footer_attribution_suffix='.',
)

PROVIDERS = {
    TMDB.key: TMDB,
    NOMINATIM.key: NOMINATIM,
}


def provider_specs():
    return tuple(PROVIDERS.values())


def provider_spec(subject):
    return PROVIDERS.get(subject.provider)


def get_provider(subject):
    spec = provider_spec(subject)
    if spec is None:
        raise ProviderError(
            f'No search provider is configured for {subject.name}.'
        )
    return spec


def configured(spec):
    if not spec.config_setting:
        return True
    return bool(getattr(settings, spec.config_setting, ''))


def _config_error(spec):
    if spec.config_error:
        return spec.config_error
    return f'{spec.config_setting} is not configured.'


def _rate_limit_seconds(spec):
    return getattr(
        settings, spec.rate_limit_setting, settings.PROVIDER_THROTTLE_SECONDS
    )


def _throttle_search(spec, throttle_key):
    seconds = _rate_limit_seconds(spec)
    if seconds <= 0:
        return
    scope = spec.rate_limit_scope or spec.key
    key = f'ratings:search:{scope}:{throttle_key or "global"}'
    now = time.time()
    last = cache.get(key)
    if last is not None and now - last < seconds:
        raise ProviderError('Please wait a moment before searching again.')
    cache.set(key, now, timeout=seconds + 1)


def _matches(pattern, value):
    if not pattern:
        return True
    return re.fullmatch(pattern, value or '', re.IGNORECASE) is not None


def reference_is_valid(spec, external_url, external_id):
    if spec is None:
        return False
    return (
        bool(external_url)
        and bool(external_id)
        and _matches(spec.external_url_pattern, external_url)
        and _matches(spec.external_id_pattern, external_id)
    )


def image_hosts(spec):
    if spec is None or not spec.supports_images:
        return ()
    return spec.image_hosts


def image_url_is_allowed(spec, value):
    if not value:
        return True
    if not spec or not spec.supports_images:
        return False
    parsed = urllib.parse.urlsplit(value)
    try:
        port = parsed.port
    except ValueError:
        return False
    allowed_hosts = {
        host.casefold() for host in image_hosts(spec) if host
    }
    return (
        parsed.scheme == 'https'
        and not parsed.username
        and not parsed.password
        and port in (None, 443)
        and (parsed.hostname or '').casefold() in allowed_hosts
    )


def csp_image_sources():
    sources = []
    for spec in provider_specs():
        for host in image_hosts(spec):
            source = f'https://{host}'
            if source not in sources:
                sources.append(source)
    if 'data:' not in sources:
        sources.append('data:')
    return tuple(sources)


def _validate_result(spec, result):
    if not isinstance(result, dict):
        return False
    name = result.get('name')
    external_url = result.get('external_url')
    external_id = result.get('external_id')
    if not all(
        isinstance(value, str) and value
        for value in (name, external_url, external_id)
    ):
        return False
    return reference_is_valid(spec, external_url, external_id)


def normalize_external_rating(spec, value):
    """Normalize a provider's raw rating to a nullable 0..1 fraction."""
    source = spec.external_rating if spec else None
    if source is None or value is None or value == '':
        return None
    try:
        rating = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if (
        not rating.is_finite()
        or rating < 0
        or source.max_value <= 0
        or rating > source.max_value
    ):
        return None
    return (rating / source.max_value).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )


def _clean_result(spec, result):
    cleaned = dict(result)
    for key in (
        'name',
        'external_url',
        'external_id',
        'subtitle',
        'address',
        'image_url',
    ):
        value = cleaned.get(key, '')
        cleaned[key] = '' if value is None else str(value).strip()
    if cleaned.get('image_url') and not image_url_is_allowed(
        spec, cleaned['image_url']
    ):
        cleaned['image_url'] = ''
    cleaned['external_rating'] = normalize_external_rating(
        spec, result.get('external_rating')
    )
    return cleaned


def search_subject(subject, query, limit=None, **kwargs):
    spec = get_provider(subject)
    if not configured(spec):
        raise ProviderError(_config_error(spec))
    throttle_key = kwargs.get('throttle_key', 'global')
    _throttle_search(spec, throttle_key)
    limit = limit or settings.PROVIDER_SEARCH_LIMIT
    values = {
        field.name: str(kwargs.get(field.name, '') or '').strip()
        for field in spec.search_fields
    }
    params = spec.build_params(query, limit, values)
    url = spec.endpoint
    if params:
        separator = '&' if '?' in url else '?'
        url = f'{url}{separator}{urllib.parse.urlencode(params)}'
    headers = spec.build_headers(values) if spec.build_headers else None
    data = _http_get_json(url, headers=headers)
    results = []
    for raw in spec.parse_results(data, limit):
        if not _validate_result(spec, raw):
            continue
        results.append(_clean_result(spec, raw))
        if len(results) >= limit:
            break
    return results


def provider_info(subject):
    spec = provider_spec(subject)
    if spec is None:
        return None
    return {
        'key': spec.key,
        'name': spec.name,
        'subject_type': spec.subject_type,
        'attribution': spec.attribution,
        'homepage': spec.homepage,
        'configured': configured(spec),
        'allows_incomplete': spec.allows_incomplete,
        'supports_images': spec.supports_images,
        'supports_external_rating': spec.external_rating is not None,
    }


def allows_incomplete(subject):
    spec = provider_spec(subject)
    return bool(spec and spec.allows_incomplete)


def supports_images(subject):
    spec = provider_spec(subject)
    return bool(spec and spec.supports_images and spec.image_hosts)


def supports_external_rating(subject):
    spec = provider_spec(subject)
    return bool(spec and spec.external_rating is not None)


def fetch_external_rating(subject, external_id):
    """Fetch and normalize the provider's current rating for an item."""
    spec = get_provider(subject)
    source = spec.external_rating
    if source is None or not external_id:
        return None
    if not configured(spec):
        raise ProviderError(_config_error(spec))
    if not source.endpoint:
        return None
    url = source.endpoint.format(
        external_id=urllib.parse.quote(str(external_id), safe='')
    )
    params = source.build_params() if source.build_params else {}
    if params:
        separator = '&' if '?' in url else '?'
        url = f'{url}{separator}{urllib.parse.urlencode(params)}'
    headers = (
        source.build_headers()
        if source.build_headers
        else None
    )
    data = _http_get_json(url, headers=headers)
    raw_rating = source.extract(data) if source.extract else None
    return normalize_external_rating(spec, raw_rating)


def provider_links(provider_keys):
    """Return footer metadata for the providers used by active subjects."""
    active_keys = set(provider_keys)
    links = []
    for key, spec in PROVIDERS.items():
        if key not in active_keys:
            continue
        links.append(
            {
                'key': key,
                'name': spec.name,
                'url': spec.footer_url or spec.homepage,
                'prefix': spec.footer_attribution_prefix,
                'link_text': spec.footer_link_text or spec.name,
                'suffix': spec.footer_attribution_suffix,
            }
        )
    return links


def capitalise_words(value):
    words = []
    for word in (value or '').split():
        if word.isupper() and len(word) <= 3:
            words.append(word)
        elif word.islower() or word.isupper():
            words.append(word.capitalize())
        else:
            words.append(word)
    return ' '.join(words)


def format_incomplete_name(name, values):
    parts = [capitalise_words(' '.join((name or '').split()))]
    for value in values:
        cleaned = capitalise_words(' '.join((value or '').split()))
        if cleaned:
            parts.append(cleaned)
    return ', '.join(part for part in parts if part)


def incomplete_item_name(subject, name, search_values):
    spec = provider_spec(subject)
    fields = spec.incomplete_name_fields if spec else ()
    return format_incomplete_name(
        name, [search_values.get(field, '') for field in fields]
    )
