from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from ratings import services
from ratings.models import (
    AuditEvent,
    Category,
    Item,
    PrimaryCategory,
    Rating,
    RatingBand,
    RatingSystem,
    RatingSystemVersion,
    Subject,
    UserProfile,
)

from .base import AppTestCase


class ModelConstraintTests(AppTestCase):
    def test_seeded_subjects_exist(self):
        self.assertEqual(
            set(Subject.objects.filter(slug__in=['movie', 'cafe']).values_list('slug', flat=True)),
            {'movie', 'cafe'},
        )

    def test_every_app_model_has_soft_delete_flag(self):
        for model in (
            UserProfile,
            Subject,
            Item,
            Category,
            RatingSystem,
            RatingSystemVersion,
            RatingBand,
            Rating,
            PrimaryCategory,
            AuditEvent,
        ):
            self.assertTrue(hasattr(model, 'is_deleted'), model.__name__)

    def test_item_name_unique_case_insensitive_per_subject(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Item.objects.create(
                    subject=self.movie,
                    name='JAWS 1993',
                    external_url='https://example.com/other',
                    created_by=self.bob,
                )

    def test_same_item_name_allowed_for_other_subject(self):
        item = Item.objects.create(
            subject=self.cafe,
            name='Jaws 1993',
            external_url='https://example.com/cafe',
            created_by=self.bob,
        )
        self.assertEqual(item.subject, self.cafe)

    def test_rating_system_max_is_immutable(self):
        self.range_system.max_value = 10
        with self.assertRaises(ValidationError):
            self.range_system.save()

    def test_category_weight_check_constraint(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Category.objects.create(
                    subject=self.movie,
                    name='Bad weight',
                    weight=0,
                    created_by=self.alice,
                )

    def test_one_active_rating_database_constraint(self):
        services.create_rating(
            self.alice, self.jaws, self.story, self.range_system, Decimal('50')
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Rating.objects.create(
                    user=self.alice,
                    item=self.jaws,
                    category=self.story,
                    rating_system=self.range_system,
                    score=Decimal('60'),
                )

    def test_one_active_primary_database_constraint(self):
        services.set_primary_category(self.alice, self.movie, self.story)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PrimaryCategory.objects.create(
                    user=self.alice,
                    subject=self.movie,
                    category=self.acting,
                )

    def test_rating_score_negative_database_constraint(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Rating.objects.create(
                    user=self.alice,
                    item=self.jaws,
                    category=self.story,
                    rating_system=self.range_system,
                    score=Decimal('-1'),
                )
