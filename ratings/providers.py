import json
import time
import urllib.error
import urllib.parse
import urllib.request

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


def _throttle_search(scope, throttle_key):
    seconds = settings.PROVIDER_THROTTLE_SECONDS
    if seconds <= 0:
        return
    key = f'ratings:search:{scope}:{throttle_key or "global"}'
    now = time.time()
    last = cache.get(key)
    if last is not None and now - last < seconds:
        raise ProviderError('Please wait a moment before searching again.')
    cache.set(key, now, timeout=seconds + 1)


class SearchProvider:
    name = 'external database'
    attribution = ''

    def configured(self):
        return True

    def search(self, query, limit=None, **kwargs):
        raise NotImplementedError


class TmdbMovieProvider(SearchProvider):
    name = 'TMDB'
    attribution = (
        'This product uses the TMDB API but is not endorsed, certified, or '
        'otherwise approved by TMDB.'
    )

    def configured(self):
        return bool(settings.TMDB_API_KEY)

    def search(self, query, limit=None, throttle_key='global', **kwargs):
        if not settings.TMDB_API_KEY:
            raise ProviderError('TMDB_API_KEY is not configured.')
        _throttle_search('tmdb', throttle_key)
        limit = limit or settings.PROVIDER_SEARCH_LIMIT
        params = {
            'api_key': settings.TMDB_API_KEY,
            'query': query,
            'include_adult': 'false',
            'language': 'en-US',
            'page': 1,
        }
        url = 'https://api.themoviedb.org/3/search/movie?' + urllib.parse.urlencode(
            params
        )
        data = _http_get_json(url)
        results = []
        for movie in data.get('results', [])[:limit]:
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
                    'external_url': (
                        f'https://www.themoviedb.org/movie/{movie["id"]}'
                    ),
                    'external_id': str(movie['id']),
                    'subtitle': f'{year or "unknown year"} · movie',
                    'image_url': image_url,
                }
            )
        return results


class NominatimCafeProvider(SearchProvider):
    name = 'OpenStreetMap Nominatim'
    attribution = (
        'Search results © OpenStreetMap contributors, available under the '
        'Open Database License (ODbL).'
    )

    def configured(self):
        return bool(settings.NOMINATIM_USER_AGENT)

    def search(
        self,
        query,
        limit=None,
        suburb='',
        throttle_key='global',
        **kwargs,
    ):
        if not settings.NOMINATIM_USER_AGENT:
            raise ProviderError('NOMINATIM_USER_AGENT is not configured.')
        _throttle_search('nominatim', throttle_key)
        limit = limit or settings.PROVIDER_SEARCH_LIMIT
        q = f'{query}, {suburb}'.strip(', ') if suburb else query
        params = {
            'format': 'json',
            'limit': limit,
            'q': q,
            'addressdetails': 1,
            'accept-language': 'en',
        }
        url = (
            'https://nominatim.openstreetmap.org/search?'
            + urllib.parse.urlencode(params)
        )
        data = _http_get_json(
            url, headers={'User-Agent': settings.NOMINATIM_USER_AGENT}
        )
        results = []
        for place in data[:limit]:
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
            address = (place.get('display_name') or '').strip()
            results.append(
                {
                    'name': display_name.strip()[:200],
                    'external_url': (
                        f'https://www.openstreetmap.org/{osm_type}/{osm_id}'
                    ),
                    'external_id': f'{osm_type}/{osm_id}',
                    'subtitle': address[:255],
                    'address': address[:255],
                }
            )
        return results

PROVIDERS = {
    'tmdb': TmdbMovieProvider(),
    'nominatim': NominatimCafeProvider(),
}


def get_provider(subject):
    provider = PROVIDERS.get(subject.provider)
    if provider is None:
        raise ProviderError(
            f'No search provider is configured for {subject.name}.'
        )
    return provider


def provider_info(subject):
    provider = PROVIDERS.get(subject.provider)
    if provider is None:
        return None
    return {
        'name': provider.name,
        'attribution': provider.attribution,
        'configured': provider.configured(),
    }


def search_subject(subject, query, limit=None, **kwargs):
    return get_provider(subject).search(query, limit=limit, **kwargs)
