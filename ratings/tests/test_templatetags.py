from decimal import Decimal

from django.test import SimpleTestCase

from ratings.templatetags import ratings_tags


class NumberFormattingTests(SimpleTestCase):
    def test_compact_number_trims_trailing_zeroes(self):
        cases = {
            Decimal('2.00'): '2',
            Decimal('2.50'): '2.5',
            Decimal('2.55'): '2.55',
            Decimal('0.00'): '0',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(
                    ratings_tags.compact_number(value), expected
                )

    def test_percent_trims_trailing_zeroes(self):
        cases = {
            Decimal('0.8'): '80%',
            Decimal('0.705'): '70.5%',
            Decimal('0.7938'): '79.38%',
            Decimal('0'): '0%',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(ratings_tags.percent(value), expected)

    def test_signed_percent_trims_trailing_zeroes(self):
        cases = {
            Decimal('0.2'): '+20%',
            Decimal('0.2038'): '+20.38%',
            Decimal('-0.2'): '-20%',
            Decimal('0'): '0%',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(
                    ratings_tags.signed_percent(value), expected
                )

    def test_history_summary_trims_rating_scores_only(self):
        self.assertEqual(
            ratings_tags.compact_history_summary(
                'Rated Story on "Jaws": 2.00/3'
            ),
            'Rated Story on "Jaws": 2/3',
        )
        self.assertEqual(
            ratings_tags.compact_history_summary(
                'Updated rating for Story on "Jaws": 2.00 → 2.50'
            ),
            'Updated rating for Story on "Jaws": 2 → 2.5',
        )
        self.assertEqual(
            ratings_tags.compact_history_summary(
                'Created rating system "Scale" (max 3, v1.0)'
            ),
            'Created rating system "Scale" (max 3, v1.0)',
        )
