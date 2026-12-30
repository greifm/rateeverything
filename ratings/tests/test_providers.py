from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from ratings import providers
from ratings.models import Subject


@override_settings(
    TMDB_API_KEY='test-key',
    NOMINATIM_USER_AGENT='RateEverythingTest/1.0 (test@example.com)',
    PROVIDER_THROTTLE_SECONDS=0,
)
class ProviderTests(TestCase):
    def setUp(self):
        cache.clear()
        self.movie = Subject.objects.get(slug='movie')
        self.cafe = Subject.objects.get(slug='cafe')

    def test_provider_info_maps_subjects(self):
        movie_info = providers.provider_info(self.movie)
        self.assertEqual(movie_info['name'], 'TMDB')
        self.assertTrue(movie_info['configured'])
        cafe_info = providers.provider_info(self.cafe)
        self.assertEqual(cafe_info['name'], 'OpenStreetMap Nominatim')
        self.assertTrue(cafe_info['configured'])

    def test_tmdb_search_parses_results(self):
        payload = {
            'results': [
                {
                    'id': 550,
                    'title': 'Fight Club',
                    'original_title': 'Fight Club',
                    'release_date': '1999-10-15',
                    'poster_path': '/poster.jpg',
                }
            ]
        }
        with patch('ratings.providers._http_get_json', return_value=payload):
            results = providers.search_subject(self.movie, 'fight club')
        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result['name'], 'Fight Club (1999)')
        self.assertEqual(result['external_url'], 'https://www.themoviedb.org/movie/550')
        self.assertEqual(result['external_id'], '550')
        self.assertIn('1999', result['subtitle'])
        self.assertEqual(
            result['image_url'],
            'https://image.tmdb.org/t/p/w185/poster.jpg',
        )

    def test_nominatim_search_parses_results(self):
        payload = [
            {
                'name': 'Lisa Cafe',
                'display_name': 'Lisa Cafe, Brunswick, Victoria, Australia',
                'osm_type': 'node',
                'osm_id': 123,
                'address': {'suburb': 'Brunswick'},
            }
        ]
        with patch('ratings.providers._http_get_json', return_value=payload):
            results = providers.search_subject(self.cafe, 'Lisa Cafe', suburb='Brunswick')
        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result['name'], 'Lisa Cafe, Brunswick')
        self.assertEqual(result['external_url'], 'https://www.openstreetmap.org/node/123')
        self.assertEqual(result['external_id'], 'node/123')
        self.assertEqual(result['address'], 'Lisa Cafe, Brunswick, Victoria, Australia')
        self.assertEqual(result['subtitle'], 'Lisa Cafe, Brunswick, Victoria, Australia')

    def test_nominatim_combines_name_and_suburb_in_query(self):
        from django.conf import settings

        payload = []
        with patch('ratings.providers._http_get_json', return_value=payload) as mock:
            providers.search_subject(self.cafe, 'Lisa Cafe', suburb='Brunswick')
        url = mock.call_args.args[0]
        self.assertIn('q=Lisa+Cafe%2C+Brunswick', url)
        self.assertEqual(
            mock.call_args.kwargs['headers']['User-Agent'],
            settings.NOMINATIM_USER_AGENT,
        )

    @override_settings(TMDB_API_KEY='')
    def test_tmdb_missing_key_raises(self):
        with self.assertRaises(providers.ProviderError):
            providers.search_subject(self.movie, 'anything')

    def test_unknown_provider_raises(self):
        other = Subject.objects.create(
            name='Other',
            slug='other',
            external_database_name='Other',
            provider='',
        )
        self.assertIsNone(providers.provider_info(other))
        with self.assertRaises(providers.ProviderError):
            providers.get_provider(other)

    @override_settings(PROVIDER_THROTTLE_SECONDS=1)
    def test_nominatim_throttle(self):
        payload = []
        with patch('ratings.providers._http_get_json', return_value=payload):
            providers.search_subject(self.cafe, 'first')
            with self.assertRaises(providers.ProviderError):
                providers.search_subject(self.cafe, 'second')

    @override_settings(PROVIDER_THROTTLE_SECONDS=1)
    def test_nominatim_throttle_is_per_key(self):
        payload = []
        with patch('ratings.providers._http_get_json', return_value=payload):
            providers.search_subject(
                self.cafe, 'first', throttle_key='user:1'
            )
            with self.assertRaises(providers.ProviderError):
                providers.search_subject(
                    self.cafe, 'second', throttle_key='user:1'
                )
            providers.search_subject(
                self.cafe, 'other user', throttle_key='user:2'
            )
