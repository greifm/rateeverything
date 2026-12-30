from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.urls import reverse
from django_countries.fields import CountryField

MAX_WEIGHT = 1_000_000_000
MAX_SCALE_VALUE = 9_223_372_036_854_775_807
MAX_BANDS_PER_VERSION = 100


class SoftDeleteModel(models.Model):
    """Every application model is soft-deleted through is_deleted."""

    is_deleted = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UserProfile(SoftDeleteModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    country = CountryField(blank=True, blank_label='(not set)')
    state = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f'Profile: {self.user.username}'


class Subject(SoftDeleteModel):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    external_database_name = models.CharField(max_length=150)
    external_database_url = models.URLField(blank=True)
    provider = models.CharField(
        max_length=30,
        blank=True,
        help_text=(
            'Key of a provider registered in ratings.providers; used to '
            'find and validate items.'
        ),
    )

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('ratings:subject_detail', kwargs={'slug': self.slug})


class Item(SoftDeleteModel):
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='items',
    )
    name = models.CharField(max_length=200)
    external_url = models.URLField(
        max_length=500,
        blank=True,
        help_text=(
            'Link to this item in the subject external database. Shown on '
            'the item page under the provider name.'
        ),
    )
    external_id = models.CharField(
        max_length=255,
        blank=True,
        db_index=True,
        help_text='Provider-specific identifier (hidden from users).',
    )
    is_incomplete = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Created without an external reference because no search result matched.',
    )
    main_image_url = models.URLField(
        max_length=500,
        blank=True,
        help_text='Small main image URL stored once from the external database.',
    )
    external_rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal('0')),
            MaxValueValidator(Decimal('1')),
        ],
        help_text=(
            'Normalized provider rating (0.00 to 1.00); null when the '
            'provider has no queryable rating.'
        ),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='items_created',
    )

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                'subject',
                name='unique_item_name_per_subject',
            ),
            models.CheckConstraint(
                condition=(
                    Q(external_rating__isnull=True)
                    | (
                        Q(external_rating__gte=0)
                        & Q(external_rating__lte=1)
                    )
                ),
                name='item_external_rating_between_zero_and_one',
            ),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('ratings:item_detail', kwargs={'pk': self.pk})


class Category(SoftDeleteModel):
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='categories',
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    weight = models.PositiveBigIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(MAX_WEIGHT)],
        help_text='Positive integer used when summarising categories (default 1).',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='categories_created',
    )
    copied_from = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='copies',
    )
    copied_from_username = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['subject__name', 'name', 'pk']
        constraints = [
            models.CheckConstraint(
                condition=Q(weight__gte=1, weight__lte=MAX_WEIGHT),
                name='category_weight_range',
            ),
        ]

    def __str__(self):
        return f'{self.name} ({self.subject.name})'


class CategorySelection(SoftDeleteModel):
    """A user's personal list of categories they use for a subject."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='category_selections',
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='selections',
    )

    class Meta:
        ordering = ['category__subject__name', 'category__name', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'category'],
                condition=Q(is_deleted=False),
                name='one_active_selection_per_user_category',
            ),
        ]

    def __str__(self):
        return f'{self.user.username} accepts {self.category}'


class RatingSystem(SoftDeleteModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='rating_systems',
    )
    name = models.CharField(max_length=150)
    max_value = models.PositiveBigIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_SCALE_VALUE)],
        help_text='Maximum score. Any positive integer; immutable after creation.',
    )
    copied_from = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='copies',
    )
    copied_from_username = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['name', 'pk']

    def __str__(self):
        return f'{self.name} (by {self.owner.username})'

    def clean(self):
        super().clean()
        if self.max_value is not None and self.max_value < 1:
            raise ValidationError({'max_value': 'Maximum must be a positive integer.'})

    def save(self, *args, **kwargs):
        if self.pk:
            previous = (
                RatingSystem.objects.filter(pk=self.pk)
                .values_list('max_value', flat=True)
                .first()
            )
            if previous is not None and previous != self.max_value:
                raise ValidationError(
                    {'max_value': 'The maximum cannot be changed after creation.'}
                )
        super().save(*args, **kwargs)

    @property
    def current_version(self):
        return (
            self.versions.filter(is_deleted=False)
            .order_by('-major', '-minor')
            .first()
        )

    def get_absolute_url(self):
        return reverse('ratings:rating_system_detail', kwargs={'pk': self.pk})


class RatingSystemVersion(SoftDeleteModel):
    class Kind(models.TextChoices):
        RANGES = 'ranges', 'Ranges with descriptions'
        DESCRIPTION = 'description', 'One description for the whole scale'

    rating_system = models.ForeignKey(
        RatingSystem,
        on_delete=models.CASCADE,
        related_name='versions',
    )
    major = models.PositiveIntegerField(default=1)
    minor = models.PositiveIntegerField(default=0)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.RANGES)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='rating_system_versions',
    )

    class Meta:
        ordering = ['rating_system_id', '-major', '-minor']
        constraints = [
            models.UniqueConstraint(
                fields=['rating_system', 'major', 'minor'],
                name='unique_rating_system_version',
            ),
            models.CheckConstraint(
                condition=Q(major__gte=1) & Q(minor__gte=0),
                name='rating_system_version_numbers',
            ),
        ]

    def __str__(self):
        return f'{self.rating_system.name} {self.label}'

    @property
    def label(self):
        return f'v{self.major}.{self.minor}'

    def get_absolute_url(self):
        return f'{self.rating_system.get_absolute_url()}#version-{self.pk}'


class RatingBand(SoftDeleteModel):
    version = models.ForeignKey(
        RatingSystemVersion,
        on_delete=models.CASCADE,
        related_name='bands',
    )
    lower = models.DecimalField(max_digits=21, decimal_places=2)
    upper = models.DecimalField(max_digits=21, decimal_places=2)
    description = models.TextField()

    class Meta:
        ordering = ['lower', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['version', 'lower'],
                name='unique_band_lower_per_version',
            ),
            models.CheckConstraint(
                condition=Q(lower__gte=0) & Q(upper__gt=F('lower')),
                name='rating_band_valid_range',
            ),
        ]

    def __str__(self):
        return f'{self.lower}–{self.upper}: {self.description}'


class Rating(SoftDeleteModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='ratings',
    )
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='ratings')
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='ratings',
    )
    rating_system = models.ForeignKey(
        RatingSystem,
        on_delete=models.PROTECT,
        related_name='ratings',
    )
    frozen_version = models.ForeignKey(
        RatingSystemVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='frozen_ratings',
    )
    score = models.DecimalField(max_digits=21, decimal_places=2)

    class Meta:
        ordering = ['-updated_at', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'item', 'category'],
                condition=Q(is_deleted=False),
                name='one_active_rating_per_user_item_category',
            ),
            models.CheckConstraint(
                condition=Q(score__gte=0),
                name='rating_score_non_negative',
            ),
        ]

    def __str__(self):
        return (
            f'{self.user.username}: {self.item.name} / {self.category.name} '
            f'{self.score}/{self.rating_system.max_value}'
        )

    def clean(self):
        super().clean()
        if (
            self.item_id
            and self.category_id
            and self.item.subject_id != self.category.subject_id
        ):
            raise ValidationError(
                {'category': 'The category must belong to the item subject.'}
            )
        if self.rating_system_id:
            if (
                self.frozen_version_id
                and self.frozen_version.rating_system_id != self.rating_system_id
            ):
                raise ValidationError(
                    {'frozen_version': 'The version must belong to the rating system.'}
                )
            if self.score is not None:
                if self.score < 0:
                    raise ValidationError({'score': 'The score cannot be negative.'})
                if self.score.quantize(Decimal('0.01')) != self.score:
                    raise ValidationError(
                        {'score': 'Scores accept at most two decimal places.'}
                    )
                if self.score > Decimal(self.rating_system.max_value):
                    raise ValidationError(
                        {
                            'score': (
                                'The score cannot exceed the rating system maximum '
                                f'({self.rating_system.max_value}).'
                            )
                        }
                    )

    @property
    def max_value(self):
        return self.rating_system.max_value

    @property
    def used_version(self):
        if self.frozen_version_id:
            return self.frozen_version
        return self.rating_system.current_version

    @property
    def is_frozen(self):
        return self.frozen_version_id is not None

    @property
    def normalised_score(self):
        return self.score / Decimal(self.rating_system.max_value)

    def get_absolute_url(self):
        return self.item.get_absolute_url()


class PrimaryCategory(SoftDeleteModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='primary_categories',
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='primary_categories',
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='primary_selections',
    )

    class Meta:
        ordering = ['subject__name', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'subject'],
                condition=Q(is_deleted=False),
                name='one_active_primary_per_user_subject',
            ),
        ]

    def __str__(self):
        return f'{self.user.username}: {self.category.name} for {self.subject.name}'

    def clean(self):
        super().clean()
        if (
            self.subject_id
            and self.category_id
            and self.category.subject_id != self.subject_id
        ):
            raise ValidationError(
                {'category': 'The category must belong to the subject.'}
            )


class AuditEvent(SoftDeleteModel):
    class Action(models.TextChoices):
        CREATE = 'create', 'Create'
        UPDATE = 'update', 'Update'
        COPY = 'copy', 'Copy'
        VERSION = 'version', 'Version'
        DELETE = 'delete', 'Delete'
        RESTORE = 'restore', 'Restore'

    class EntityType(models.TextChoices):
        ITEM = 'item', 'Item'
        CATEGORY = 'category', 'Category'
        CATEGORY_SELECTION = 'category_selection', 'Category selection'
        USER_LIST = 'user_list', 'User list'
        RATING_SYSTEM = 'rating_system', 'Rating system'
        RATING = 'rating', 'Rating'
        PRIMARY_CATEGORY = 'primary_category', 'Primary category'

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='history_events',
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    entity_type = models.CharField(max_length=30, choices=EntityType.choices)
    entity_id = models.PositiveBigIntegerField()
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)

    item = models.ForeignKey(
        Item,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='history_events',
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='history_events',
    )
    user_list = models.ForeignKey(
        'lists.UserList',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='history_events',
    )
    rating = models.ForeignKey(
        Rating,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='history_events',
    )
    rating_system = models.ForeignKey(
        RatingSystem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='history_events',
    )

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [
            models.Index(fields=['actor', '-created_at']),
            models.Index(fields=['item', '-created_at']),
            models.Index(fields=['entity_type', 'entity_id']),
        ]

    def __str__(self):
        return f'{self.action} {self.entity_type} {self.entity_id}: {self.summary}'

    @property
    def is_publicly_visible(self):
        if self.is_deleted:
            return False
        if self.action in {self.Action.DELETE, self.Action.RESTORE}:
            return False
        for obj in (
            self.item,
            self.category,
            self.user_list,
            self.rating,
            self.rating_system,
        ):
            if obj is not None and obj.is_deleted:
                return False
        return True
