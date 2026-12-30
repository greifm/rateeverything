from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from ratings import services
from ratings.models import (
    MAX_BANDS_PER_VERSION,
    AuditEvent,
    Category,
    CategorySelection,
    Item,
    PrimaryCategory,
    Rating,
    RatingSystem,
)

from .base import AppTestCase


SAME_BANDS = [
    {'lower': 0, 'upper': 50, 'description': 'Weak'},
    {'lower': 50, 'upper': 100, 'description': 'Strong'},
]


class RatingSystemVersionTests(AppTestCase):
    def edit(self, bands, name=None, kind='ranges', description=''):
        return services.update_rating_system(
            self.alice,
            self.range_system,
            name or self.range_system.name,
            kind,
            description,
            bands,
        )

    def test_too_many_ranges_are_rejected(self):
        bands = [
            {
                'lower': index,
                'upper': index + 1,
                'description': f'Range {index}',
            }
            for index in range(MAX_BANDS_PER_VERSION + 1)
        ]
        with self.assertRaises(ValidationError):
            services.create_rating_system(
                self.alice,
                'Too many ranges',
                MAX_BANDS_PER_VERSION + 1,
                'ranges',
                '',
                bands,
            )

    def test_no_change_creates_no_version(self):
        self.edit(SAME_BANDS)
        self.assertEqual(self.range_system.versions.count(), 1)
        self.assertEqual(self.range_system.current_version.label, 'v1.0')

    def test_small_description_change_is_minor(self):
        self.edit(
            [
                {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ]
        )
        self.range_system.refresh_from_db()
        self.assertEqual(self.range_system.current_version.label, 'v1.1')
        self.assertEqual(self.range_system.versions.count(), 2)
        old = self.range_system.versions.get(major=1, minor=0)
        self.assertEqual(old.bands.order_by('lower').first().description, 'Weak')

    def test_large_description_change_is_major(self):
        self.edit(
            [
                {
                    'lower': 0,
                    'upper': 50,
                    'description': 'A completely different long description',
                },
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ]
        )
        self.assertEqual(self.range_system.current_version.label, 'v2.0')

    def test_range_change_is_major(self):
        self.edit(
            [
                {'lower': 0, 'upper': 40, 'description': 'Weak'},
                {'lower': 40, 'upper': 100, 'description': 'Strong'},
            ]
        )
        self.assertEqual(self.range_system.current_version.label, 'v2.0')

    def test_major_resets_minor_and_minor_increments(self):
        self.edit(
            [
                {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ]
        )
        self.edit(
            [
                {'lower': 0, 'upper': 50, 'description': 'Weeak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ]
        )
        self.assertEqual(self.range_system.current_version.label, 'v1.2')
        self.edit(
            [
                {'lower': 0, 'upper': 60, 'description': 'Weeak'},
                {'lower': 60, 'upper': 100, 'description': 'Strong'},
            ]
        )
        self.assertEqual(self.range_system.current_version.label, 'v2.0')

    def test_name_change_without_structure_does_not_version(self):
        self.edit(SAME_BANDS, name='Renamed scale')
        self.range_system.refresh_from_db()
        self.assertEqual(self.range_system.name, 'Renamed scale')
        self.assertEqual(self.range_system.versions.count(), 1)

    def test_description_only_system_versions(self):
        system = services.create_rating_system(
            self.alice, 'Five', 5, 'description', 'A short description', []
        )
        self.assertEqual(system.current_version.kind, 'description')
        self.assertEqual(system.current_version.label, 'v1.0')
        services.update_rating_system(
            self.alice, system, 'Five', 'description', 'A shor description', []
        )
        self.assertEqual(system.current_version.label, 'v1.1')
        services.update_rating_system(
            self.alice,
            system,
            'Five',
            'description',
            'Completely rewritten meaning of the whole scale',
            [],
        )
        self.assertEqual(system.current_version.label, 'v2.0')

    def test_levenshtein_threshold_values(self):
        self.assertEqual(services.levenshtein('x', 'z' * 15), 15)
        self.assertEqual(services.levenshtein('x', 'z' * 16), 16)

    def test_invalid_structures_rejected(self):
        cases = [
            [
                {'lower': 0, 'upper': 50, 'description': 'a'},
                {'lower': 60, 'upper': 100, 'description': 'b'},
            ],
            [
                {'lower': 10, 'upper': 50, 'description': 'a'},
                {'lower': 50, 'upper': 100, 'description': 'b'},
            ],
            [
                {'lower': 0, 'upper': 50, 'description': 'a'},
                {'lower': 50, 'upper': 90, 'description': 'b'},
            ],
            [
                {'lower': 0, 'upper': 60, 'description': 'a'},
                {'lower': 50, 'upper': 100, 'description': 'b'},
            ],
            [
                {'lower': 0, 'upper': 50, 'description': ''},
                {'lower': 50, 'upper': 100, 'description': 'b'},
            ],
            [],
        ]
        for bands in cases:
            with self.subTest(bands=bands):
                with self.assertRaises(ValidationError):
                    services.create_rating_system(
                        self.alice, 'Bad system', 100, 'ranges', '', bands
                    )

    def test_any_positive_integer_maximum_allowed(self):
        system = services.create_rating_system(
            self.alice,
            'Seven',
            7,
            'ranges',
            '',
            [
                {'lower': 0, 'upper': 3, 'description': 'Low'},
                {'lower': 3, 'upper': 7, 'description': 'High'},
            ],
        )
        self.assertEqual(system.max_value, 7)
        with self.assertRaises(ValidationError):
            services.create_rating_system(
                self.alice, 'Zero', 0, 'description', 'description', []
            )
        with self.assertRaises(ValidationError):
            services.create_rating_system(
                self.alice, 'Decimal', 5.5, 'description', 'description', []
            )


class OwnershipAndCopyTests(AppTestCase):
    def test_only_creator_can_modify_category(self):
        with self.assertRaises(PermissionDenied):
            services.update_category(self.bob, self.story, 'Hacked', 1, '')
        with self.assertRaises(PermissionDenied):
            services.soft_delete_category(self.bob, self.story)

    def test_only_owner_can_modify_rating_system(self):
        with self.assertRaises(PermissionDenied):
            services.update_rating_system(
                self.bob, self.range_system, 'Hacked', 'ranges', '', SAME_BANDS
            )
        with self.assertRaises(PermissionDenied):
            services.soft_delete_rating_system(self.bob, self.range_system)

    def test_only_creator_can_modify_item(self):
        with self.assertRaises(PermissionDenied):
            services.update_item(
                self.bob,
                self.jaws,
                'Hacked',
                'https://example.com/hacked',
            )
        with self.assertRaises(PermissionDenied):
            services.soft_delete_item(self.bob, self.jaws)

    def test_copy_category_attribution_and_ownership(self):
        copied = services.copy_category(self.bob, self.story)
        self.assertEqual(copied.created_by, self.bob)
        self.assertEqual(copied.copied_from_username, 'alice')
        self.assertEqual(copied.weight, 2)
        self.assertEqual(copied.subject, self.movie)
        with self.assertRaises(PermissionDenied):
            services.update_category(self.alice, copied, 'Not yours', 1, '')

    def test_copy_system_clones_versions_and_attribution(self):
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            [
                {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ],
        )
        copied = services.copy_rating_system(self.bob, self.range_system)
        self.assertEqual(copied.owner, self.bob)
        self.assertEqual(copied.copied_from_username, 'alice')
        self.assertEqual(copied.max_value, self.range_system.max_value)
        self.assertEqual(copied.versions.count(), 2)
        self.assertEqual(copied.current_version.label, 'v1.1')
        with self.assertRaises(PermissionDenied):
            services.update_rating_system(
                self.alice, copied, 'Hacked', 'ranges', '', SAME_BANDS
            )

    def test_soft_deleting_system_copies_for_users_with_active_ratings(self):
        alice_rating = services.create_rating(
            self.alice, self.jaws, self.story, self.range_system, Decimal('80')
        )
        bob_rating = services.create_rating(
            self.bob, self.jaws, self.story, self.range_system, Decimal('60')
        )
        bob_other = services.create_rating(
            self.bob, self.jaws, self.acting, self.range_system, Decimal('70')
        )
        services.soft_delete_rating_system(self.alice, self.range_system)
        self.range_system.refresh_from_db()
        self.assertTrue(self.range_system.is_deleted)
        for rating in (alice_rating, bob_rating, bob_other):
            rating.refresh_from_db()
        self.assertFalse(alice_rating.rating_system.is_deleted)
        self.assertEqual(alice_rating.rating_system.owner, self.alice)
        self.assertEqual(alice_rating.rating_system.copied_from_username, '')
        self.assertEqual(bob_rating.rating_system.owner, self.bob)
        self.assertEqual(bob_rating.rating_system.copied_from_username, 'alice')
        self.assertEqual(
            bob_rating.rating_system_id, bob_other.rating_system_id
        )
        self.assertNotEqual(
            alice_rating.rating_system_id, bob_rating.rating_system_id
        )
        self.assertEqual(alice_rating.rating_system.versions.count(), 1)
        self.assertEqual(bob_rating.rating_system.versions.count(), 1)

    def test_soft_deleting_system_without_ratings_makes_no_copies(self):
        services.soft_delete_rating_system(self.alice, self.range_system)
        self.assertEqual(
            RatingSystem.objects.filter(is_deleted=False).count(), 0
        )

    def test_system_soft_delete_remaps_frozen_versions(self):
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            [
                {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ],
        )
        v10 = self.range_system.versions.get(major=1, minor=0)
        frozen = services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
            frozen_version=v10,
        )
        services.soft_delete_rating_system(self.alice, self.range_system)
        frozen.refresh_from_db()
        self.assertEqual(frozen.rating_system.owner, self.bob)
        self.assertTrue(frozen.is_frozen)
        self.assertEqual(frozen.used_version.label, 'v1.0')
        self.assertEqual(
            frozen.used_version.rating_system_id, frozen.rating_system_id
        )
        self.assertEqual(frozen.rating_system.versions.count(), 2)
        self.assertEqual(frozen.rating_system.copied_from_username, 'alice')


class SummaryTests(AppTestCase):
    def rate(self, user, category, score, system=None):
        return services.create_rating(
            user,
            self.jaws,
            category,
            system or self.range_system,
            Decimal(str(score)),
        )

    def test_primary_category_overrides_weighted_summary(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        self.rate(self.alice, self.story, '80')
        self.rate(self.alice, self.acting, '60')
        summary = services.item_summary(self.jaws)
        self.assertEqual(summary['user_overalls'][self.alice], Decimal('0.8'))
        self.assertEqual(summary['overall'], Decimal('0.8'))

    def test_no_primary_uses_weighted_summary_of_all_categories(self):
        self.rate(self.alice, self.story, '80')
        self.rate(self.alice, self.acting, '60')
        summary = services.item_summary(self.jaws)
        expected = (Decimal('2') * Decimal('0.8') + Decimal('1') * Decimal('0.6')) / Decimal('3')
        self.assertAlmostEqual(float(summary['overall']), float(expected), places=10)
        self.assertEqual(summary['rating_count'], 2)

    def test_primary_selected_but_not_rated_excludes_primary(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        self.rate(self.alice, self.acting, '60')
        summary = services.item_summary(self.jaws)
        self.assertAlmostEqual(
            float(summary['user_overalls'][self.alice]), 0.6, places=10
        )

    def test_primary_category_is_per_user(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        services.set_primary_category(self.bob, self.movie, self.acting)
        self.rate(self.alice, self.story, '80')
        self.rate(self.alice, self.acting, '20')
        self.rate(self.bob, self.story, '40')
        self.rate(self.bob, self.acting, '70')
        summary = services.item_summary(self.jaws)
        self.assertEqual(summary['user_overalls'][self.alice], Decimal('0.8'))
        self.assertEqual(summary['user_overalls'][self.bob], Decimal('0.7'))
        self.assertAlmostEqual(float(summary['overall']), 0.75, places=10)

    def test_cross_user_overall_normalises_different_scales(self):
        system10 = services.create_rating_system(
            self.bob, 'Ten', 10, 'description', 'Ten scale', []
        )
        self.rate(self.alice, self.story, '50')
        self.rate(self.bob, self.story, '8', system=system10)
        summary = services.item_summary(self.jaws)
        self.assertAlmostEqual(float(summary['overall']), 0.65, places=10)
        self.assertAlmostEqual(
            float(summary['category_summaries'][self.story.pk]['average']),
            0.65,
            places=10,
        )

    def test_weighted_summary_uses_category_weights(self):
        self.rate(self.alice, self.story, '80')
        self.rate(self.alice, self.acting, '60')
        services.update_category(self.alice, self.acting, 'Acting', 3, '')
        summary = services.item_summary(self.jaws)
        expected = (Decimal('2') * Decimal('0.8') + Decimal('3') * Decimal('0.6')) / Decimal('5')
        self.assertAlmostEqual(float(summary['overall']), float(expected), places=10)

    def test_soft_deleted_rating_excluded(self):
        story_rating = self.rate(self.alice, self.story, '80')
        self.rate(self.alice, self.acting, '60')
        services.soft_delete_rating(self.alice, story_rating)
        summary = services.item_summary(self.jaws)
        self.assertEqual(summary['rating_count'], 1)
        self.assertAlmostEqual(float(summary['overall']), 0.6, places=10)
        self.assertNotIn(self.story.pk, summary['category_summaries'])

    def test_soft_deleted_category_excluded(self):
        self.rate(self.alice, self.story, '80')
        self.rate(self.alice, self.acting, '60')
        services.soft_delete_category(self.alice, self.acting)
        summary = services.item_summary(self.jaws)
        self.assertEqual(summary['rating_count'], 1)
        self.assertEqual(summary['overall'], Decimal('0.8'))
        self.assertNotIn(self.acting.pk, summary['category_summaries'])

    def test_soft_deleted_system_still_counts_after_automatic_copy(self):
        self.rate(self.alice, self.story, '80')
        services.soft_delete_rating_system(self.alice, self.range_system)
        summary = services.item_summary(self.jaws)
        self.assertEqual(summary['rating_count'], 1)
        self.assertEqual(summary['overall'], Decimal('0.8'))


class PrimaryCategoryTests(AppTestCase):
    def test_primary_is_per_user_and_changeable(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        services.set_primary_category(self.bob, self.movie, self.acting)
        self.assertEqual(
            services.get_primary_category(self.alice, self.movie), self.story
        )
        self.assertEqual(
            services.get_primary_category(self.bob, self.movie), self.acting
        )
        services.set_primary_category(self.alice, self.movie, self.acting)
        self.assertEqual(
            services.get_primary_category(self.bob, self.movie), self.acting
        )
        self.assertEqual(
            PrimaryCategory.objects.filter(
                user=self.alice, subject=self.movie, is_deleted=False
            ).count(),
            1,
        )

    def test_clearing_primary_category(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        services.set_primary_category(self.alice, self.movie, None)
        self.assertIsNone(services.get_primary_category(self.alice, self.movie))

    def test_primary_category_must_match_subject(self):
        with self.assertRaises(ValidationError):
            services.set_primary_category(self.alice, self.cafe, self.story)

    def test_deleted_primary_category_falls_back(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        services.soft_delete_category(self.alice, self.story)
        self.assertIsNone(services.get_primary_category(self.alice, self.movie))

    def test_primary_changes_are_public_history(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        services.set_primary_category(self.alice, self.movie, self.acting)
        events = [
            event
            for event in services.public_user_events(self.alice)
            if event.entity_type == 'primary_category'
        ]
        self.assertEqual(len(events), 2)
        self.assertEqual(
            PrimaryCategory.objects.filter(
                user=self.alice, subject=self.movie
            ).count(),
            2,
        )


class RatingTests(AppTestCase):
    def test_one_current_score_with_edit_history(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('73.45'),
        )
        with self.assertRaises(ValidationError):
            services.create_rating(
                self.alice,
                self.jaws,
                self.story,
                self.range_system,
                Decimal('50'),
            )
        services.update_rating(
            self.alice, rating, self.range_system, Decimal('88.00')
        )
        rating.refresh_from_db()
        self.assertEqual(rating.score, Decimal('88.00'))
        self.assertEqual(
            Rating.objects.filter(
                user=self.alice,
                item=self.jaws,
                category=self.story,
                is_deleted=False,
            ).count(),
            1,
        )
        events = [
            event
            for event in services.public_user_events(self.alice)
            if event.entity_type == 'rating' and event.entity_id == rating.pk
        ]
        self.assertEqual(len(events), 2)
        self.assertEqual({event.action for event in events}, {'create', 'update'})

    def test_soft_delete_allows_replacement_and_hides_old_events(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        services.soft_delete_rating(self.alice, rating)
        replacement = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        self.assertNotEqual(replacement.pk, rating.pk)
        visible = services.public_item_events(self.jaws)
        self.assertFalse(
            any(
                event.entity_type == 'rating' and event.rating_id == rating.pk
                for event in visible
            )
        )
        self.assertTrue(
            any(
                event.entity_type == 'rating'
                and event.rating_id == replacement.pk
                for event in visible
            )
        )

    def test_score_validation_and_limits(self):
        for bad in (Decimal('-0.01'), Decimal('100.01'), Decimal('1.234')):
            with self.subTest(score=bad):
                with self.assertRaises(ValidationError):
                    services.create_rating(
                        self.alice,
                        self.jaws,
                        self.story,
                        self.range_system,
                        bad,
                    )
        low = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('0'),
        )
        high = services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('100'),
        )
        low.refresh_from_db()
        high.refresh_from_db()
        self.assertEqual(low.score, Decimal('0.00'))
        self.assertEqual(high.score, Decimal('100.00'))

    def test_frozen_version_does_not_follow_updates_and_latest_does(self):
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            [
                {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ],
        )
        v10 = self.range_system.versions.get(major=1, minor=0)
        frozen = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
            frozen_version=v10,
        )
        latest = services.create_rating(
            self.bob,
            self.jaws,
            self.acting,
            self.range_system,
            Decimal('60'),
        )
        self.assertEqual(frozen.used_version, v10)
        self.assertTrue(frozen.is_frozen)
        self.assertEqual(latest.used_version.label, 'v1.1')
        self.assertFalse(latest.is_frozen)
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            [
                {'lower': 0, 'upper': 50, 'description': 'Weeak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ],
        )
        frozen.refresh_from_db()
        latest.refresh_from_db()
        self.assertEqual(frozen.used_version.label, 'v1.0')
        self.assertEqual(latest.used_version.label, 'v1.2')

    def test_frozen_version_must_belong_to_the_system(self):
        other = services.create_rating_system(
            self.alice, 'Other', 10, 'description', 'Other scale', []
        )
        with self.assertRaises(ValidationError):
            services.create_rating(
                self.alice,
                self.jaws,
                self.story,
                self.range_system,
                Decimal('70'),
                frozen_version=other.current_version,
            )

    def test_only_owner_can_update_or_delete_rating(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        with self.assertRaises(PermissionDenied):
            services.update_rating(
                self.bob, rating, self.range_system, Decimal('80')
            )
        with self.assertRaises(PermissionDenied):
            services.soft_delete_rating(self.bob, rating)

    def test_last_used_system_default_and_fallback(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        self.assertEqual(
            services.last_used_system_for(self.alice, self.story),
            self.range_system,
        )
        self.assertEqual(
            services.last_used_system_for(self.alice, self.acting),
            self.range_system,
        )
        bob_system = services.create_rating_system(
            self.bob, 'Bob scale', 5, 'description', 'Bob scale', []
        )
        self.assertEqual(
            services.last_used_system_for(self.bob, self.acting),
            bob_system,
        )
        self.assertEqual(
            services.last_used_system_for(self.admin, self.story),
            self.range_system,
        )

    def test_last_used_system_is_chosen_per_category(self):
        other_item = services.create_item(
            self.alice,
            self.movie,
            'Jaws 2',
            'https://example.com/jaws2',
        )
        acting_system = services.create_rating_system(
            self.alice, 'Acting scale', 5, 'description', 'Acting scale', []
        )
        newer_story_system = services.create_rating_system(
            self.alice, 'Story stars', 5, 'description', 'Story stars', []
        )
        older_story_rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        newer_story_rating = services.create_rating(
            self.alice,
            other_item,
            self.story,
            newer_story_system,
            Decimal('4'),
        )
        acting_rating = services.create_rating(
            self.alice,
            self.jaws,
            self.acting,
            acting_system,
            Decimal('4'),
        )
        now = timezone.now()
        Rating.objects.filter(pk=older_story_rating.pk).update(
            updated_at=now - timedelta(hours=2)
        )
        Rating.objects.filter(pk=newer_story_rating.pk).update(
            updated_at=now - timedelta(hours=1)
        )
        Rating.objects.filter(pk=acting_rating.pk).update(updated_at=now)
        self.assertEqual(
            services.last_used_system_for(self.alice, self.story),
            newer_story_system,
        )
        self.assertEqual(
            services.last_used_system_for(self.alice, self.acting),
            acting_system,
        )
        unused_category = services.create_category(
            self.alice, self.movie, 'Unused'
        )
        self.assertEqual(
            services.last_used_system_for(self.alice, unused_category),
            acting_system,
        )


class HistoryTests(AppTestCase):
    def test_external_url_never_enters_history(self):
        hidden_url = 'https://secret.example.invalid/hidden-reference'
        services.update_item(
            self.alice, self.jaws, 'Jaws 1993', hidden_url
        )
        events = AuditEvent.objects.filter(item=self.jaws)
        text = ' '.join(f'{event.summary} {event.details}' for event in events)
        self.assertNotIn('secret.example.invalid', text)

    def test_soft_deleted_item_hides_history_until_restore(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        self.assertTrue(services.public_item_events(self.jaws))
        services.soft_delete_item(self.alice, self.jaws)
        self.assertEqual(services.public_item_events(self.jaws), [])
        with self.assertRaises(PermissionDenied):
            services.restore_item(self.bob, self.jaws)
        services.restore_item(self.admin, self.jaws)
        self.jaws.refresh_from_db()
        self.assertFalse(self.jaws.is_deleted)
        visible = services.public_item_events(self.jaws)
        self.assertTrue(visible)
        self.assertFalse(
            any(event.action in {'delete', 'restore'} for event in visible)
        )

    def test_soft_deleted_category_hides_rating_events(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        self.assertTrue(
            any(
                event.entity_type == 'rating'
                for event in services.public_item_events(self.jaws)
            )
        )
        services.soft_delete_category(self.alice, self.story)
        self.assertFalse(
            any(
                event.entity_type == 'rating'
                for event in services.public_item_events(self.jaws)
            )
        )

    def test_soft_deleted_rating_events_hidden(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        services.soft_delete_rating(self.alice, rating)
        self.assertFalse(
            any(
                event.entity_type == 'rating' and event.rating_id == rating.pk
                for event in services.public_item_events(self.jaws)
            )
        )


class CategorySelectionTests(AppTestCase):
    def test_creator_auto_accepts_created_category(self):
        self.assertIn(
            self.story.pk,
            services.accepted_category_ids(self.alice, self.movie),
        )
        self.assertNotIn(
            self.story.pk,
            services.accepted_category_ids(self.bob, self.movie),
        )
        self.assertEqual(
            set(services.accepted_categories_for(self.alice, self.movie)),
            {self.story, self.acting},
        )
        self.assertEqual(
            list(services.accepted_categories_for(self.bob, self.movie)), []
        )

    def test_anonymous_sees_all_categories(self):
        self.assertEqual(
            services.accepted_category_ids(AnonymousUser(), self.movie),
            {self.story.pk, self.acting.pk},
        )
        self.assertEqual(
            set(services.accepted_categories_for(AnonymousUser(), self.movie)),
            {self.story, self.acting},
        )

    def test_copy_auto_accepts_for_copier(self):
        copied = services.copy_category(self.bob, self.story)
        self.assertIn(
            copied.pk, services.accepted_category_ids(self.bob, self.movie)
        )
        self.assertNotIn(
            self.story.pk, services.accepted_category_ids(self.bob, self.movie)
        )
        self.assertNotIn(
            copied.pk, services.accepted_category_ids(self.alice, self.movie)
        )

    def test_toggle_acceptance_history_and_reselect(self):
        self.assertTrue(services.toggle_accepted_category(self.bob, self.story))
        self.assertIn(
            self.story.pk, services.accepted_category_ids(self.bob, self.movie)
        )
        self.assertFalse(services.toggle_accepted_category(self.bob, self.story))
        self.assertNotIn(
            self.story.pk, services.accepted_category_ids(self.bob, self.movie)
        )
        events = [
            event
            for event in services.public_user_events(self.bob)
            if event.entity_type == 'category_selection'
        ]
        self.assertEqual(len(events), 2)
        self.assertTrue(services.toggle_accepted_category(self.bob, self.story))
        self.assertEqual(
            CategorySelection.objects.filter(
                user=self.bob, category=self.story, is_deleted=False
            ).count(),
            1,
        )
        self.assertEqual(
            CategorySelection.objects.filter(
                user=self.bob, category=self.story
            ).count(),
            2,
        )

    def test_accept_deleted_category_rejected(self):
        services.soft_delete_category(self.alice, self.story)
        with self.assertRaises(ValidationError):
            services.accept_category(self.bob, self.story)

    def test_removing_accepted_category_clears_primary(self):
        services.accept_category(self.bob, self.story)
        services.set_primary_category(self.bob, self.movie, self.story)
        services.remove_accepted_category(self.bob, self.story)
        self.assertIsNone(services.get_primary_category(self.bob, self.movie))

    def test_soft_deleted_category_not_in_accepted_list(self):
        services.accept_category(self.bob, self.story)
        services.soft_delete_category(self.alice, self.story)
        self.assertNotIn(
            self.story.pk, services.accepted_category_ids(self.bob, self.movie)
        )
        accepted = list(
            services.accepted_categories_for(self.bob, self.movie)
        )
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0].name, 'Story')
        self.assertNotEqual(accepted[0].pk, self.story.pk)
        self.assertEqual(accepted[0].created_by, self.bob)
        self.assertEqual(accepted[0].copied_from_username, 'alice')


class ItemOrderingTests(AppTestCase):
    def set_item_times(self, item, when):
        Item.objects.filter(pk=item.pk).update(
            created_at=when, updated_at=when
        )
        item.refresh_from_db()

    def set_rating_time(self, rating, when):
        Rating.objects.filter(pk=rating.pk).update(updated_at=when)

    def test_creation_and_rating_activity_order_items(self):
        now = timezone.now()
        self.set_item_times(self.jaws, now - timedelta(hours=10))
        older = services.create_item(
            self.bob, self.movie, 'Older Film', 'https://example.com/older'
        )
        newer = services.create_item(
            self.bob, self.movie, 'Newer Film', 'https://example.com/newer'
        )
        self.set_item_times(older, now - timedelta(hours=5))
        self.set_item_times(newer, now - timedelta(hours=3))
        self.assertEqual(
            [
                item.pk
                for item in services.items_by_recent_interaction(
                    [self.jaws, older, newer]
                )
            ],
            [newer.pk, older.pk, self.jaws.pk],
        )
        rating = services.create_rating(
            self.alice,
            older,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        self.set_rating_time(rating, now - timedelta(hours=1))
        self.assertEqual(
            [
                item.pk
                for item in services.items_by_recent_interaction(
                    [self.jaws, older, newer]
                )
            ],
            [older.pk, newer.pk, self.jaws.pk],
        )

    def test_soft_deleted_rating_no_longer_counts(self):
        now = timezone.now()
        self.set_item_times(self.jaws, now - timedelta(hours=10))
        older = services.create_item(
            self.bob, self.movie, 'Older Film', 'https://example.com/older'
        )
        newer = services.create_item(
            self.bob, self.movie, 'Newer Film', 'https://example.com/newer'
        )
        self.set_item_times(older, now - timedelta(hours=5))
        self.set_item_times(newer, now - timedelta(hours=3))
        rating = services.create_rating(
            self.alice,
            older,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        self.set_rating_time(rating, now - timedelta(hours=1))
        self.assertEqual(
            services.items_by_recent_interaction(
                [self.jaws, older, newer]
            )[0].pk,
            older.pk,
        )
        services.soft_delete_rating(self.alice, rating)
        self.assertEqual(
            [
                item.pk
                for item in services.items_by_recent_interaction(
                    [self.jaws, older, newer]
                )
            ],
            [newer.pk, older.pk, self.jaws.pk],
        )

    def test_item_edit_moves_item_up(self):
        now = timezone.now()
        self.set_item_times(self.jaws, now - timedelta(hours=10))
        other = services.create_item(
            self.bob, self.movie, 'Other Film', 'https://example.com/other'
        )
        self.set_item_times(other, now - timedelta(hours=3))
        Item.objects.filter(pk=self.jaws.pk).update(updated_at=now)
        self.jaws.refresh_from_db()
        self.assertEqual(
            [
                item.pk
                for item in services.items_by_recent_interaction(
                    [self.jaws, other]
                )
            ],
            [self.jaws.pk, other.pk],
        )


class EngagementTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.great = services.create_item(
            self.bob, self.movie, 'Great Film', 'https://example.com/great'
        )
        self.cafe_category = services.create_category(
            self.alice, self.cafe, 'Coffee', weight=1
        )
        self.cafe_item = services.create_item(
            self.alice, self.cafe, 'Good Cafe', 'https://example.com/cafe'
        )
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('40'),
        )
        services.create_rating(
            self.alice,
            self.great,
            self.story,
            self.range_system,
            Decimal('90'),
        )
        services.create_rating(
            self.alice,
            self.cafe_item,
            self.cafe_category,
            self.range_system,
            Decimal('50'),
        )

    def test_item_engagement_rows(self):
        rows = services.item_engagement_rows()
        self.assertEqual(rows[0]['item'].name, 'Jaws 1993')
        self.assertEqual(rows[0]['rating_count'], 2)
        self.assertEqual(
            {row['item'].name: row['rating_count'] for row in rows},
            {'Jaws 1993': 2, 'Great Film': 1, 'Good Cafe': 1},
        )
        movie_rows = services.item_engagement_rows(subject=self.movie)
        self.assertEqual(
            {row['item'].name for row in movie_rows},
            {'Jaws 1993', 'Great Film'},
        )
        self.assertEqual(movie_rows[0]['item'].name, 'Jaws 1993')

    def test_item_engagement_excludes_soft_deleted_ratings(self):
        rating = services.create_rating(
            self.bob,
            self.great,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        services.soft_delete_rating(self.bob, rating)
        rows = services.item_engagement_rows()
        great = next(
            row for row in rows if row['item'].pk == self.great.pk
        )
        self.assertEqual(great['rating_count'], 1)

    def test_subject_engagement_rows(self):
        rows = services.subject_engagement_rows()
        self.assertEqual([subject.slug for subject in rows], ['movie', 'cafe'])
        self.assertEqual(rows[0].active_rating_count, 3)
        self.assertEqual(rows[0].active_item_count, 2)
        self.assertEqual(rows[1].active_rating_count, 1)


class IncompleteItemTests(AppTestCase):
    def test_format_incomplete_item_name(self):
        self.assertEqual(
            services.format_incomplete_item_name(
                'runyeh coffee', 'heathridge'
            ),
            'Runyeh Coffee, Heathridge',
        )
        self.assertEqual(
            services.format_incomplete_item_name(
                'RUNYEH COFFEE', 'HEATHRIDGE'
            ),
            'Runyeh Coffee, Heathridge',
        )
        self.assertEqual(
            services.format_incomplete_item_name('KFC', 'perth'),
            'KFC, Perth',
        )
        self.assertEqual(
            services.format_incomplete_item_name('Runyeh', 'heathridge'),
            'Runyeh, Heathridge',
        )
        self.assertEqual(
            services.format_incomplete_item_name('Lisa Cafe', 'Brunswick'),
            'Lisa Cafe, Brunswick',
        )
        self.assertEqual(
            services.format_incomplete_item_name('runyeh coffee', ''),
            'Runyeh Coffee',
        )

    def test_create_incomplete_item_flags_and_history(self):
        item = services.create_incomplete_item(
            self.alice, self.cafe, 'runyeh coffee', 'heathridge'
        )
        self.assertEqual(item.name, 'Runyeh Coffee, Heathridge')
        self.assertTrue(item.is_incomplete)
        self.assertEqual(item.external_url, '')
        self.assertEqual(item.external_id, '')
        self.assertEqual(item.created_by, self.alice)
        events = [
            event
            for event in services.public_item_events(item)
            if event.action == 'create'
        ]
        self.assertEqual(len(events), 1)
        self.assertIn('(incomplete)', events[0].summary)
        with self.assertRaises(ValidationError):
            services.create_incomplete_item(
                self.bob, self.cafe, 'RUNYEH COFFEE', 'heathridge'
            )


class ItemImageValidationTests(AppTestCase):
    def test_item_selection_token_is_bound_to_subject(self):
        token = services.sign_item_result(
            self.movie,
            'https://www.themoviedb.org/movie/123',
            '123',
            'https://image.tmdb.org/t/p/w185/poster.jpg',
            '0.59',
        )
        verified = services.verify_item_result(token, self.movie)
        self.assertEqual(verified['external_id'], '123')
        self.assertEqual(verified['external_rating'], '0.59')
        with self.assertRaises(ValidationError):
            services.verify_item_result(token, self.cafe)

    def test_item_selection_token_rejects_tampering(self):
        with self.assertRaises(ValidationError):
            services.verify_item_result('not-a-valid-token', self.movie)

    def test_image_url_must_be_allowed_https_host(self):
        for url in (
            'http://image.tmdb.org/t/p/w185/poster.jpg',
            'https://evil.example/poster.jpg',
            'https://user:pass@image.tmdb.org/poster.jpg',
            'https://image.tmdb.org:8443/poster.jpg',
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValidationError):
                    services.create_item(
                        self.alice,
                        self.movie,
                        f'Bad poster {url}',
                        'https://example.com/bad-poster',
                        main_image_url=url,
                    )

    def test_image_url_accepts_tmdb_host(self):
        item = services.create_item(
            self.alice,
            self.movie,
            'Good Poster',
            'https://example.com/good-poster',
            main_image_url='https://image.tmdb.org/t/p/w185/poster.jpg',
        )
        self.assertEqual(
            item.main_image_url,
            'https://image.tmdb.org/t/p/w185/poster.jpg',
        )

    def test_image_hosts_are_declared_per_provider(self):
        with self.assertRaises(ValidationError):
            services.create_item(
                self.alice,
                self.cafe,
                'Cafe With Movie Poster',
                'https://example.com/cafe-image',
                main_image_url='https://image.tmdb.org/t/p/w185/poster.jpg',
            )

    def test_provider_reference_must_match_provider_rules(self):
        with self.assertRaises(ValidationError):
            services.create_item(
                self.alice,
                self.movie,
                'Wrong Domain Film',
                'https://example.com/movie/550',
                '550',
            )
        with self.assertRaises(ValidationError):
            services.create_item(
                self.alice,
                self.movie,
                'Wrong Id Film',
                'https://www.themoviedb.org/movie/550',
                'not-a-number',
            )

    def test_update_item_validates_provider_reference(self):
        item = services.create_item(
            self.alice,
            self.movie,
            'Good Reference Film',
            'https://www.themoviedb.org/movie/550',
            '550',
        )
        with self.assertRaises(ValidationError):
            services.update_item(
                self.alice,
                item,
                'Good Reference Film',
                'https://example.com/movie/550',
                '550',
            )

    def test_create_item_saves_external_rating(self):
        item = services.create_item(
            self.alice,
            self.movie,
            'Rated Film',
            'https://www.themoviedb.org/movie/550',
            '550',
            external_rating='0.59',
        )
        self.assertEqual(item.external_rating, Decimal('0.59'))

    def test_create_item_rejects_out_of_range_external_rating(self):
        with self.assertRaises(ValidationError):
            services.create_item(
                self.alice,
                self.movie,
                'Badly Rated Film',
                'https://www.themoviedb.org/movie/550',
                '550',
                external_rating='1.01',
            )

    def test_provider_without_external_rating_stores_null(self):
        item = services.create_item(
            self.alice,
            self.cafe,
            'Cafe With Unsupported Rating',
            'https://www.openstreetmap.org/node/123',
            'node/123',
            external_rating='0.50',
        )
        self.assertIsNone(item.external_rating)


class CategoryDeletionCopyTests(AppTestCase):
    def test_delete_category_copies_for_other_users_and_relinks(self):
        services.accept_category(self.bob, self.story)
        rating = services.create_rating(
            self.bob, self.jaws, self.story, self.range_system, Decimal('70')
        )
        services.set_primary_category(self.bob, self.movie, self.story)
        services.soft_delete_category(self.alice, self.story)
        self.story.refresh_from_db()
        self.assertTrue(self.story.is_deleted)
        copy = Category.objects.get(
            subject=self.movie,
            name='Story',
            created_by=self.bob,
            is_deleted=False,
        )
        self.assertEqual(copy.copied_from_username, 'alice')
        self.assertNotEqual(copy.pk, self.story.pk)
        rating.refresh_from_db()
        self.assertEqual(rating.category_id, copy.pk)
        self.assertIn(
            copy.pk, services.accepted_category_ids(self.bob, self.movie)
        )
        self.assertEqual(
            services.get_primary_category(self.bob, self.movie), copy
        )
        self.assertFalse(
            Category.objects.filter(
                created_by=self.alice,
                name='Story',
                copied_from=self.story,
                is_deleted=False,
            ).exists()
        )
        rating_events = [
            event
            for event in services.public_user_events(self.bob)
            if event.entity_type == 'rating'
        ]
        self.assertTrue(any(event.category_id == copy.pk for event in rating_events))

    def test_delete_category_copies_for_each_other_user(self):
        services.accept_category(self.bob, self.story)
        services.create_rating(
            self.bob, self.jaws, self.story, self.range_system, Decimal('70')
        )
        services.accept_category(self.admin, self.story)
        services.create_rating(
            self.admin, self.jaws, self.story, self.range_system, Decimal('60')
        )
        services.soft_delete_category(self.alice, self.story)
        copies = Category.objects.filter(
            subject=self.movie,
            name='Story',
            copied_from=self.story,
            is_deleted=False,
        )
        self.assertEqual(
            set(copies.values_list('created_by_id', flat=True)),
            {self.bob.pk, self.admin.pk},
        )
        self.assertEqual(copies.count(), 2)
        self.assertFalse(copies.filter(created_by=self.alice).exists())
        bob_copy = copies.get(created_by=self.bob)
        admin_copy = copies.get(created_by=self.admin)
        self.assertEqual(bob_copy.copied_from_username, 'alice')
        self.assertEqual(admin_copy.copied_from_username, 'alice')

    def test_delete_category_relinks_soft_deleted_ratings_too(self):
        other_item = services.create_item(
            self.bob, self.movie, 'Other Film', 'https://example.com/other'
        )
        rating = services.create_rating(
            self.bob,
            other_item,
            self.story,
            self.range_system,
            Decimal('50'),
        )
        services.soft_delete_rating(self.bob, rating)
        services.accept_category(self.bob, self.story)
        services.soft_delete_category(self.alice, self.story)
        copy = Category.objects.get(
            subject=self.movie,
            name='Story',
            created_by=self.bob,
            is_deleted=False,
        )
        rating.refresh_from_db()
        self.assertTrue(rating.is_deleted)
        self.assertEqual(rating.category_id, copy.pk)

    def test_delete_category_without_other_users_creates_no_copy(self):
        services.soft_delete_category(self.alice, self.story)
        self.assertFalse(Category.objects.filter(copied_from=self.story).exists())


class ContentAdminDeleteServiceTests(AppTestCase):
    def test_normal_owner_cannot_delete_owned_content(self):
        bob_item = services.create_item(
            self.bob, self.movie, 'Bob Item', 'https://example.com/bob-item'
        )
        bob_category = services.create_category(
            self.bob, self.movie, 'Bob Category', weight=1
        )
        bob_system = services.create_rating_system(
            self.bob, 'Bob Scale', 5, 'description', 'Five scale', []
        )
        with self.assertRaises(PermissionDenied):
            services.soft_delete_item(self.bob, bob_item)
        with self.assertRaises(PermissionDenied):
            services.soft_delete_category(self.bob, bob_category)
        with self.assertRaises(PermissionDenied):
            services.soft_delete_rating_system(self.bob, bob_system)
        bob_item.refresh_from_db()
        bob_category.refresh_from_db()
        bob_system.refresh_from_db()
        self.assertFalse(bob_item.is_deleted)
        self.assertFalse(bob_category.is_deleted)
        self.assertFalse(bob_system.is_deleted)

    def test_content_admin_can_delete_others_content(self):
        bob_item = services.create_item(
            self.bob, self.movie, 'Bob Item', 'https://example.com/bob-item'
        )
        bob_category = services.create_category(
            self.bob, self.movie, 'Bob Category', weight=1
        )
        bob_system = services.create_rating_system(
            self.bob, 'Bob Scale', 5, 'description', 'Five scale', []
        )
        services.soft_delete_item(self.alice, bob_item)
        services.soft_delete_rating_system(self.alice, bob_system)
        services.soft_delete_category(self.alice, bob_category)
        bob_item.refresh_from_db()
        bob_category.refresh_from_db()
        bob_system.refresh_from_db()
        self.assertTrue(bob_item.is_deleted)
        self.assertTrue(bob_category.is_deleted)
        self.assertTrue(bob_system.is_deleted)
        self.assertTrue(
            Category.objects.filter(
                subject=self.movie,
                name='Bob Category',
                created_by=self.bob,
                copied_from=bob_category,
                is_deleted=False,
            ).exists()
        )

    def test_content_admin_delete_others_category_copies_for_owner(self):
        bob_category = services.create_category(
            self.bob, self.movie, 'Bob Category', weight=1
        )
        rating = services.create_rating(
            self.bob,
            self.jaws,
            bob_category,
            self.range_system,
            Decimal('70'),
        )
        services.soft_delete_category(self.alice, bob_category)
        copy = Category.objects.get(
            subject=self.movie,
            name='Bob Category',
            created_by=self.bob,
            is_deleted=False,
        )
        self.assertEqual(copy.copied_from_username, '')
        rating.refresh_from_db()
        self.assertEqual(rating.category_id, copy.pk)
