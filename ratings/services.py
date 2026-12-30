from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Count, Max, Q

from . import providers
from .models import (
    MAX_BANDS_PER_VERSION,
    MAX_WEIGHT,
    MAX_SCALE_VALUE,
    AuditEvent,
    Category,
    CategorySelection,
    Item,
    PrimaryCategory,
    Rating,
    RatingBand,
    RatingSystem,
    RatingSystemVersion,
    Subject,
)

LEVENSHTEIN_MAJOR_THRESHOLD = 15
TWO_PLACES = Decimal('0.01')
CONTENT_ADMIN_GROUP = 'Content Admins'
ITEM_SELECTION_SALT = 'rateeverything.item-selection'
ITEM_SELECTION_MAX_AGE = 60 * 60


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _require_authenticated(user):
    if not getattr(user, 'is_authenticated', False):
        raise PermissionDenied


def format_number(value, places=2):
    """Format a numeric value without unnecessary trailing zeroes."""
    if value is None:
        return '—'
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
        if not number.is_finite():
            return str(value)
        quantum = Decimal(1).scaleb(-places)
        number = number.quantize(quantum, rounding=ROUND_HALF_UP)
    except (ArithmeticError, InvalidOperation, TypeError, ValueError):
        return str(value)
    text = format(number.normalize(), 'f')
    return '0' if text in ('-0', '') else text


def rating_guide(system, version=None):
    """Return display data for a selected rating system/version."""
    if system is None:
        return None
    if version is None:
        version = system.current_version
    bands = []
    if version is not None and version.kind == RatingSystemVersion.Kind.RANGES:
        bands = [
            {
                'lower': format_number(band.lower),
                'upper': format_number(band.upper),
                'description': band.description,
            }
            for band in version.bands.filter(is_deleted=False).order_by(
                'lower', 'pk'
            )
        ]
    return {
        'system': {
            'id': system.pk,
            'name': system.name,
            'owner': system.owner.username,
            'max_value': format_number(system.max_value),
        },
        'version': (
            None
            if version is None
            else {
                'id': version.pk,
                'label': version.label,
                'kind': version.kind,
                'description': version.description,
                'bands': bands,
            }
        ),
    }


def _ensure_owner(user, obj, owner_field):
    _require_authenticated(user)
    if getattr(obj, owner_field) != user and not user.is_superuser:
        raise PermissionDenied


def user_can_delete(user):
    if not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return user.groups.filter(name=CONTENT_ADMIN_GROUP).exists()


def _require_content_admin(user):
    _require_authenticated(user)
    if not user_can_delete(user):
        raise PermissionDenied


def _clean_name(value, field='name', label='Name'):
    value = (value or '').strip()
    if not value:
        raise ValidationError({field: f'{label} is required.'})
    return value


def _clean_weight(value):
    try:
        weight = int(value)
    except (TypeError, ValueError):
        raise ValidationError({'weight': 'Weight must be a positive integer.'})
    if weight != value or weight < 1 or weight > MAX_WEIGHT:
        raise ValidationError(
            {'weight': f'Weight must be a positive integer up to {MAX_WEIGHT}.'}
        )
    return weight


def _clean_max(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError({'max_value': 'Maximum must be a positive integer.'})
    if number != value or number < 1 or number > MAX_SCALE_VALUE:
        raise ValidationError(
            {
                'max_value': (
                    f'Maximum must be a positive integer up to {MAX_SCALE_VALUE}.'
                )
            }
        )
    return number


def _clean_decimal(value, field, label):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({field: f'{label} must be a number.'})
    if not number.is_finite():
        raise ValidationError({field: f'{label} must be a number.'})
    try:
        quantified = number.quantize(TWO_PLACES)
    except InvalidOperation:
        raise ValidationError({field: f'{label} is too large.'})
    if quantified != number:
        raise ValidationError({field: f'{label} accepts at most two decimal places.'})
    return quantified


def _clean_external_url(value):
    value = (value or '').strip()
    if not value:
        raise ValidationError({'external_url': 'An external reference URL is required.'})
    validator = URLValidator(schemes=['http', 'https'])
    try:
        validator(value)
    except ValidationError:
        raise ValidationError({'external_url': 'Enter a valid URL.'})
    return value


def _clean_optional_url(
    value,
    field='main_image_url',
    label='Image URL',
    allowed_hosts=(),
):
    value = (value or '').strip()
    if not value:
        return ''
    if len(value) > 500:
        raise ValidationError({field: f'{label} is too long.'})
    validator = URLValidator(schemes=['https'])
    try:
        validator(value)
    except ValidationError:
        raise ValidationError({field: f'Enter a valid {label.lower()}.'})
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError:
        raise ValidationError({field: f'Enter a valid {label.lower()}.'})
    allowed_hosts = {host.casefold() for host in allowed_hosts}
    if (
        parsed.scheme != 'https'
        or parsed.username
        or parsed.password
        or port not in (None, 443)
        or (parsed.hostname or '').casefold() not in allowed_hosts
    ):
        raise ValidationError(
            {
                field: (
                    f'{label} must be an HTTPS URL on an allowed image host.'
                )
            }
        )
    return value


def _clean_normalized_external_rating(value):
    if value in (None, ''):
        return None
    try:
        rating = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(
            {'external_rating': 'The external rating is invalid.'}
        )
    if not rating.is_finite() or rating < 0 or rating > 1:
        raise ValidationError(
            {'external_rating': 'The external rating must be between 0 and 1.'}
        )
    return rating.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def sign_item_result(
    subject,
    external_url,
    external_id='',
    main_image_url='',
    external_rating=None,
):
    """Return a short-lived signed token for a provider search result."""
    return signing.dumps(
        {
            'subject': subject.slug,
            'external_url': external_url or '',
            'external_id': external_id or '',
            'main_image_url': main_image_url or '',
            'external_rating': (
                '' if external_rating is None else str(external_rating)
            ),
        },
        salt=ITEM_SELECTION_SALT,
    )


def verify_item_result(token, subject):
    """Verify a signed search result and return its provider fields."""
    try:
        payload = signing.loads(
            token,
            salt=ITEM_SELECTION_SALT,
            max_age=ITEM_SELECTION_MAX_AGE,
        )
    except (signing.BadSignature, signing.SignatureExpired):
        raise ValidationError('Choose an item from the search results.')
    if (
        not isinstance(payload, dict)
        or payload.get('subject') != subject.slug
    ):
        raise ValidationError('Choose an item from the search results.')
    values = {
        key: payload.get(key, '')
        for key in ('external_url', 'external_id', 'main_image_url')
    }
    rating = payload.get('external_rating', '')
    if rating is None:
        rating = ''
    if not isinstance(rating, str):
        raise ValidationError('Choose an item from the search results.')
    values['external_rating'] = rating
    if not all(isinstance(value, str) for value in values.values()):
        raise ValidationError('Choose an item from the search results.')
    return values


def record_event(
    *,
    actor,
    action,
    entity_type,
    entity_id,
    summary,
    details=None,
    item=None,
    category=None,
    user_list=None,
    rating=None,
    rating_system=None,
):
    return AuditEvent.objects.create(
        actor=actor if getattr(actor, 'is_authenticated', False) else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary[:255],
        details=details or {},
        item=item,
        category=category,
        user_list=user_list,
        rating=rating,
        rating_system=rating_system,
    )


# ---------------------------------------------------------------------------
# Rating-system structure and versioning
# ---------------------------------------------------------------------------


def levenshtein(a, b):
    """Levenshtein distance in characters."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            replace = previous[j - 1] + (char_a != char_b)
            current.append(min(insert, delete, replace))
        previous = current
    return previous[-1]


def normalise_structure(max_value, kind, description, bands):
    """Validate and normalise a structure.

    Returns ``(bands, description)`` where bands is a sorted list of dicts with
    Decimal lower/upper and stripped text, and description is the single
    description (or blank for range systems).
    """
    if kind == RatingSystemVersion.Kind.DESCRIPTION:
        description = (description or '').strip()
        if not description:
            raise ValidationError(
                {'description': 'A description covering 0..max is required.'}
            )
        return [], description
    if kind != RatingSystemVersion.Kind.RANGES:
        raise ValidationError({'kind': 'Choose a valid rating-system type.'})

    maximum = Decimal(max_value)
    cleaned = []
    for index, band in enumerate(bands or [], start=1):
        lower = _clean_decimal(
            band.get('lower'), 'bands', f'Range {index} lower bound'
        )
        upper = _clean_decimal(
            band.get('upper'), 'bands', f'Range {index} upper bound'
        )
        text = (band.get('description') or '').strip()
        if not text:
            raise ValidationError({'bands': f'Range {index} needs a description.'})
        if lower < 0:
            raise ValidationError({'bands': 'Ranges cannot start below 0.'})
        if upper <= lower:
            raise ValidationError(
                {'bands': f'Range {index} must have an upper bound above its lower bound.'}
            )
        if upper > maximum:
            raise ValidationError(
                {'bands': f'Range {index} exceeds the maximum of {max_value}.'}
            )
        cleaned.append({'lower': lower, 'upper': upper, 'description': text})

    if not cleaned:
        raise ValidationError({'bands': 'Add at least one range.'})
    if len(cleaned) > MAX_BANDS_PER_VERSION:
        raise ValidationError(
            {
                'bands': (
                    f'A rating system version can have at most '
                    f'{MAX_BANDS_PER_VERSION} ranges.'
                )
            }
        )
    cleaned.sort(key=lambda band: band['lower'])
    if cleaned[0]['lower'] != Decimal('0.00'):
        raise ValidationError({'bands': 'Ranges must start at 0.00.'})
    for previous, current in zip(cleaned, cleaned[1:]):
        if current['lower'] != previous['upper']:
            raise ValidationError(
                {'bands': 'Ranges must be adjacent with no gaps or overlaps.'}
            )
    if cleaned[-1]['upper'] != maximum:
        raise ValidationError(
            {'bands': f'The final range must end at the maximum of {max_value}.'}
        )
    return cleaned, ''


def classify_version_change(old_version, kind, description, bands):
    """Return 'none', 'minor' or 'major' for a proposed structure."""
    if old_version.kind != kind:
        return 'major'
    if kind == RatingSystemVersion.Kind.DESCRIPTION:
        old_text = old_version.description.strip()
        new_text = description.strip()
        if old_text == new_text:
            return 'none'
        if levenshtein(old_text, new_text) > LEVENSHTEIN_MAJOR_THRESHOLD:
            return 'major'
        return 'minor'

    old_bands = list(old_version.bands.order_by('lower', 'pk'))
    if len(old_bands) != len(bands):
        return 'major'
    for old_band, new_band in zip(old_bands, bands):
        if old_band.lower != new_band['lower'] or old_band.upper != new_band['upper']:
            return 'major'

    changed = False
    major = False
    for old_band, new_band in zip(old_bands, bands):
        old_text = old_band.description.strip()
        new_text = new_band['description']
        if old_text != new_text:
            changed = True
            if levenshtein(old_text, new_text) > LEVENSHTEIN_MAJOR_THRESHOLD:
                major = True
    if major:
        return 'major'
    if changed:
        return 'minor'
    return 'none'


def _next_version_numbers(current, classification):
    if classification == 'major':
        return current.major + 1, 0
    return current.major, current.minor + 1


def _create_version(system, user, kind, description, bands, major, minor):
    version = RatingSystemVersion.objects.create(
        rating_system=system,
        major=major,
        minor=minor,
        kind=kind,
        description=description,
        created_by=user,
    )
    RatingBand.objects.bulk_create(
        [
            RatingBand(
                version=version,
                lower=band['lower'],
                upper=band['upper'],
                description=band['description'],
            )
            for band in bands
        ]
    )
    return version


def create_rating_system(user, name, max_value, kind, description, bands):
    _require_authenticated(user)
    name = _clean_name(name, label='System name')
    max_value = _clean_max(max_value)
    bands, description = normalise_structure(max_value, kind, description, bands)
    with transaction.atomic():
        system = RatingSystem.objects.create(
            owner=user,
            name=name,
            max_value=max_value,
        )
        version = _create_version(
            system, user, kind, description, bands, major=1, minor=0
        )
        record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.RATING_SYSTEM,
            entity_id=system.pk,
            summary=(
                f'Created rating system "{system.name}" '
                f'(max {max_value}, {version.label})'
            ),
            details={'max_value': str(max_value), 'kind': kind, 'version': version.label},
            rating_system=system,
        )
    return system


def _clone_rating_system(source, new_owner, attribution_username=''):
    """Clone every version and band of a system. No audit events are written."""
    copied = RatingSystem.objects.create(
        owner=new_owner,
        name=source.name,
        max_value=source.max_value,
        copied_from=source,
        copied_from_username=attribution_username,
    )
    version_map = {}
    for version in source.versions.filter(is_deleted=False).order_by('major', 'minor'):
        new_version = RatingSystemVersion.objects.create(
            rating_system=copied,
            major=version.major,
            minor=version.minor,
            kind=version.kind,
            description=version.description,
            created_by=new_owner,
        )
        version_map[version.pk] = new_version.pk
        RatingBand.objects.bulk_create(
            [
                RatingBand(
                    version=new_version,
                    lower=band.lower,
                    upper=band.upper,
                    description=band.description,
                )
                for band in version.bands.filter(is_deleted=False).order_by('lower', 'pk')
            ]
        )
    return copied, version_map


def update_rating_system(user, system, name, kind, description, bands):
    _ensure_owner(user, system, 'owner')
    name = _clean_name(name, label='System name')
    bands, description = normalise_structure(
        system.max_value, kind, description, bands
    )
    current = system.current_version
    if current is None:
        raise ValidationError('This rating system has no version to edit.')

    classification = classify_version_change(current, kind, description, bands)
    old_name = system.name
    name_changed = old_name != name

    with transaction.atomic():
        if name_changed:
            system.name = name
            system.save(update_fields=['name', 'updated_at'])
        if classification != 'none':
            major, minor = _next_version_numbers(current, classification)
            new_version = _create_version(
                system, user, kind, description, bands, major=major, minor=minor
            )
            record_event(
                actor=user,
                action=AuditEvent.Action.VERSION,
                entity_type=AuditEvent.EntityType.RATING_SYSTEM,
                entity_id=system.pk,
                summary=(
                    f'Updated rating system "{system.name}" from {current.label} '
                    f'to {new_version.label} ({classification} change)'
                ),
                details={
                    'from': current.label,
                    'to': new_version.label,
                    'change': classification,
                },
                rating_system=system,
            )
        if name_changed:
            record_event(
                actor=user,
                action=AuditEvent.Action.UPDATE,
                entity_type=AuditEvent.EntityType.RATING_SYSTEM,
                entity_id=system.pk,
                summary=f'Renamed rating system "{old_name}" to "{system.name}"',
                details={'from': old_name, 'to': system.name},
                rating_system=system,
            )
    return system


def _copy_attribution(source_owner, copier):
    return source_owner.username if source_owner.pk != copier.pk else ''


def copy_rating_system(user, source):
    _require_authenticated(user)
    if source.is_deleted:
        raise ValidationError('That rating system has been deleted.')
    attribution = _copy_attribution(source.owner, user)
    with transaction.atomic():
        copied, _ = _clone_rating_system(source, user, attribution)
        if attribution:
            summary = (
                f'Copied rating system "{source.name}" from {source.owner.username} '
                f'(reimplemented from {source.owner.username})'
            )
        else:
            summary = f'Copied rating system "{source.name}"'
        record_event(
            actor=user,
            action=AuditEvent.Action.COPY,
            entity_type=AuditEvent.EntityType.RATING_SYSTEM,
            entity_id=copied.pk,
            summary=summary,
            details={
                'source_system': source.pk,
                'source_owner': source.owner.username,
                'source_version': (
                    source.current_version.label if source.current_version else ''
                ),
            },
            rating_system=copied,
        )
    return copied


@transaction.atomic
def soft_delete_rating_system(user, system):
    _require_content_admin(user)
    if system.is_deleted:
        return system

    User = get_user_model()
    affected_user_ids = list(
        Rating.objects.filter(rating_system=system, is_deleted=False)
        .values_list('user_id', flat=True)
        .distinct()
    )
    for user_id in affected_user_ids:
        owner = User.objects.get(pk=user_id)
        attribution = _copy_attribution(system.owner, owner)
        copied, version_map = _clone_rating_system(system, owner, attribution)
        ratings = Rating.objects.filter(
            user=owner, rating_system=system, is_deleted=False
        )
        for rating in ratings:
            rating.rating_system = copied
            if rating.frozen_version_id:
                rating.frozen_version_id = version_map.get(
                    rating.frozen_version_id, rating.frozen_version_id
                )
            rating.save(update_fields=['rating_system', 'frozen_version', 'updated_at'])
        record_event(
            actor=user,
            action=AuditEvent.Action.COPY,
            entity_type=AuditEvent.EntityType.RATING_SYSTEM,
            entity_id=copied.pk,
            summary=(
                f'Copied rating system "{system.name}" for {owner.username} '
                'to preserve ratings'
            ),
            details={
                'source_system': system.pk,
                'source_owner': system.owner.username,
                'for_user': owner.username,
            },
            rating_system=copied,
        )

    system.is_deleted = True
    system.save(update_fields=['is_deleted', 'updated_at'])
    record_event(
        actor=user,
        action=AuditEvent.Action.DELETE,
        entity_type=AuditEvent.EntityType.RATING_SYSTEM,
        entity_id=system.pk,
        summary=f'Deleted rating system "{system.name}"',
        rating_system=system,
    )
    return system


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------


def create_item(
    user,
    subject,
    name,
    external_url,
    external_id='',
    main_image_url='',
    external_rating=None,
):
    _require_authenticated(user)
    if subject.is_deleted:
        raise ValidationError('That subject has been deleted.')
    name = _clean_name(name, label='Item name')
    external_url = _clean_external_url(external_url)
    spec = providers.provider_spec(subject)
    if external_id and not providers.reference_is_valid(
        spec, external_url, external_id
    ):
        raise ValidationError(
            {'external_id': 'Choose an item from the search results.'}
        )
    main_image_url = _clean_optional_url(
        main_image_url,
        allowed_hosts=providers.image_hosts(spec),
    )
    if (
        external_id
        and spec is not None
        and spec.external_rating is not None
    ):
        external_rating = _clean_normalized_external_rating(external_rating)
    else:
        external_rating = None
    if Item.objects.filter(subject=subject, name__iexact=name).exists():
        raise ValidationError({'name': 'An item with that name already exists.'})
    with transaction.atomic():
        item = Item.objects.create(
            subject=subject,
            name=name,
            external_url=external_url,
            external_id=(external_id or '')[:255],
            main_image_url=main_image_url,
            external_rating=external_rating,
            created_by=user,
        )
        record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.ITEM,
            entity_id=item.pk,
            summary=f'Added "{item.name}" to {subject.name}',
            details={'subject': subject.slug, 'name': item.name},
            item=item,
        )
    return item


def format_incomplete_item_name(name, suburb=''):
    """Backwards-compatible helper for the original Nominatim search field."""
    return providers.format_incomplete_name(name, (suburb,))


def create_incomplete_item(user, subject, name, *field_values, **extra_fields):
    _require_authenticated(user)
    if subject.is_deleted:
        raise ValidationError('That subject has been deleted.')
    if not providers.allows_incomplete(subject):
        raise ValidationError(
            'Incomplete items are not supported for this subject.'
        )
    spec = providers.provider_spec(subject)
    if len(field_values) > len(spec.search_fields):
        raise TypeError('Too many provider search fields were supplied.')
    values = {
        search_field.name: value
        for search_field, value in zip(spec.search_fields, field_values)
    }
    values.update(extra_fields)
    name = providers.incomplete_item_name(subject, name, values)
    if not name:
        raise ValidationError({'name': 'Item name is required.'})
    if len(name) > 200:
        raise ValidationError(
            {'name': 'The combined item name is too long (maximum 200 characters).'}
        )
    if Item.objects.filter(subject=subject, name__iexact=name).exists():
        raise ValidationError({'name': 'An item with that name already exists.'})
    with transaction.atomic():
        item = Item.objects.create(
            subject=subject,
            name=name,
            external_url='',
            external_id='',
            is_incomplete=True,
            created_by=user,
        )
        record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.ITEM,
            entity_id=item.pk,
            summary=f'Added "{item.name}" to {subject.name} (incomplete)',
            details={
                'subject': subject.slug,
                'name': item.name,
                'incomplete': True,
            },
            item=item,
        )
    return item


def update_item(user, item, name, external_url=None, external_id=None):
    _ensure_owner(user, item, 'created_by')
    name = _clean_name(name, label='Item name')
    if external_url is not None:
        external_url = _clean_external_url(external_url)
    if external_id is not None:
        external_id = (external_id or '')[:255]
    if external_url is not None or external_id is not None:
        candidate_url = (
            external_url if external_url is not None else item.external_url
        )
        candidate_id = (
            external_id if external_id is not None else item.external_id
        )
        if candidate_id and not providers.reference_is_valid(
            providers.provider_spec(item.subject),
            candidate_url,
            candidate_id,
        ):
            raise ValidationError(
                {'external_id': 'Choose an item from the search results.'}
            )
    duplicate = (
        Item.objects.filter(subject=item.subject, name__iexact=name)
        .exclude(pk=item.pk)
        .exists()
    )
    if duplicate:
        raise ValidationError({'name': 'An item with that name already exists.'})
    old_name = (
        Item.objects.filter(pk=item.pk)
        .values_list('name', flat=True)
        .first()
        or item.name
    )
    with transaction.atomic():
        item.name = name
        if external_url is not None:
            item.external_url = external_url
        if external_id is not None:
            item.external_id = external_id
        item.save()
        if old_name != name:
            summary = f'Renamed item "{old_name}" to "{name}"'
            details = {'from': old_name, 'to': name}
        else:
            summary = f'Updated item "{name}"'
            details = {'name': name}
        record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.ITEM,
            entity_id=item.pk,
            summary=summary,
            details=details,
            item=item,
        )
    return item


@transaction.atomic
def soft_delete_item(user, item):
    _require_content_admin(user)
    if item.is_deleted:
        return item
    item.is_deleted = True
    item.save(update_fields=['is_deleted', 'updated_at'])
    record_event(
        actor=user,
        action=AuditEvent.Action.DELETE,
        entity_type=AuditEvent.EntityType.ITEM,
        entity_id=item.pk,
        summary=f'Deleted item "{item.name}"',
        item=item,
    )
    return item


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


def create_category(user, subject, name, weight=1, description=''):
    _require_authenticated(user)
    if subject.is_deleted:
        raise ValidationError('That subject has been deleted.')
    name = _clean_name(name, label='Category name')
    weight = _clean_weight(weight)
    with transaction.atomic():
        category = Category.objects.create(
            subject=subject,
            name=name,
            description=(description or '').strip(),
            weight=weight,
            created_by=user,
        )
        CategorySelection.objects.create(user=user, category=category)
        record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.CATEGORY,
            entity_id=category.pk,
            summary=f'Created category "{category.name}" for {subject.name}',
            details={
                'subject': subject.slug,
                'name': category.name,
                'weight': weight,
            },
            category=category,
        )
    return category


def update_category(user, category, name, weight, description=''):
    _ensure_owner(user, category, 'created_by')
    name = _clean_name(name, label='Category name')
    weight = _clean_weight(weight)
    description = (description or '').strip()
    old = Category.objects.filter(pk=category.pk).values(
        'name', 'weight', 'description'
    ).first() or {
        'name': category.name,
        'weight': category.weight,
        'description': category.description,
    }
    new = {'name': name, 'weight': weight, 'description': description}
    if old == new:
        return category
    with transaction.atomic():
        category.name = name
        category.weight = weight
        category.description = description
        category.save()
        record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.CATEGORY,
            entity_id=category.pk,
            summary=f'Updated category "{category.name}"',
            details={'from': old, 'to': new},
            category=category,
        )
    return category


def _clone_category(source, new_owner, attribution_username=''):
    return Category.objects.create(
        subject=source.subject,
        name=source.name,
        description=source.description,
        weight=source.weight,
        created_by=new_owner,
        copied_from=source,
        copied_from_username=attribution_username,
    )


def _category_copy_summary(source, attribution_username):
    if attribution_username:
        return (
            f'Copied category "{source.name}" from {source.created_by.username} '
            f'(reimplemented from {source.created_by.username})'
        )
    return f'Copied category "{source.name}"'


@transaction.atomic
def soft_delete_category(user, category):
    _require_content_admin(user)
    if category.is_deleted:
        return category

    affected_user_ids = set(
        CategorySelection.objects.filter(
            category=category, is_deleted=False
        )
        .exclude(user_id=user.pk)
        .values_list('user_id', flat=True)
    )
    affected_user_ids.update(
        Rating.objects.filter(category=category, is_deleted=False)
        .exclude(user_id=user.pk)
        .values_list('user_id', flat=True)
    )
    affected_user_ids.update(
        PrimaryCategory.objects.filter(
            category=category, is_deleted=False
        )
        .exclude(user_id=user.pk)
        .values_list('user_id', flat=True)
    )
    User = get_user_model()
    for user_id in sorted(affected_user_ids):
        owner = User.objects.get(pk=user_id)
        attribution = _copy_attribution(category.created_by, owner)
        copied = _clone_category(category, owner, attribution)

        selection = CategorySelection.objects.filter(
            user=owner, category=category, is_deleted=False
        ).first()
        if selection is not None:
            selection.category = copied
            selection.save(update_fields=['category', 'updated_at'])
            AuditEvent.objects.filter(
                entity_type=AuditEvent.EntityType.CATEGORY_SELECTION,
                entity_id=selection.pk,
            ).update(category=copied)
        else:
            CategorySelection.objects.create(user=owner, category=copied)

        rating_ids = list(
            Rating.objects.filter(user=owner, category=category).values_list(
                'pk', flat=True
            )
        )
        if rating_ids:
            Rating.objects.filter(pk__in=rating_ids).update(category=copied)
            AuditEvent.objects.filter(rating_id__in=rating_ids).update(
                category=copied
            )

        primaries = list(
            PrimaryCategory.objects.filter(
                user=owner, category=category, is_deleted=False
            )
        )
        for primary in primaries:
            primary.category = copied
            primary.save(update_fields=['category', 'updated_at'])
            AuditEvent.objects.filter(
                entity_type=AuditEvent.EntityType.PRIMARY_CATEGORY,
                entity_id=primary.pk,
            ).update(category=copied)

        record_event(
            actor=user,
            action=AuditEvent.Action.COPY,
            entity_type=AuditEvent.EntityType.CATEGORY,
            entity_id=copied.pk,
            summary=_category_copy_summary(category, attribution),
            details={
                'source_category': category.pk,
                'source_owner': category.created_by.username,
                'for_user': owner.username,
            },
            category=copied,
        )

    category.is_deleted = True
    category.save(update_fields=['is_deleted', 'updated_at'])
    record_event(
        actor=user,
        action=AuditEvent.Action.DELETE,
        entity_type=AuditEvent.EntityType.CATEGORY,
        entity_id=category.pk,
        summary=f'Deleted category "{category.name}"',
        category=category,
    )
    return category


def copy_category(user, source):
    _require_authenticated(user)
    if source.is_deleted:
        raise ValidationError('That category has been deleted.')
    attribution = _copy_attribution(source.created_by, user)
    with transaction.atomic():
        copied = _clone_category(source, user, attribution)
        CategorySelection.objects.create(user=user, category=copied)
        record_event(
            actor=user,
            action=AuditEvent.Action.COPY,
            entity_type=AuditEvent.EntityType.CATEGORY,
            entity_id=copied.pk,
            summary=_category_copy_summary(source, attribution),
            details={
                'source_category': source.pk,
                'source_owner': source.created_by.username,
            },
            category=copied,
        )
    return copied


# ---------------------------------------------------------------------------
# Personal category selections
# ---------------------------------------------------------------------------


def accepted_categories_for(user, subject):
    """Active categories visible to user for a subject.

    Anonymous visitors see every active category; signed-in users see only
    categories they have accepted for the subject.
    """
    base = Category.objects.filter(subject=subject, is_deleted=False).order_by(
        'name', 'pk'
    )
    if not getattr(user, 'is_authenticated', False):
        return base
    return base.filter(
        selections__user=user, selections__is_deleted=False
    ).distinct()


def accepted_category_ids(user, subject):
    if not getattr(user, 'is_authenticated', False):
        return set(
            Category.objects.filter(
                subject=subject, is_deleted=False
            ).values_list('pk', flat=True)
        )
    return set(
        CategorySelection.objects.filter(
            user=user,
            is_deleted=False,
            category__subject=subject,
            category__is_deleted=False,
        ).values_list('category_id', flat=True)
    )


def accept_category(user, category):
    _require_authenticated(user)
    if category.is_deleted or category.subject.is_deleted:
        raise ValidationError('That category has been deleted.')
    with transaction.atomic():
        selection = CategorySelection.objects.filter(
            user=user, category=category, is_deleted=False
        ).first()
        if selection is not None:
            return selection
        selection = CategorySelection.objects.create(user=user, category=category)
        record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.CATEGORY_SELECTION,
            entity_id=selection.pk,
            summary=(
                f'Added category "{category.name}" to chosen categories for '
                f'{category.subject.name}'
            ),
            details={'subject': category.subject.slug, 'category': category.name},
            category=category,
        )
    return selection


def remove_accepted_category(user, category):
    _require_authenticated(user)
    with transaction.atomic():
        selection = CategorySelection.objects.filter(
            user=user, category=category, is_deleted=False
        ).first()
        if selection is None:
            return
        selection.is_deleted = True
        selection.save(update_fields=['is_deleted', 'updated_at'])
        record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.CATEGORY_SELECTION,
            entity_id=selection.pk,
            summary=(
                f'Removed category "{category.name}" from chosen categories for '
                f'{category.subject.name}'
            ),
            details={'subject': category.subject.slug, 'category': category.name},
            category=category,
        )
        primary = (
            PrimaryCategory.objects.filter(
                user=user,
                subject=category.subject,
                category=category,
                is_deleted=False,
            )
            .select_related('category')
            .first()
        )
        if primary is not None:
            primary.is_deleted = True
            primary.save(update_fields=['is_deleted', 'updated_at'])
            record_event(
                actor=user,
                action=AuditEvent.Action.UPDATE,
                entity_type=AuditEvent.EntityType.PRIMARY_CATEGORY,
                entity_id=primary.pk,
                summary=f'Cleared primary category for {category.subject.name}',
                details={'from': category.name, 'to': None},
                category=category,
            )


def toggle_accepted_category(user, category):
    _require_authenticated(user)
    if category.is_deleted or category.subject.is_deleted:
        raise ValidationError('That category has been deleted.')
    if CategorySelection.objects.filter(
        user=user, category=category, is_deleted=False
    ).exists():
        remove_accepted_category(user, category)
        return False
    accept_category(user, category)
    return True


# ---------------------------------------------------------------------------
# Ratings
# ---------------------------------------------------------------------------


def _validated_score(score, rating_system):
    value = _clean_decimal(score, 'score', 'Score')
    if value < 0:
        raise ValidationError({'score': 'The score cannot be negative.'})
    if value > Decimal(rating_system.max_value):
        raise ValidationError(
            {
                'score': (
                    'The score cannot exceed the rating system maximum '
                    f'({rating_system.max_value}).'
                )
            }
        )
    return value


def _validate_rating_targets(item, category, rating_system, frozen_version):
    if (
        item.is_deleted
        or category.is_deleted
        or item.subject.is_deleted
        or category.subject.is_deleted
        or rating_system.is_deleted
    ):
        raise ValidationError('The item, category, or rating system is no longer available.')
    if category.subject_id != item.subject_id:
        raise ValidationError({'category': 'The category must belong to the item subject.'})
    if frozen_version is not None and frozen_version.rating_system_id != rating_system.pk:
        raise ValidationError(
            {'version': 'The selected version belongs to a different rating system.'}
        )


def _rating_details(rating):
    version = rating.used_version
    return {
        'score': format_number(rating.score),
        'max': format_number(rating.rating_system.max_value),
        'system': rating.rating_system.name,
        'version': version.label if version else '',
        'frozen': rating.is_frozen,
    }


def create_rating(
    user, item, category, rating_system, score, frozen_version=None
):
    _require_authenticated(user)
    _validate_rating_targets(item, category, rating_system, frozen_version)
    score = _validated_score(score, rating_system)
    if Rating.objects.filter(
        user=user, item=item, category=category, is_deleted=False
    ).exists():
        raise ValidationError('You already have a rating for this category.')
    with transaction.atomic():
        rating = Rating.objects.create(
            user=user,
            item=item,
            category=category,
            rating_system=rating_system,
            frozen_version=frozen_version,
            score=score,
        )
        details = _rating_details(rating)
        record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.RATING,
            entity_id=rating.pk,
            summary=(
                f'Rated {category.name} on "{item.name}": '
                f'{format_number(score)}/{format_number(rating_system.max_value)}'
            ),
            details=details,
            item=item,
            category=category,
            rating=rating,
        )
    return rating


def update_rating(user, rating, rating_system, score, frozen_version=None):
    _ensure_owner(user, rating, 'user')
    if rating.is_deleted:
        raise ValidationError('That rating has been deleted.')
    _validate_rating_targets(
        rating.item, rating.category, rating_system, frozen_version
    )
    score = _validated_score(score, rating_system)
    before = _rating_details(rating)
    with transaction.atomic():
        rating.rating_system = rating_system
        rating.frozen_version = frozen_version
        rating.score = score
        rating.save()
        after = _rating_details(rating)
        record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.RATING,
            entity_id=rating.pk,
            summary=(
                f'Updated rating for {rating.category.name} on "{rating.item.name}": '
                f'{before["score"]} → {after["score"]}'
            ),
            details={'from': before, 'to': after},
            item=rating.item,
            category=rating.category,
            rating=rating,
        )
    return rating


@transaction.atomic
def soft_delete_rating(user, rating):
    _ensure_owner(user, rating, 'user')
    if rating.is_deleted:
        return rating
    rating.is_deleted = True
    rating.save(update_fields=['is_deleted', 'updated_at'])
    record_event(
        actor=user,
        action=AuditEvent.Action.DELETE,
        entity_type=AuditEvent.EntityType.RATING,
        entity_id=rating.pk,
        summary=(
            f'Deleted rating for {rating.category.name} on "{rating.item.name}"'
        ),
        item=rating.item,
        category=rating.category,
        rating=rating,
    )
    return rating


# ---------------------------------------------------------------------------
# Primary categories
# ---------------------------------------------------------------------------


def get_primary_category(user, subject):
    if not getattr(user, 'is_authenticated', False):
        return None
    selection = (
        PrimaryCategory.objects.filter(
            user=user,
            subject=subject,
            is_deleted=False,
            category__is_deleted=False,
        )
        .select_related('category')
        .first()
    )
    return selection.category if selection else None


@transaction.atomic
def set_primary_category(user, subject, category):
    _require_authenticated(user)
    if subject.is_deleted:
        raise ValidationError('That subject has been deleted.')
    if category is not None:
        if category.is_deleted or category.subject_id != subject.pk:
            raise ValidationError('Choose an active category for this subject.')
    existing = (
        PrimaryCategory.objects.filter(
            user=user, subject=subject, is_deleted=False
        )
        .select_related('category')
        .first()
    )
    if existing and category is not None and existing.category_id == category.pk:
        return category
    if existing is None and category is None:
        return None

    with transaction.atomic():
        if existing is not None:
            old_category = existing.category
            if existing.category_id == (category.pk if category else None):
                return category
            existing.is_deleted = True
            existing.save(update_fields=['is_deleted', 'updated_at'])
        if category is None:
            record_event(
                actor=user,
                action=AuditEvent.Action.UPDATE,
                entity_type=AuditEvent.EntityType.PRIMARY_CATEGORY,
                entity_id=existing.pk,
                summary=f'Cleared primary category for {subject.name}',
                details={'from': old_category.name, 'to': None},
                category=old_category,
            )
            return None
        selection = PrimaryCategory.objects.create(
            user=user, subject=subject, category=category
        )
        if existing is not None:
            summary = (
                f'Changed primary category for {subject.name} from '
                f'"{old_category.name}" to "{category.name}"'
            )
            details = {'from': old_category.name, 'to': category.name}
            action = AuditEvent.Action.UPDATE
        else:
            summary = f'Set primary category for {subject.name} to "{category.name}"'
            details = {'to': category.name}
            action = AuditEvent.Action.CREATE
        record_event(
            actor=user,
            action=action,
            entity_type=AuditEvent.EntityType.PRIMARY_CATEGORY,
            entity_id=selection.pk,
            summary=summary,
            details=details,
            category=category,
        )
    return category


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------


def _normalised(rating):
    return rating.score / Decimal(rating.rating_system.max_value)


def _weighted_overall(ratings, exclude_category_id=None):
    total = Decimal('0')
    total_weight = 0
    for rating in ratings:
        if exclude_category_id is not None and rating.category_id == exclude_category_id:
            continue
        weight = rating.category.weight
        total += Decimal(weight) * _normalised(rating)
        total_weight += weight
    if total_weight == 0:
        return None
    return total / Decimal(total_weight)


def _primary_category_ids_for_subject(subject):
    selections = PrimaryCategory.objects.filter(
        subject=subject, is_deleted=False, category__is_deleted=False
    ).values_list('user_id', 'category_id')
    return {user_id: category_id for user_id, category_id in selections}


def item_last_activity_map(items):
    """Map each item id to its latest creation, edit, or active rating time."""
    items = list(items)
    if not items:
        return {}
    rating_activity = dict(
        Rating.objects.filter(
            item__in=items,
            is_deleted=False,
            category__is_deleted=False,
            rating_system__is_deleted=False,
        )
        .values('item_id')
        .annotate(last_activity=Max('updated_at'))
        .values_list('item_id', 'last_activity')
    )
    return {
        item.pk: max(
            timestamp
            for timestamp in (
                item.created_at,
                item.updated_at,
                rating_activity.get(item.pk),
            )
            if timestamp is not None
        )
        for item in items
    }


def items_by_recent_interaction(items):
    """Order items by the most recent interaction on each item.

    Interactions include the item being created or edited and any active
    rating being created or edited. Ties are broken by descending item id.
    """
    items = list(items)
    if not items:
        return []
    activity = item_last_activity_map(items)
    return sorted(
        items,
        key=lambda item: (activity[item.pk], item.pk),
        reverse=True,
    )


def item_engagement_rows(subject=None, limit=None):
    """Active items ranked by rating engagement (active rating count)."""
    rating_filter = Q(
        ratings__is_deleted=False,
        ratings__category__is_deleted=False,
        ratings__rating_system__is_deleted=False,
    )
    items = Item.objects.filter(
        is_deleted=False, subject__is_deleted=False
    ).select_related('subject')
    if subject is not None:
        items = items.filter(subject=subject)
    items = items.annotate(
        active_rating_count=Count(
            'ratings', filter=rating_filter, distinct=True
        ),
        last_rating_at=Max('ratings__updated_at', filter=rating_filter),
    )
    rows = []
    for item in items:
        if item.active_rating_count == 0:
            continue
        rows.append(
            {
                'item': item,
                'rating_count': item.active_rating_count,
                'last_activity': max(
                    timestamp
                    for timestamp in (
                        item.created_at,
                        item.updated_at,
                        item.last_rating_at,
                    )
                    if timestamp is not None
                ),
            }
        )
    rows.sort(
        key=lambda row: (
            row['rating_count'],
            row['last_activity'],
            row['item'].pk,
        ),
        reverse=True,
    )
    return rows[:limit] if limit else rows


def subject_engagement_rows():
    """Active subjects ranked by active rating engagement."""
    return list(
        Subject.objects.filter(is_deleted=False)
        .annotate(
            active_item_count=Count(
                'items', filter=Q(items__is_deleted=False), distinct=True
            ),
            active_rating_count=Count(
                'items__ratings',
                filter=Q(
                    items__is_deleted=False,
                    items__ratings__is_deleted=False,
                    items__ratings__category__is_deleted=False,
                    items__ratings__rating_system__is_deleted=False,
                ),
                distinct=True,
            ),
        )
        .order_by('-active_rating_count', '-active_item_count', 'name')
    )


def site_stats():
    from lists.models import UserList

    return {
        'subjects': Subject.objects.filter(is_deleted=False).count(),
        'items': Item.objects.filter(
            is_deleted=False, subject__is_deleted=False
        ).count(),
        'ratings': Rating.objects.filter(
            is_deleted=False,
            item__is_deleted=False,
            item__subject__is_deleted=False,
            category__is_deleted=False,
            rating_system__is_deleted=False,
        ).count(),
        'lists': UserList.objects.filter(is_deleted=False).count(),
        'users': get_user_model().objects.filter(is_active=True).count(),
        'categories': Category.objects.filter(
            is_deleted=False, subject__is_deleted=False
        ).count(),
        'rating_systems': RatingSystem.objects.filter(is_deleted=False).count(),
    }


def active_ratings_for_item(item):
    return list(
        Rating.objects.filter(
            item=item,
            is_deleted=False,
            category__is_deleted=False,
            rating_system__is_deleted=False,
        ).select_related(
            'user',
            'category',
            'rating_system',
            'frozen_version',
        )
    )


def item_summary(item):
    ratings = active_ratings_for_item(item)
    primaries = _primary_category_ids_for_subject(item.subject)
    by_user = defaultdict(list)
    by_category = defaultdict(list)
    for rating in ratings:
        by_user[rating.user].append(rating)
        by_category[rating.category_id].append(rating)

    user_overalls = {}
    for user, user_ratings in by_user.items():
        primary_category_id = primaries.get(user.pk)
        overall = None
        if primary_category_id is not None:
            primary_rating = next(
                (
                    rating
                    for rating in user_ratings
                    if rating.category_id == primary_category_id
                ),
                None,
            )
            if primary_rating is not None:
                overall = _normalised(primary_rating)
            else:
                overall = _weighted_overall(
                    user_ratings, exclude_category_id=primary_category_id
                )
        else:
            overall = _weighted_overall(user_ratings)
        if overall is not None:
            user_overalls[user] = overall

    overall = None
    if user_overalls:
        overall = sum(user_overalls.values(), Decimal('0')) / Decimal(
            len(user_overalls)
        )

    category_summaries = {}
    for category_id, category_ratings in by_category.items():
        average = sum(
            (_normalised(rating) for rating in category_ratings), Decimal('0')
        ) / Decimal(len(category_ratings))
        category_summaries[category_id] = {
            'average': average,
            'count': len(category_ratings),
        }

    return {
        'overall': overall,
        'user_overalls': user_overalls,
        'category_summaries': category_summaries,
        'rating_count': len(ratings),
    }


def last_used_system_for(user, category):
    """Return the system to preselect for a user rating this category.

    Prefer the user's most recent active rating in this category (on any item).
    Categories without history fall back to the user's latest rating anywhere,
    then their newest system, then the oldest shared system.
    """
    if not getattr(user, 'is_authenticated', False):
        return None
    rating = (
        Rating.objects.filter(
            user=user,
            category=category,
            is_deleted=False,
            rating_system__is_deleted=False,
        )
        .select_related('rating_system')
        .order_by('-updated_at', '-pk')
        .first()
    )
    if rating:
        return rating.rating_system
    rating = (
        Rating.objects.filter(
            user=user,
            is_deleted=False,
            rating_system__is_deleted=False,
        )
        .select_related('rating_system')
        .order_by('-updated_at', '-pk')
        .first()
    )
    if rating:
        return rating.rating_system
    own = (
        RatingSystem.objects.filter(owner=user, is_deleted=False)
        .order_by('-created_at')
        .first()
    )
    if own:
        return own
    return RatingSystem.objects.filter(is_deleted=False).order_by('created_at').first()


# ---------------------------------------------------------------------------
# History queries
# ---------------------------------------------------------------------------


def public_item_events(item):
    events = AuditEvent.objects.filter(item=item).select_related(
        'actor', 'item', 'category', 'rating', 'rating_system'
    )
    return [event for event in events if event.is_publicly_visible]


def public_user_events(user):
    events = AuditEvent.objects.filter(actor=user).select_related(
        'actor', 'item', 'category', 'rating', 'rating_system'
    )
    return [event for event in events if event.is_publicly_visible]


def public_system_events(system):
    events = AuditEvent.objects.filter(rating_system=system).select_related(
        'actor', 'item', 'category', 'rating', 'rating_system'
    )
    return [event for event in events if event.is_publicly_visible]


def public_category_events(category):
    events = AuditEvent.objects.filter(category=category).select_related(
        'actor', 'item', 'category', 'rating', 'rating_system'
    )
    return [event for event in events if event.is_publicly_visible]


def public_recent_events(limit=15):
    events = (
        AuditEvent.objects.select_related(
            'actor', 'item', 'category', 'rating', 'rating_system'
        )
        .order_by('-created_at', '-pk')[: max(limit, 0) * 4]
    )
    visible = [event for event in events if event.is_publicly_visible]
    return visible[:limit]


# ---------------------------------------------------------------------------
# Superuser restores
# ---------------------------------------------------------------------------


def _restore(actor, obj, entity_type, summary, **relations):
    if not getattr(actor, 'is_superuser', False):
        raise PermissionDenied
    if not obj.is_deleted:
        return obj
    obj.is_deleted = False
    obj.save(update_fields=['is_deleted', 'updated_at'])
    record_event(
        actor=actor,
        action=AuditEvent.Action.RESTORE,
        entity_type=entity_type,
        entity_id=obj.pk,
        summary=summary,
        **relations,
    )
    return obj


def restore_item(actor, item):
    return _restore(
        actor,
        item,
        AuditEvent.EntityType.ITEM,
        f'Restored item "{item.name}"',
        item=item,
    )


def restore_category(actor, category):
    return _restore(
        actor,
        category,
        AuditEvent.EntityType.CATEGORY,
        f'Restored category "{category.name}"',
        category=category,
    )


def restore_rating_system(actor, system):
    return _restore(
        actor,
        system,
        AuditEvent.EntityType.RATING_SYSTEM,
        f'Restored rating system "{system.name}"',
        rating_system=system,
    )


def restore_rating(actor, rating):
    return _restore(
        actor,
        rating,
        AuditEvent.EntityType.RATING,
        f'Restored rating for {rating.category.name} on "{rating.item.name}"',
        item=rating.item,
        category=rating.category,
        rating=rating,
    )


def nav_context(request):
    theme = (
        'dark'
        if request.COOKIES.get('rateeverything_theme') == 'dark'
        else 'light'
    )
    subjects = list(
        Subject.objects.filter(is_deleted=False).order_by('name')
    )
    return {
        'nav_subjects': subjects[: settings.SUBJECT_DISPLAY_LIMIT],
        'provider_links': providers.provider_links(
            [subject.provider for subject in subjects if subject.provider]
        ),
        'theme': theme,
    }
