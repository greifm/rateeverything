from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q

from ratings import services as rating_services
from ratings.models import AuditEvent, Item, Subject

from .models import ListItem, UserList


def _require_authenticated(user):
    if not getattr(user, 'is_authenticated', False):
        raise PermissionDenied


def _ensure_owner(user, user_list):
    _require_authenticated(user)
    if user_list.owner_id != user.pk and not user.is_superuser:
        raise PermissionDenied


def _clean_name(value):
    value = (value or '').strip()
    if not value:
        raise ValidationError({'name': 'List name is required.'})
    return value


def create_list(user, name, description=''):
    _require_authenticated(user)
    name = _clean_name(name)
    description = (description or '').strip()
    with transaction.atomic():
        user_list = UserList.objects.create(
            owner=user,
            name=name,
            description=description,
        )
        rating_services.record_event(
            actor=user,
            action=AuditEvent.Action.CREATE,
            entity_type=AuditEvent.EntityType.USER_LIST,
            entity_id=user_list.pk,
            summary=f'Created list "{user_list.name}"',
            details={'name': user_list.name},
            user_list=user_list,
        )
    return user_list


def update_list(user, user_list, name, description=''):
    _ensure_owner(user, user_list)
    name = _clean_name(name)
    description = (description or '').strip()
    previous = (
        UserList.objects.filter(pk=user_list.pk)
        .values('name', 'description')
        .first()
    )
    old_name = previous['name'] if previous else user_list.name
    old_description = previous['description'] if previous else user_list.description
    if old_name == name and old_description == description:
        return user_list
    with transaction.atomic():
        user_list.name = name
        user_list.description = description
        user_list.save()
        rating_services.record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.USER_LIST,
            entity_id=user_list.pk,
            summary=f'Updated list "{user_list.name}"',
            details={'from': old_name, 'to': user_list.name},
            user_list=user_list,
        )
    return user_list


def soft_delete_list(user, user_list):
    _ensure_owner(user, user_list)
    if user_list.is_deleted:
        return user_list
    user_list.is_deleted = True
    user_list.save(update_fields=['is_deleted', 'updated_at'])
    rating_services.record_event(
        actor=user,
        action=AuditEvent.Action.DELETE,
        entity_type=AuditEvent.EntityType.USER_LIST,
        entity_id=user_list.pk,
        summary=f'Deleted list "{user_list.name}"',
        user_list=user_list,
    )
    return user_list


def add_item(user, user_list, item):
    _ensure_owner(user, user_list)
    if user_list.is_deleted:
        raise ValidationError('That list has been deleted.')
    if item.is_deleted or item.subject.is_deleted:
        raise ValidationError('That item is no longer available.')
    with transaction.atomic():
        existing = ListItem.objects.filter(
            user_list=user_list, item=item, is_deleted=False
        ).first()
        if existing is not None:
            return existing
        entry = ListItem.objects.create(user_list=user_list, item=item)
        user_list.save(update_fields=['updated_at'])
        rating_services.record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.USER_LIST,
            entity_id=user_list.pk,
            summary=f'Added "{item.name}" to list "{user_list.name}"',
            details={'list': user_list.name},
            item=item,
            user_list=user_list,
        )
    return entry


def remove_item(user, user_list, item):
    _ensure_owner(user, user_list)
    with transaction.atomic():
        entry = ListItem.objects.filter(
            user_list=user_list, item=item, is_deleted=False
        ).first()
        if entry is None:
            return
        entry.is_deleted = True
        entry.save(update_fields=['is_deleted', 'updated_at'])
        user_list.save(update_fields=['updated_at'])
        rating_services.record_event(
            actor=user,
            action=AuditEvent.Action.UPDATE,
            entity_type=AuditEvent.EntityType.USER_LIST,
            entity_id=user_list.pk,
            summary=f'Removed "{item.name}" from list "{user_list.name}"',
            details={'list': user_list.name},
            item=item,
            user_list=user_list,
        )


def active_entries(user_list):
    return (
        user_list.entries.filter(
            is_deleted=False,
            item__is_deleted=False,
            item__subject__is_deleted=False,
        )
        .select_related('item', 'item__subject')
        .order_by('created_at', 'pk')
    )


# ---------------------------------------------------------------------------
# Automatic top lists
# ---------------------------------------------------------------------------


def _sort_ranked_rows(rows):
    rows.sort(key=lambda row: row['item'].name.casefold())
    rows.sort(
        key=lambda row: (row['score'], row.get('rating_count', 0)),
        reverse=True,
    )
    return rows


def global_top_items(subject=None, limit=10):
    items = (
        Item.objects.filter(
            is_deleted=False,
            subject__is_deleted=False,
            ratings__is_deleted=False,
            ratings__category__is_deleted=False,
            ratings__rating_system__is_deleted=False,
        )
        .select_related('subject')
        .distinct()
    )
    if subject is not None:
        items = items.filter(subject=subject)
    rows = []
    for item in items:
        summary = rating_services.item_summary(item)
        if summary['overall'] is None:
            continue
        rows.append(
            {
                'item': item,
                'score': summary['overall'],
                'rating_count': summary['rating_count'],
            }
        )
    _sort_ranked_rows(rows)
    return rows[:limit] if limit else rows


def user_top_items(user, subject=None, limit=10):
    items = (
        Item.objects.filter(
            is_deleted=False,
            subject__is_deleted=False,
            ratings__user=user,
            ratings__is_deleted=False,
            ratings__category__is_deleted=False,
            ratings__rating_system__is_deleted=False,
        )
        .select_related('subject')
        .distinct()
    )
    if subject is not None:
        items = items.filter(subject=subject)
    rows = []
    for item in items:
        summary = rating_services.item_summary(item)
        score = summary['user_overalls'].get(user)
        if score is None:
            continue
        rows.append(
            {
                'item': item,
                'score': score,
                'average': summary['overall'],
                'difference': (
                    score - summary['overall']
                    if summary['overall'] is not None
                    else None
                ),
                'rating_count': summary['rating_count'],
            }
        )
    _sort_ranked_rows(rows)
    return rows[:limit] if limit else rows


def user_top_lists_by_subject(user, limit=5, max_subjects=None):
    subjects = (
        Subject.objects.filter(
            is_deleted=False,
            items__is_deleted=False,
            items__ratings__user=user,
            items__ratings__is_deleted=False,
            items__ratings__category__is_deleted=False,
            items__ratings__rating_system__is_deleted=False,
        )
        .distinct()
        .order_by('name')
    )
    if max_subjects is not None:
        subjects = subjects[:max_subjects]
    rows = []
    for subject in subjects:
        items = user_top_items(user, subject=subject, limit=limit)
        if items:
            rows.append({'subject': subject, 'items': items})
    return rows


def users_with_ratings(limit=None):
    rating_filter = Q(
        ratings__is_deleted=False,
        ratings__item__is_deleted=False,
        ratings__item__subject__is_deleted=False,
        ratings__category__is_deleted=False,
        ratings__rating_system__is_deleted=False,
    )
    users = (
        get_user_model()
        .objects.filter(is_active=True)
        .filter(rating_filter)
        .annotate(
            active_rating_count=Count(
                'ratings',
                filter=rating_filter,
                distinct=True,
            )
        )
        .filter(active_rating_count__gt=0)
        .order_by('-active_rating_count', 'username')
    )
    return users[:limit] if limit else users
