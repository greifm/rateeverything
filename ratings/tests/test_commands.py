from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command

from ratings import providers, services
from ratings.models import Item

from .base import AppTestCase


class RefreshExternalRatingsCommandTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.rated_item = services.create_item(
            self.alice,
            self.movie,
            'Rated Remote Film',
            'https://www.themoviedb.org/movie/550',
            '550',
        )
        self.other_movie = services.create_item(
            self.alice,
            self.movie,
            'Other Remote Film',
            'https://www.themoviedb.org/movie/551',
            '551',
        )
        self.cafe_item = services.create_item(
            self.alice,
            self.cafe,
            'Cafe Without Rating',
            'https://www.openstreetmap.org/node/123',
        )

    def test_command_refreshes_only_providers_with_queryable_ratings(self):
        out = StringIO()
        err = StringIO()

        def fake_fetch(subject, external_id):
            return {
                '550': Decimal('0.80'),
                '551': Decimal('0.20'),
            }[external_id]

        with patch(
            'ratings.providers.fetch_external_rating',
            side_effect=fake_fetch,
        ) as fetch:
            call_command(
                'refresh_external_ratings',
                delay=0,
                stdout=out,
                stderr=err,
            )
        self.rated_item.refresh_from_db()
        self.other_movie.refresh_from_db()
        self.cafe_item.refresh_from_db()
        self.assertEqual(self.rated_item.external_rating, Decimal('0.80'))
        self.assertEqual(self.other_movie.external_rating, Decimal('0.20'))
        self.assertIsNone(self.cafe_item.external_rating)
        self.assertEqual(fetch.call_count, 2)
        self.assertIn('2 updated', out.getvalue())
        self.assertEqual(err.getvalue(), '')

    def test_command_keeps_existing_rating_when_provider_fails(self):
        Item.objects.filter(pk=self.rated_item.pk).update(
            external_rating=Decimal('0.40')
        )
        out = StringIO()
        err = StringIO()
        with patch(
            'ratings.providers.fetch_external_rating',
            side_effect=providers.ProviderError('provider unavailable'),
        ):
            call_command(
                'refresh_external_ratings',
                delay=0,
                stdout=out,
                stderr=err,
            )
        self.rated_item.refresh_from_db()
        self.assertEqual(self.rated_item.external_rating, Decimal('0.40'))
        self.assertIn('2 failed', out.getvalue())
        self.assertIn('Rated Remote Film', err.getvalue())
