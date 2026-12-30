from io import StringIO
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from lists.models import ListItem, UserList
from ratings.models import Category, Item, Rating, RatingSystem

User = get_user_model()
TEST_UAT_PASSWORD = 'UAT-Test-Password-2026!'


@override_settings(DEBUG=True)
class SeedUatCommandTests(TestCase):
    def test_offline_seed_is_idempotent(self):
        out = StringIO()
        with patch.dict(os.environ, {'UAT_PASSWORD': TEST_UAT_PASSWORD}):
            with patch('ratings.providers.search_subject') as provider:
                call_command('seed_uat', offline=True, stdout=out, stderr=out)
                first_counts = {
                    'items': Item.objects.count(),
                    'categories': Category.objects.count(),
                    'systems': RatingSystem.objects.count(),
                    'ratings': Rating.objects.count(),
                    'lists': UserList.objects.count(),
                    'list_items': ListItem.objects.count(),
                    'users': User.objects.count(),
                }
                call_command('seed_uat', offline=True, stdout=out, stderr=out)
        provider.assert_not_called()
        self.assertEqual(Item.objects.count(), first_counts['items'])
        self.assertEqual(Category.objects.count(), first_counts['categories'])
        self.assertEqual(RatingSystem.objects.count(), first_counts['systems'])
        self.assertEqual(Rating.objects.count(), first_counts['ratings'])
        self.assertEqual(UserList.objects.count(), first_counts['lists'])
        self.assertEqual(
            ListItem.objects.count(), first_counts['list_items']
        )
        self.assertEqual(User.objects.count(), first_counts['users'])

        alice = User.objects.get(username='uat_alice')
        self.assertTrue(alice.check_password(TEST_UAT_PASSWORD))
        self.assertIn(
            Group.objects.get(name='Content Admins'), alice.groups.all()
        )
        superuser = User.objects.get(username='uat_superuser')
        self.assertTrue(superuser.is_superuser)
        self.assertTrue(superuser.is_staff)

        movie = Item.objects.get(
            subject__slug='movie', name='Jaws (1975)'
        )
        self.assertFalse(movie.is_incomplete)
        cafe = Item.objects.get(
            subject__slug='cafe', name='Market Lane Coffee, Carlton'
        )
        self.assertFalse(cafe.is_incomplete)
        incomplete = Item.objects.get(
            subject__slug='cafe', name='Runyeh Coffee, Heathridge'
        )
        self.assertTrue(incomplete.is_incomplete)
        self.assertEqual(incomplete.external_url, '')
        archived = Item.objects.get(
            subject__slug='movie', name='UAT Archived Film'
        )
        self.assertTrue(archived.is_deleted)

        self.assertEqual(Category.objects.filter(subject__slug='movie').count(), 3)
        self.assertEqual(Category.objects.filter(subject__slug='cafe').count(), 3)
        self.assertTrue(
            RatingSystem.objects.get(name='UAT 100 Scale').versions.filter(
                major=1, minor=1
            ).exists()
        )
        self.assertTrue(
            RatingSystem.objects.get(name='UAT 10 Scale').versions.filter(
                major=2, minor=0
            ).exists()
        )
        self.assertEqual(
            Rating.objects.filter(
                user=alice,
                item=movie,
                category__name='Story',
                is_deleted=False,
            ).count(),
            1,
        )
        bob_list = UserList.objects.get(
            owner__username='uat_bob', name='UAT Cafes To Try'
        )
        self.assertEqual(
            bob_list.entries.filter(
                is_deleted=False, item__is_deleted=False
            ).count(),
            2,
        )

    def test_online_seed_calls_each_provider_once(self):
        calls = []

        def fake_search(subject, query, limit=None, **kwargs):
            calls.append((subject.slug, query, kwargs))
            if subject.slug == 'movie':
                return [
                    {
                        'name': 'UAT Live Movie (2020)',
                        'external_url': 'https://www.themoviedb.org/movie/1',
                        'external_id': '1',
                        'image_url': 'https://image.tmdb.org/t/p/w185/live.jpg',
                    },
                    {
                        'name': 'UAT Live Movie Two (2021)',
                        'external_url': 'https://www.themoviedb.org/movie/2',
                        'external_id': '2',
                        'image_url': 'https://image.tmdb.org/t/p/w185/live2.jpg',
                    },
                ]
            return [
                {
                    'name': 'UAT Live Cafe, Suburb',
                    'external_url': 'https://www.openstreetmap.org/node/1',
                    'external_id': 'node/1',
                },
                {
                    'name': 'UAT Live Cafe Two, Suburb',
                    'external_url': 'https://www.openstreetmap.org/node/2',
                    'external_id': 'node/2',
                },
            ]

        with patch.dict(os.environ, {'UAT_PASSWORD': TEST_UAT_PASSWORD}):
            with patch(
                'ratings.providers.search_subject', side_effect=fake_search
            ):
                call_command(
                    'seed_uat', stdout=StringIO(), stderr=StringIO()
                )
        self.assertEqual(len(calls), 2)
        self.assertEqual({call[0] for call in calls}, {'movie', 'cafe'})
        self.assertEqual(calls[1][0], 'cafe')
        self.assertEqual(calls[1][2].get('suburb'), 'Melbourne')
        movie = Item.objects.get(name='UAT Live Movie (2020)')
        self.assertEqual(
            movie.main_image_url,
            'https://image.tmdb.org/t/p/w185/live.jpg',
        )
        self.assertTrue(
            Item.objects.filter(name='UAT Live Cafe, Suburb').exists()
        )

    def test_seed_requires_explicit_password(self):
        with patch.dict(os.environ, {'UAT_PASSWORD': ''}):
            with self.assertRaises(CommandError):
                call_command(
                    'seed_uat',
                    offline=True,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

    def test_seed_rejects_retired_default_password(self):
        with patch.dict(
            os.environ, {'UAT_PASSWORD': 'UAT-Password-2026!'}
        ):
            with self.assertRaises(CommandError):
                call_command(
                    'seed_uat',
                    offline=True,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

    @override_settings(DEBUG=False)
    def test_seed_refuses_non_debug_environment(self):
        with patch.dict(os.environ, {'UAT_PASSWORD': TEST_UAT_PASSWORD}):
            with self.assertRaises(CommandError):
                call_command(
                    'seed_uat',
                    offline=True,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )
