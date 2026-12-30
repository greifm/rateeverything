from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings

from ratings import forms, providers, services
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
                    'vote_average': 8.1,
                    'vote_count': 1000,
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
        self.assertEqual(result['external_rating'], Decimal('0.81'))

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
        self.assertIsNone(result['external_rating'])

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

    def test_provider_specs_declare_search_and_validation_rules(self):
        tmdb = providers.PROVIDERS['tmdb']
        self.assertEqual(tmdb.name, 'TMDB')
        self.assertEqual(tmdb.subject_type, 'movie')
        self.assertEqual(
            tmdb.endpoint, 'https://api.themoviedb.org/3/search/movie'
        )
        self.assertEqual(tmdb.image_hosts, ('image.tmdb.org',))
        self.assertTrue(tmdb.supports_images)
        self.assertFalse(tmdb.allows_incomplete)
        self.assertEqual(tmdb.external_rating.max_value, Decimal('10'))
        self.assertIsNotNone(tmdb.external_rating.extract)
        self.assertTrue(
            providers.reference_is_valid(
                tmdb,
                'https://www.themoviedb.org/movie/550',
                '550',
            )
        )
        self.assertFalse(
            providers.reference_is_valid(
                tmdb,
                'https://example.com/movie/550',
                '550',
            )
        )
        self.assertFalse(
            providers.reference_is_valid(
                tmdb,
                'https://www.themoviedb.org/movie/550',
                'not-a-number',
            )
        )

        nominatim = providers.PROVIDERS['nominatim']
        self.assertEqual(nominatim.subject_type, 'cafe')
        self.assertEqual(
            nominatim.endpoint,
            'https://nominatim.openstreetmap.org/search',
        )
        self.assertEqual(nominatim.search_fields[0].name, 'suburb')
        self.assertEqual(nominatim.image_hosts, ())
        self.assertTrue(nominatim.allows_incomplete)
        self.assertIsNone(nominatim.external_rating)
        self.assertEqual(
            providers.csp_image_sources(),
            ('https://image.tmdb.org', 'data:'),
        )
        self.assertTrue(
            providers.image_url_is_allowed(
                tmdb, 'https://image.tmdb.org/t/p/w185/poster.jpg'
            )
        )
        self.assertFalse(
            providers.image_url_is_allowed(
                tmdb, 'http://image.tmdb.org/t/p/w185/poster.jpg'
            )
        )
        self.assertFalse(
            providers.image_url_is_allowed(
                nominatim, 'https://image.tmdb.org/t/p/w185/poster.jpg'
            )
        )
        self.assertEqual(
            providers.provider_links(
                ['nominatim', 'tmdb', 'tmdb', 'unknown']
            )[0]['key'],
            'tmdb',
        )
        self.assertTrue(providers.supports_external_rating(self.movie))
        self.assertFalse(providers.supports_external_rating(self.cafe))

    def test_tmdb_external_rating_requires_votes(self):
        payload = {
            'results': [
                {
                    'id': 550,
                    'title': 'Unreleased',
                    'release_date': '2030-01-01',
                    'vote_average': 0,
                    'vote_count': 0,
                }
            ]
        }
        with patch('ratings.providers._http_get_json', return_value=payload):
            results = providers.search_subject(self.movie, 'Unreleased')
        self.assertIsNone(results[0]['external_rating'])

    def test_fetch_external_rating_uses_provider_details(self):
        with patch(
            'ratings.providers._http_get_json',
            return_value={'vote_average': 7.2, 'vote_count': 12},
        ) as fetched:
            rating = providers.fetch_external_rating(self.movie, '550')
        self.assertEqual(rating, Decimal('0.72'))
        url = fetched.call_args.args[0]
        self.assertIn('/movie/550', url)
        self.assertIn('api_key=test-key', url)

    def test_fetch_external_rating_skips_unsupported_provider(self):
        with patch('ratings.providers._http_get_json') as fetched:
            self.assertIsNone(
                providers.fetch_external_rating(self.cafe, 'node/123')
            )
        fetched.assert_not_called()

    def test_normalize_external_rating_bounds(self):
        tmdb = providers.PROVIDERS['tmdb']
        self.assertEqual(
            providers.normalize_external_rating(tmdb, '7.4'),
            Decimal('0.74'),
        )
        for value in ('', None, '-1', '11', 'not-a-number'):
            with self.subTest(value=value):
                self.assertIsNone(
                    providers.normalize_external_rating(tmdb, value)
                )

    def test_search_form_fields_come_from_provider_spec(self):
        movie_form = forms.ItemSearchForm(subject=self.movie)
        self.assertEqual(movie_form.fields['query'].label, 'Movie title')
        self.assertEqual(movie_form.extra_fields, [])
        cafe_form = forms.ItemSearchForm(subject=self.cafe)
        self.assertEqual(cafe_form.fields['query'].label, 'Cafe name')
        self.assertEqual(
            [field.name for field in cafe_form.extra_fields], ['suburb']
        )

    def test_new_provider_only_needs_a_spec_and_subject(self):
        def build_params(query, limit, values):
            return {
                'q': query,
                'region': values.get('region', ''),
                'limit': limit,
            }

        def parse_results(data, limit):
            return data[:limit]

        spec = providers.ProviderSpec(
            key='example',
            name='Example Books',
            subject_type='book',
            endpoint='https://catalog.example.test/search',
            query_label='Book title',
            query_placeholder='e.g. Dune',
            external_url_pattern=r'https://catalog\.example\.test/book/\d+',
            external_id_pattern=r'\d+',
            build_params=build_params,
            parse_results=parse_results,
            attribution='Example Books attribution.',
            homepage='https://catalog.example.test/',
            search_fields=(
                providers.SearchField(name='region', label='Region'),
            ),
            image_hosts=('covers.example.test',),
            supports_images=True,
            allows_incomplete=True,
            incomplete_name_fields=('region',),
        )
        with patch.dict(providers.PROVIDERS, {'example': spec}):
            subject = Subject.objects.create(
                name='Book',
                slug='book',
                external_database_name='Example Books',
                provider='example',
            )
            form = forms.ItemSearchForm(subject=subject)
            self.assertEqual(form.fields['query'].label, 'Book title')
            self.assertEqual(
                [field.name for field in form.extra_fields], ['region']
            )
            payload = [
                {
                    'name': 'Dune',
                    'external_url': 'https://catalog.example.test/book/1',
                    'external_id': '1',
                    'subtitle': '1965 · book',
                    'image_url': 'https://covers.example.test/dune.jpg',
                },
                {
                    'name': 'Not Canonical',
                    'external_url': 'https://example.com/book/2',
                    'external_id': '2',
                },
            ]
            with patch(
                'ratings.providers._http_get_json', return_value=payload
            ) as fetched:
                results = providers.search_subject(
                    subject, 'Dune', region='WA'
                )
            self.assertEqual(results[0]['external_id'], '1')
            self.assertEqual(len(results), 1)
            self.assertIn('q=Dune', fetched.call_args.args[0])
            self.assertIn('region=WA', fetched.call_args.args[0])
            self.assertIn(
                'https://covers.example.test',
                providers.csp_image_sources(),
            )
            user = get_user_model().objects.create_user('provider-user')
            item = services.create_incomplete_item(
                user, subject, 'dune', 'WA'
            )
            self.assertEqual(item.name, 'Dune, WA')
            self.assertTrue(item.is_incomplete)
