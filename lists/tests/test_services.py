from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError

from ratings import services as rating_services
from ratings.models import Item
from ratings.tests.base import AppTestCase

from lists import services
from lists.models import ListItem, UserList


class UserListServiceTests(AppTestCase):
    def test_create_list_and_history(self):
        user_list = services.create_list(
            self.alice, 'Favourites', 'My favourites'
        )
        self.assertEqual(user_list.owner, self.alice)
        self.assertEqual(user_list.name, 'Favourites')
        self.assertEqual(user_list.description, 'My favourites')
        self.assertFalse(user_list.is_deleted)
        events = [
            event
            for event in rating_services.public_user_events(self.alice)
            if event.entity_type == 'user_list'
        ]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].action, 'create')

    def test_only_owner_can_update_or_delete_list(self):
        user_list = services.create_list(self.alice, 'Favourites')
        with self.assertRaises(PermissionDenied):
            services.update_list(self.bob, user_list, 'Hacked', '')
        with self.assertRaises(PermissionDenied):
            services.soft_delete_list(self.bob, user_list)
        services.update_list(self.alice, user_list, 'Renamed', 'New text')
        self.assertEqual(user_list.name, 'Renamed')
        self.assertEqual(user_list.description, 'New text')
        services.soft_delete_list(self.alice, user_list)
        self.assertTrue(user_list.is_deleted)
        self.assertTrue(UserList.objects.filter(pk=user_list.pk).exists())

    def test_only_owner_can_add_or_remove_items(self):
        user_list = services.create_list(self.alice, 'Favourites')
        with self.assertRaises(PermissionDenied):
            services.add_item(self.bob, user_list, self.jaws)
        entry = services.add_item(self.alice, user_list, self.jaws)
        with self.assertRaises(PermissionDenied):
            services.remove_item(self.bob, user_list, self.jaws)
        self.assertFalse(entry.is_deleted)

    def test_add_item_is_idempotent_and_remove_soft_deletes(self):
        user_list = services.create_list(self.alice, 'Favourites')
        entry = services.add_item(self.alice, user_list, self.jaws)
        same = services.add_item(self.alice, user_list, self.jaws)
        self.assertEqual(entry.pk, same.pk)
        self.assertEqual(
            ListItem.objects.filter(
                user_list=user_list, item=self.jaws, is_deleted=False
            ).count(),
            1,
        )
        item_events = [
            event
            for event in rating_services.public_item_events(self.jaws)
            if event.entity_type == 'user_list'
        ]
        self.assertEqual(len(item_events), 1)
        self.assertEqual(
            len(list(services.active_entries(user_list))), 1
        )
        services.remove_item(self.alice, user_list, self.jaws)
        entry.refresh_from_db()
        self.assertTrue(entry.is_deleted)
        self.assertEqual(list(services.active_entries(user_list)), [])
        item_events = [
            event
            for event in rating_services.public_item_events(self.jaws)
            if event.entity_type == 'user_list'
        ]
        self.assertEqual(len(item_events), 2)

    def test_deleted_item_or_list_cannot_gain_items(self):
        user_list = services.create_list(self.alice, 'Favourites')
        rating_services.soft_delete_item(self.alice, self.jaws)
        with self.assertRaises(ValidationError):
            services.add_item(self.alice, user_list, self.jaws)
        user_list = services.create_list(self.alice, 'Other')
        services.soft_delete_list(self.alice, user_list)
        with self.assertRaises(ValidationError):
            services.add_item(self.alice, user_list, self.jaws)

    def test_active_entries_skip_soft_deleted_items(self):
        user_list = services.create_list(self.alice, 'Favourites')
        services.add_item(self.alice, user_list, self.jaws)
        rating_services.soft_delete_item(self.alice, self.jaws)
        self.assertEqual(list(services.active_entries(user_list)), [])

    def test_deleted_list_hides_its_public_history(self):
        user_list = services.create_list(self.alice, 'Temporary')
        services.add_item(self.alice, user_list, self.jaws)
        services.soft_delete_list(self.alice, user_list)
        user_list_events = [
            event
            for event in rating_services.public_user_events(self.alice)
            if event.entity_type == 'user_list'
        ]
        item_list_events = [
            event
            for event in rating_services.public_item_events(self.jaws)
            if event.entity_type == 'user_list'
        ]
        self.assertEqual(user_list_events, [])
        self.assertEqual(item_list_events, [])


class TopListServiceTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.great = rating_services.create_item(
            self.bob, self.movie, 'Great Film', 'https://example.com/great'
        )
        self.cafe_category = rating_services.create_category(
            self.alice, self.cafe, 'Coffee', weight=1
        )
        self.cafe_item = rating_services.create_item(
            self.alice, self.cafe, 'Good Cafe', 'https://example.com/cafe'
        )
        rating_services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        rating_services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('40'),
        )
        rating_services.create_rating(
            self.alice,
            self.great,
            self.story,
            self.range_system,
            Decimal('90'),
        )
        rating_services.create_rating(
            self.alice,
            self.cafe_item,
            self.cafe_category,
            self.range_system,
            Decimal('50'),
        )

    def test_global_top_items_and_subject_filter(self):
        rows = services.global_top_items()
        self.assertEqual(
            [row['item'].name for row in rows],
            ['Great Film', 'Jaws 1993', 'Good Cafe'],
        )
        self.assertEqual(rows[1]['score'], Decimal('0.6'))
        self.assertEqual(rows[1]['rating_count'], 2)
        movie_rows = services.global_top_items(subject=self.movie)
        self.assertEqual(
            [row['item'].name for row in movie_rows],
            ['Great Film', 'Jaws 1993'],
        )
        self.assertTrue(
            all(row['item'].subject.slug == 'movie' for row in movie_rows)
        )

    def test_user_top_items_use_that_users_scores(self):
        alice_rows = services.user_top_items(self.alice)
        self.assertEqual(
            [row['item'].name for row in alice_rows],
            ['Great Film', 'Jaws 1993', 'Good Cafe'],
        )
        bob_rows = services.user_top_items(self.bob)
        self.assertEqual([row['item'].name for row in bob_rows], ['Jaws 1993'])
        self.assertEqual(bob_rows[0]['score'], Decimal('0.4'))
        self.assertEqual(services.user_top_items(self.admin), [])

    def test_user_top_lists_by_subject(self):
        rows = services.user_top_lists_by_subject(self.alice)
        self.assertEqual([row['subject'].slug for row in rows], ['cafe', 'movie'])
        self.assertEqual([row['items'][0]['item'].name for row in rows], ['Good Cafe', 'Great Film'])
        rows = services.user_top_lists_by_subject(self.alice, max_subjects=1)
        self.assertEqual([row['subject'].slug for row in rows], ['cafe'])

    def test_users_with_ratings(self):
        users = list(services.users_with_ratings())
        self.assertEqual({user.username for user in users}, {'alice', 'bob'})
        self.assertEqual(users[0].username, 'alice')
        self.assertEqual(users[0].active_rating_count, 3)
        self.assertEqual(users[1].username, 'bob')
        self.assertEqual(users[1].active_rating_count, 1)
