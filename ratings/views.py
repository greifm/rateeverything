from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import forms, providers, services
from .models import (
    Category,
    Item,
    Rating,
    RatingSystem,
    RatingSystemVersion,
    Subject,
    UserProfile,
)

User = get_user_model()


def _add_service_errors(form, error):
    if hasattr(error, 'message_dict'):
        for field, messages_for_field in error.message_dict.items():
            for message in messages_for_field:
                if field in form.fields:
                    form.add_error(field, message)
                else:
                    form.add_error(None, message)
    else:
        for message in error.messages:
            form.add_error(None, message)


def _active_subject(slug):
    return get_object_or_404(Subject, slug=slug, is_deleted=False)


def _active_item(pk):
    return get_object_or_404(
        Item.objects.select_related('subject', 'created_by'),
        pk=pk,
        is_deleted=False,
        subject__is_deleted=False,
    )


def _active_category(pk):
    return get_object_or_404(
        Category.objects.select_related('subject', 'created_by'),
        pk=pk,
        is_deleted=False,
        subject__is_deleted=False,
    )


def _active_system(pk):
    return get_object_or_404(
        RatingSystem.objects.select_related('owner'),
        pk=pk,
        is_deleted=False,
    )


def _ensure_editor(user, owner_id):
    if not (user.is_superuser or user.pk == owner_id):
        raise PermissionDenied


def _search_results(request, subject, query, search_values=None):
    if not query:
        return [], None
    params = dict(search_values or {})
    params['throttle_key'] = f'user:{request.user.pk}'
    try:
        results = providers.search_subject(
            subject,
            query,
            **params,
        )
    except providers.ProviderError as error:
        return [], str(error)
    signed_results = []
    for result in results:
        signed = dict(result)
        signed['token'] = services.sign_item_result(
            subject,
            result.get('external_url', ''),
            result.get('external_id', ''),
            result.get('image_url', ''),
            result.get('external_rating'),
        )
        signed_results.append(signed)
    return signed_results, None


def _item_create_context(
    subject,
    provider_info,
    search_form,
    select_form,
    query,
    search_values,
    results,
    search_error,
):
    no_results = bool(query) and not results and not search_error
    can_create_incomplete = no_results and providers.allows_incomplete(subject)
    search_display_name = (
        providers.incomplete_item_name(subject, query, search_values)
        if query
        else ''
    )
    return {
        'subject': subject,
        'provider_info': provider_info,
        'search_form': search_form,
        'select_form': select_form,
        'results': results,
        'search_error': search_error,
        'query': query,
        'search_values': search_values,
        'no_results': no_results,
        'can_create_incomplete': can_create_incomplete,
        'search_display_name': search_display_name,
        'suggested_incomplete_name': (
            search_display_name if can_create_incomplete else ''
        ),
    }


def _safe_next(request, fallback):
    next_url = request.POST.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback


def _band_rows_from_formset(formset):
    bands = []
    for band_form in formset:
        data = getattr(band_form, 'cleaned_data', None)
        if not data or data.get('DELETE'):
            continue
        if (
            data.get('lower') is None
            and data.get('upper') is None
            and not data.get('description')
        ):
            continue
        bands.append(
            {
                'lower': data['lower'],
                'upper': data['upper'],
                'description': data['description'],
            }
        )
    return bands


def _paginate(request, items, page_param='page', per_page=None):
    per_page = per_page or settings.LIST_PAGE_SIZE
    return Paginator(items, per_page).get_page(request.GET.get(page_param))


# ---------------------------------------------------------------------------
# Home and subjects
# ---------------------------------------------------------------------------


def home(request):
    subjects_queryset = (
        Subject.objects.filter(is_deleted=False)
        .annotate(
            item_count=Count(
                'items', filter=Q(items__is_deleted=False), distinct=True
            ),
            category_count=Count(
                'categories', filter=Q(categories__is_deleted=False), distinct=True
            ),
        )
        .order_by('name')
    )
    subject_count = subjects_queryset.count()
    subjects = list(subjects_queryset[: settings.SUBJECT_DISPLAY_LIMIT])
    recent_items = services.items_by_recent_interaction(
        Item.objects.filter(is_deleted=False, subject__is_deleted=False)
        .select_related('subject')
    )[:8]
    from lists import services as list_services

    subject_engagement = services.subject_engagement_rows()
    hot_subject = (
        subject_engagement[0]
        if subject_engagement and subject_engagement[0].active_rating_count > 0
        else None
    )
    hot_subject_items = (
        services.item_engagement_rows(subject=hot_subject, limit=5)
        if hot_subject is not None
        else []
    )
    hot_items = services.item_engagement_rows(limit=5)
    top_by_subject = [
        {
            'subject': subject,
            'items': list_services.global_top_items(
                subject=subject, limit=5
            ),
        }
        for subject in subjects
    ]
    stats = services.site_stats()
    return render(
        request,
        'ratings/home.html',
        {
            'subjects': subjects,
            'recent_items': recent_items,
            'recent_events': services.public_recent_events(15),
            'subject_engagement': subject_engagement,
            'hot_subject': hot_subject,
            'hot_subject_items': hot_subject_items,
            'hot_items': hot_items,
            'top_by_subject': top_by_subject,
            'stats': stats,
            'subject_count': subject_count,
        },
    )


def recent_activity_fragment(request):
    return render(
        request,
        'ratings/_history.html',
        {'events': services.public_recent_events(15)},
    )


@require_POST
def toggle_theme(request):
    current = request.COOKIES.get('rateeverything_theme', 'light')
    new_theme = 'dark' if current == 'light' else 'light'
    response = redirect(_safe_next(request, reverse('ratings:home')))
    response.set_cookie(
        'rateeverything_theme',
        new_theme,
        max_age=365 * 24 * 60 * 60,
        samesite='Lax',
        httponly=True,
    )
    return response


def summary(request):
    from lists import services as list_services
    from lists.models import ListItem, UserList

    stats = services.site_stats()
    subject_summaries = []
    subject_queryset = Subject.objects.filter(is_deleted=False).order_by('name')
    subject_count = subject_queryset.count()
    for subject in subject_queryset[: settings.SUBJECT_DISPLAY_LIMIT]:
        subject_summaries.append(
            {
                'subject': subject,
                'item_count': Item.objects.filter(
                    subject=subject, is_deleted=False
                ).count(),
                'category_count': Category.objects.filter(
                    subject=subject, is_deleted=False
                ).count(),
                'rating_count': Rating.objects.filter(
                    item__subject=subject,
                    is_deleted=False,
                    item__is_deleted=False,
                    category__is_deleted=False,
                    rating_system__is_deleted=False,
                ).count(),
            }
        )
    recent_items = services.items_by_recent_interaction(
        Item.objects.filter(
            is_deleted=False, subject__is_deleted=False
        ).select_related('subject')
    )[:5]
    incomplete_count = Item.objects.filter(
        is_deleted=False,
        subject__is_deleted=False,
        is_incomplete=True,
    ).count()
    top_items = list_services.global_top_items(limit=5)
    hot_items = services.item_engagement_rows(limit=5)
    total_list_entries = ListItem.objects.filter(
        is_deleted=False,
        user_list__is_deleted=False,
        item__is_deleted=False,
    ).count()
    latest_lists = list(
        UserList.objects.filter(is_deleted=False)
        .select_related('owner')
        .annotate(
            active_item_count=Count(
                'entries',
                filter=Q(
                    entries__is_deleted=False,
                    entries__item__is_deleted=False,
                ),
                distinct=True,
            )
        )
        .order_by('-updated_at', 'pk')[:5]
    )
    top_users = list_services.users_with_ratings(limit=10)
    return render(
        request,
        'ratings/summary.html',
        {
            'stats': stats,
            'subject_summaries': subject_summaries,
            'recent_items': recent_items,
            'incomplete_count': incomplete_count,
            'top_items': top_items,
            'hot_items': hot_items,
            'total_list_entries': total_list_entries,
            'latest_lists': latest_lists,
            'top_users': top_users,
            'subject_count': subject_count,
        },
    )


def subject_detail(request, slug):
    subject = _active_subject(slug)
    items = services.items_by_recent_interaction(
        Item.objects.filter(subject=subject, is_deleted=False).select_related(
            'created_by'
        )
    )
    items_page = _paginate(request, items)
    item_rows = [
        {'item': item, 'summary': services.item_summary(item)}
        for item in items_page.object_list
    ]
    return render(
        request,
        'ratings/subject_detail.html',
        {
            'subject': subject,
            'item_rows': item_rows,
            'page_obj': items_page,
            'provider_info': providers.provider_info(subject),
        },
    )


def subject_categories(request, slug):
    subject = _active_subject(slug)
    categories = list(
        Category.objects.filter(subject=subject, is_deleted=False).select_related(
            'created_by'
        )
    )
    accepted_ids = services.accepted_category_ids(request.user, subject)
    if request.user.is_authenticated:
        categories.sort(
            key=lambda category: (
                category.created_by_id != request.user.pk,
                category.name.lower(),
                category.pk,
            )
        )
    else:
        categories.sort(key=lambda category: (category.name.lower(), category.pk))
    can_delete = services.user_can_delete(request.user)
    category_rows = [
        {
            'category': category,
            'can_edit': request.user.is_authenticated
            and (
                category.created_by_id == request.user.pk
                or request.user.is_superuser
            ),
            'can_delete': can_delete,
            'is_accepted': category.pk in accepted_ids,
        }
        for category in categories
    ]
    page_obj = _paginate(request, category_rows)
    primary_form = None
    primary_form_limited = False
    current_primary = None
    if request.user.is_authenticated:
        accepted_categories = services.accepted_categories_for(
            request.user, subject
        )
        current_primary = services.get_primary_category(request.user, subject)
        page_accepted_ids = [
            row['category'].pk
            for row in page_obj.object_list
            if row['is_accepted']
        ]
        primary_categories = accepted_categories.filter(
            pk__in=page_accepted_ids
        )
        if current_primary is not None:
            primary_categories = accepted_categories.filter(
                Q(pk__in=page_accepted_ids) | Q(pk=current_primary.pk)
            )
        if primary_categories.exists():
            primary_form = forms.PrimaryCategoryForm(
                subject=subject,
                user=request.user,
                categories=primary_categories,
            )
            primary_form_limited = (
                primary_categories.count() < accepted_categories.count()
            )
        has_accepted_categories = accepted_categories.exists()
    else:
        has_accepted_categories = False
    return render(
        request,
        'ratings/subject_categories.html',
        {
            'subject': subject,
            'category_rows': page_obj.object_list,
            'page_obj': page_obj,
            'primary_form': primary_form,
            'primary_form_limited': primary_form_limited,
            'has_accepted_categories': has_accepted_categories,
            'current_primary': current_primary,
        },
    )


@login_required
@require_POST
def set_primary(request, slug):
    subject = _active_subject(slug)
    form = forms.PrimaryCategoryForm(
        request.POST, subject=subject, user=request.user
    )
    if form.is_valid():
        try:
            services.set_primary_category(
                request.user, subject, form.cleaned_data['category']
            )
            messages.success(request, 'Primary category updated.')
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
    else:
        messages.error(request, 'Choose an active category for this subject.')
    return redirect(
        _safe_next(
            request, reverse('ratings:subject_categories', kwargs={'slug': slug})
        )
    )


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------


def item_detail(request, pk):
    item = _active_item(pk)
    provider_info = providers.provider_info(item.subject)
    if request.user.is_authenticated:
        category_queryset = services.accepted_categories_for(
            request.user, item.subject
        )
    else:
        category_queryset = Category.objects.filter(
            subject=item.subject, is_deleted=False
        )
    categories = list(category_queryset.select_related('created_by'))
    if request.user.is_authenticated:
        categories.sort(
            key=lambda category: (
                category.created_by_id != request.user.pk,
                category.name.lower(),
                category.pk,
            )
        )
    else:
        categories.sort(key=lambda category: (category.name.lower(), category.pk))
    displayed_category_ids = {category.pk for category in categories}
    ratings = services.active_ratings_for_item(item)
    summary = services.item_summary(item)

    user_ratings = {}
    if request.user.is_authenticated:
        for rating in ratings:
            if rating.user_id == request.user.pk:
                user_ratings[rating.category_id] = rating

    category_rows = []
    for category in categories:
        category_summary = summary['category_summaries'].get(
            category.pk, {'average': None, 'count': 0}
        )
        category_rows.append(
            {
                'category': category,
                'average': category_summary['average'],
                'count': category_summary['count'],
                'user_rating': user_ratings.get(category.pk),
                'can_edit_category': request.user.is_authenticated
                and (
                    category.created_by_id == request.user.pk
                    or request.user.is_superuser
                ),
                'can_delete_category': services.user_can_delete(request.user),
            }
        )
    category_page = _paginate(request, category_rows)

    rating_rows = [
        {
            'rating': rating,
            'can_edit': request.user.is_authenticated
            and (rating.user_id == request.user.pk or request.user.is_superuser),
        }
        for rating in ratings
        if rating.category_id in displayed_category_ids
    ]
    rating_row_count = len(rating_rows)
    rating_rows = rating_rows[: settings.LIST_PREVIEW_LIMIT]
    user_overall_rows = [
        {'user': user, 'overall': overall}
        for user, overall in summary['user_overalls'].items()
    ]
    user_overall_rows.sort(key=lambda row: row['overall'], reverse=True)
    user_overall_count = len(user_overall_rows)
    user_overall_rows = user_overall_rows[: settings.LIST_PREVIEW_LIMIT]

    user_lists = []
    user_lists_total = 0
    if request.user.is_authenticated:
        from lists.models import UserList

        user_lists_queryset = (
            UserList.objects.filter(
                owner=request.user, is_deleted=False
            ).order_by('name')
        )
        user_lists_total = user_lists_queryset.count()
        user_lists = list(user_lists_queryset[: settings.FORM_OPTION_LIMIT])

    return render(
        request,
        'ratings/item_detail.html',
        {
            'item': item,
            'category_rows': category_page.object_list,
            'page_obj': category_page,
            'rating_rows': rating_rows,
            'rating_row_count': rating_row_count,
            'summary': summary,
            'user_overall_rows': user_overall_rows,
            'user_overall_count': user_overall_count,
            'user_lists': user_lists,
            'user_lists_total': user_lists_total,
            'can_edit_item': request.user.is_authenticated
            and (
                item.created_by_id == request.user.pk or request.user.is_superuser
            ),
            'can_delete_item': services.user_can_delete(request.user),
            'provider_info': provider_info,
            'show_item_image': providers.supports_images(item.subject),
        },
    )


def item_table(request):
    subjects = list(
        Subject.objects.filter(is_deleted=False).order_by('name')
    )
    subject_slug = request.GET.get('subject', '').strip()
    subject_filter = next(
        (subject for subject in subjects if subject.slug == subject_slug),
        None,
    )
    items = Item.objects.filter(
        is_deleted=False, subject__is_deleted=False
    ).select_related('subject')
    if subject_filter is not None:
        items = items.filter(subject=subject_filter)
    item_list = list(items)
    activity_map = services.item_last_activity_map(item_list)
    rows = []
    for item in item_list:
        summary = services.item_summary(item)
        average = summary['overall']
        my_rating = None
        difference = None
        external_rating = item.external_rating
        external_difference = None
        if average is not None and external_rating is not None:
            external_difference = average - external_rating
        if request.user.is_authenticated:
            my_rating = summary['user_overalls'].get(request.user)
            if my_rating is not None and average is not None:
                difference = my_rating - average
        rows.append(
            {
                'item': item,
                'my_rating': my_rating,
                'average': average,
                'difference': difference,
                'external_rating': external_rating,
                'external_difference': external_difference,
                'rating_count': summary['rating_count'],
                'last_activity': activity_map.get(item.pk, item.updated_at),
            }
        )

    sort_options = (
        'item',
        'subject',
        'my',
        'average',
        'difference',
        'external_rating',
        'external_difference',
        'ratings',
        'activity',
    )
    sort = request.GET.get('sort', 'activity')
    if sort not in sort_options:
        sort = 'activity'
    direction = request.GET.get('dir')
    if direction not in ('asc', 'desc'):
        direction = 'asc' if sort in ('item', 'subject') else 'desc'
    sort_aria = 'ascending' if direction == 'asc' else 'descending'
    sort_marker = '▲' if direction == 'asc' else '▼'

    def sort_value(row):
        if sort == 'item':
            return row['item'].name.casefold()
        if sort == 'subject':
            return row['item'].subject.name.casefold()
        if sort == 'my':
            return row['my_rating']
        if sort == 'ratings':
            return row['rating_count']
        if sort == 'activity':
            return row['last_activity']
        return row[sort]

    with_value = [row for row in rows if sort_value(row) is not None]
    without_value = [row for row in rows if sort_value(row) is None]
    with_value.sort(key=sort_value, reverse=(direction == 'desc'))
    rows = with_value + without_value
    page_obj = _paginate(request, rows)

    sort_links = {}
    for key in sort_options:
        if key == sort:
            sort_links[key] = 'asc' if direction == 'desc' else 'desc'
        else:
            sort_links[key] = 'asc' if key in ('item', 'subject') else 'desc'

    return render(
        request,
        'ratings/item_table.html',
        {
            'rows': page_obj.object_list,
            'page_obj': page_obj,
            'subjects': subjects,
            'subject_filter': subject_filter,
            'sort': sort,
            'direction': direction,
            'sort_aria': sort_aria,
            'sort_marker': sort_marker,
            'sort_links': sort_links,
        },
    )


def item_history(request, pk):
    item = _active_item(pk)
    events = services.public_item_events(item)
    page_obj = _paginate(request, events)
    return render(
        request,
        'ratings/item_history.html',
        {'item': item, 'events': page_obj.object_list, 'page_obj': page_obj},
    )


@login_required
def item_create(request, slug):
    subject = _active_subject(slug)
    provider_info = providers.provider_info(subject)

    if request.method == 'POST':
        select_form = forms.ItemSelectForm(request.POST, subject=subject)
        search_form = forms.ItemSearchForm(request.POST, subject=subject)
        query = ''
        search_values = {}
        if search_form.is_valid():
            query = search_form.cleaned_data['query']
            search_values = search_form.search_values()
        if select_form.is_valid():
            selected = select_form.selected_result
            try:
                item = services.create_item(
                    request.user,
                    subject,
                    select_form.cleaned_data['name'],
                    selected['external_url'],
                    selected['external_id'],
                    selected['main_image_url'],
                    selected.get('external_rating'),
                )
            except ValidationError as error:
                _add_service_errors(select_form, error)
            else:
                messages.success(request, 'Item added.')
                return redirect(item)
        results, search_error = _search_results(
            request, subject, query, search_values
        )
        return render(
            request,
            'ratings/item_create.html',
            _item_create_context(
                subject,
                provider_info,
                search_form,
                select_form,
                query,
                search_values,
                results,
                search_error,
            ),
        )

    search_form = forms.ItemSearchForm(request.GET or None, subject=subject)
    query = ''
    search_values = {}
    if search_form.is_valid():
        query = search_form.cleaned_data['query']
        search_values = search_form.search_values()
    results, search_error = _search_results(
        request, subject, query, search_values
    )
    return render(
        request,
        'ratings/item_create.html',
        _item_create_context(
            subject,
            provider_info,
            search_form,
            forms.ItemSelectForm(subject=subject),
            query,
            search_values,
            results,
            search_error,
        ),
    )


@login_required
@require_POST
def item_create_incomplete(request, slug):
    subject = _active_subject(slug)
    if not providers.allows_incomplete(subject):
        raise Http404
    search_form = forms.ItemSearchForm(request.POST, subject=subject)
    target = reverse('ratings:item_create', kwargs={'slug': subject.slug})
    if not search_form.is_valid():
        messages.error(
            request, 'Enter a search term (maximum 200 characters).'
        )
        return redirect(target)
    query = search_form.cleaned_data['query']
    search_values = search_form.search_values()
    throttle_key = f'ratings:incomplete-item:{request.user.pk}'
    if cache.get(throttle_key):
        messages.error(
            request, 'Please wait a moment before adding another item.'
        )
        return redirect(target)
    cache.set(
        throttle_key,
        True,
        timeout=settings.INCOMPLETE_ITEM_THROTTLE_SECONDS,
    )
    try:
        item = services.create_incomplete_item(
            request.user, subject, query, **search_values
        )
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
        return redirect(
            f'{target}?{urlencode({"query": query, **search_values})}'
        )
    messages.success(request, 'Incomplete item created.')
    return redirect(item)


@login_required
def item_edit(request, pk):
    item = _active_item(pk)
    _ensure_editor(request.user, item.created_by_id)
    form = forms.ItemNameForm(
        request.POST or None, instance=item, subject=item.subject
    )
    if request.method == 'POST' and form.is_valid():
        try:
            services.update_item(request.user, item, form.cleaned_data['name'])
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'Item updated.')
            return redirect(item)
    return render(
        request,
        'ratings/item_form.html',
        {'form': form, 'subject': item.subject, 'item': item},
    )


@login_required
@require_POST
def item_delete(request, pk):
    item = _active_item(pk)
    services.soft_delete_item(request.user, item)
    messages.success(request, 'Item deleted.')
    return redirect(
        'ratings:subject_detail', slug=item.subject.slug
    )


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


@login_required
def category_create(request, slug):
    subject = _active_subject(slug)
    form = forms.CategoryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            category = services.create_category(
                request.user,
                subject,
                form.cleaned_data['name'],
                form.cleaned_data['weight'],
                form.cleaned_data['description'],
            )
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'Category created.')
            return redirect(
                f"{reverse('ratings:subject_categories', kwargs={'slug': slug})}"
                f"#category-{category.pk}"
            )
    return render(
        request,
        'ratings/category_form.html',
        {'form': form, 'subject': subject, 'category': None},
    )


@login_required
def category_edit(request, pk):
    category = _active_category(pk)
    _ensure_editor(request.user, category.created_by_id)
    form = forms.CategoryForm(request.POST or None, instance=category)
    if request.method == 'POST' and form.is_valid():
        try:
            services.update_category(
                request.user,
                category,
                form.cleaned_data['name'],
                form.cleaned_data['weight'],
                form.cleaned_data['description'],
            )
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'Category updated.')
            return redirect(
                f"{reverse('ratings:subject_categories', kwargs={'slug': category.subject.slug})}"
                f"#category-{category.pk}"
            )
    return render(
        request,
        'ratings/category_form.html',
        {'form': form, 'subject': category.subject, 'category': category},
    )


@login_required
@require_POST
def category_delete(request, pk):
    category = _active_category(pk)
    services.soft_delete_category(request.user, category)
    messages.success(request, 'Category deleted.')
    return redirect('ratings:subject_categories', slug=category.subject.slug)


@login_required
@require_POST
def category_copy(request, pk):
    category = _active_category(pk)
    try:
        copied = services.copy_category(request.user, category)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, 'Category copied.')
        return redirect(
            f"{reverse('ratings:subject_categories', kwargs={'slug': category.subject.slug})}"
            f"#category-{copied.pk}"
        )
    return redirect('ratings:subject_categories', slug=category.subject.slug)


@login_required
@require_POST
def category_toggle_accept(request, pk):
    category = _active_category(pk)
    try:
        accepted = services.toggle_accepted_category(request.user, category)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        if accepted:
            messages.success(request, 'Category added to your categories.')
        else:
            messages.success(request, 'Category removed from your categories.')
    return redirect(
        _safe_next(
            request,
            reverse(
                'ratings:subject_categories',
                kwargs={'slug': category.subject.slug},
            ),
        )
    )


def category_detail(request, pk):
    category = _active_category(pk)
    ratings = list(
        Rating.objects.filter(
            category=category,
            is_deleted=False,
            item__is_deleted=False,
            item__subject__is_deleted=False,
            rating_system__is_deleted=False,
        )
        .select_related(
            'user',
            'item',
            'item__subject',
            'rating_system',
            'frozen_version',
        )
        .order_by('-updated_at', '-pk')
    )
    stats = {
        'ratings': len(ratings),
        'items': len({rating.item_id for rating in ratings}),
        'average': (
            sum(rating.normalised_score for rating in ratings) / len(ratings)
            if ratings
            else None
        ),
    }
    ratings_page = _paginate(request, ratings)
    events = services.public_category_events(category)
    events_page = _paginate(request, events, page_param='events_page')
    is_accepted = False
    is_primary = False
    user_rating_systems = []
    if request.user.is_authenticated:
        is_accepted = category.pk in services.accepted_category_ids(
            request.user, category.subject
        )
        is_primary = (
            services.get_primary_category(request.user, category.subject)
            == category
        )
        user_rating_counts = dict(
            Rating.objects.filter(
                user=request.user,
                is_deleted=False,
                item__is_deleted=False,
                item__subject=category.subject,
                item__subject__is_deleted=False,
                category__is_deleted=False,
                rating_system__is_deleted=False,
            )
            .values('rating_system_id')
            .annotate(count=Count('pk'))
            .values_list('rating_system_id', 'count')
        )
        systems = (
            RatingSystem.objects.filter(
                pk__in=user_rating_counts.keys(), is_deleted=False
            )
            .select_related('owner')
            .order_by('name', 'pk')
        )
        user_rating_systems = [
            {
                'system': system,
                'rating_count': user_rating_counts.get(system.pk, 0),
            }
            for system in systems
        ]
    systems_page = _paginate(
        request, user_rating_systems, page_param='systems_page'
    )
    can_edit = request.user.is_authenticated and (
        category.created_by_id == request.user.pk or request.user.is_superuser
    )
    return render(
        request,
        'ratings/category_detail.html',
        {
            'category': category,
            'ratings': ratings_page.object_list,
            'page_obj': ratings_page,
            'stats': stats,
            'events': events_page.object_list,
            'events_page_obj': events_page,
            'is_accepted': is_accepted,
            'is_primary': is_primary,
            'user_rating_systems': systems_page.object_list,
            'systems_page_obj': systems_page,
            'can_edit': can_edit,
            'can_delete': services.user_can_delete(request.user),
        },
    )


# ---------------------------------------------------------------------------
# Rating systems
# ---------------------------------------------------------------------------


def rating_system_list(request):
    systems = list(
        RatingSystem.objects.filter(is_deleted=False)
        .select_related('owner')
        .order_by('name', 'pk')
    )
    can_delete = services.user_can_delete(request.user)
    rows = [
        {
            'system': system,
            'version': system.current_version,
            'can_edit': request.user.is_authenticated
            and (system.owner_id == request.user.pk or request.user.is_superuser),
            'can_delete': can_delete,
        }
        for system in systems
    ]
    page_obj = _paginate(request, rows)
    return render(
        request,
        'ratings/rating_system_list.html',
        {'rows': page_obj.object_list, 'page_obj': page_obj},
    )


def rating_system_detail(request, pk):
    system = _active_system(pk)
    versions = list(
        system.versions.filter(is_deleted=False)
        .prefetch_related('bands')
        .order_by('-major', '-minor')
    )
    versions_page = _paginate(request, versions)
    events = services.public_system_events(system)
    events_page = _paginate(request, events, page_param='events_page')
    return render(
        request,
        'ratings/rating_system_detail.html',
        {
            'system': system,
            'versions': versions_page.object_list,
            'page_obj': versions_page,
            'events': events_page.object_list,
            'events_page_obj': events_page,
            'can_edit': request.user.is_authenticated
            and (
                system.owner_id == request.user.pk or request.user.is_superuser
            ),
            'can_delete': services.user_can_delete(request.user),
        },
    )


@require_GET
def rating_system_guide(request):
    try:
        system_id = int(request.GET.get('system', ''))
    except (TypeError, ValueError):
        raise Http404
    system = get_object_or_404(
        RatingSystem.objects.select_related('owner'),
        pk=system_id,
        is_deleted=False,
    )
    version = None
    version_id = request.GET.get('version', '').strip()
    if version_id:
        try:
            version_id = int(version_id)
        except (TypeError, ValueError):
            raise Http404
        version = get_object_or_404(
            system.versions.filter(is_deleted=False),
            pk=version_id,
        )
    return render(
        request,
        'ratings/_rating_guide.html',
        {'guide': services.rating_guide(system, version)},
    )


def _rating_system_form_initial(system):
    if system is None:
        return []
    current = system.current_version
    if current is None or current.kind != RatingSystemVersion.Kind.RANGES:
        return []
    return [
        {
            'lower': services.format_number(band.lower),
            'upper': services.format_number(band.upper),
            'description': band.description,
        }
        for band in current.bands.order_by('lower', 'pk')
    ]


@login_required
def rating_system_create(request):
    if request.method == 'POST':
        form = forms.RatingSystemForm(request.POST)
        formset = forms.BandFormSet(request.POST, prefix='bands')
        show_bands = request.POST.get('kind') == RatingSystemVersion.Kind.RANGES
        if show_bands and not formset.is_valid():
            formset_valid = False
        else:
            formset_valid = True
        if form.is_valid() and formset_valid:
            kind = form.cleaned_data['kind']
            bands = _band_rows_from_formset(formset) if show_bands else []
            try:
                system = services.create_rating_system(
                    request.user,
                    form.cleaned_data['name'],
                    form.cleaned_data['max_value'],
                    kind,
                    form.cleaned_data['description'],
                    bands,
                )
            except ValidationError as error:
                _add_service_errors(form, error)
            else:
                messages.success(request, 'Rating system created.')
                return redirect(system)
    else:
        form = forms.RatingSystemForm()
        formset = forms.BandFormSet(prefix='bands')
        show_bands = (
            form.initial.get('kind', RatingSystemVersion.Kind.RANGES)
            == RatingSystemVersion.Kind.RANGES
        )
    return render(
        request,
        'ratings/rating_system_form.html',
        {
            'form': form,
            'formset': formset,
            'system': None,
            'show_bands': show_bands,
        },
    )


@login_required
def rating_system_edit(request, pk):
    system = _active_system(pk)
    _ensure_editor(request.user, system.owner_id)
    if request.method == 'POST':
        form = forms.RatingSystemForm(request.POST, instance=system)
        formset = forms.BandFormSet(request.POST, prefix='bands')
        show_bands = request.POST.get('kind') == RatingSystemVersion.Kind.RANGES
        if show_bands and not formset.is_valid():
            formset_valid = False
        else:
            formset_valid = True
        if form.is_valid() and formset_valid:
            kind = form.cleaned_data['kind']
            bands = _band_rows_from_formset(formset) if show_bands else []
            try:
                services.update_rating_system(
                    request.user,
                    system,
                    form.cleaned_data['name'],
                    kind,
                    form.cleaned_data['description'],
                    bands,
                )
            except ValidationError as error:
                _add_service_errors(form, error)
            else:
                messages.success(request, 'Rating system updated.')
                return redirect(system)
    else:
        form = forms.RatingSystemForm(instance=system)
        formset = forms.BandFormSet(
            prefix='bands', initial=_rating_system_form_initial(system)
        )
        show_bands = (
            form.initial.get('kind', RatingSystemVersion.Kind.RANGES)
            == RatingSystemVersion.Kind.RANGES
        )
    return render(
        request,
        'ratings/rating_system_form.html',
        {
            'form': form,
            'formset': formset,
            'system': system,
            'show_bands': show_bands,
        },
    )


@login_required
@require_POST
def rating_system_delete(request, pk):
    system = _active_system(pk)
    services.soft_delete_rating_system(request.user, system)
    messages.success(request, 'Rating system deleted.')
    return redirect('ratings:rating_system_list')


@login_required
@require_POST
def rating_system_copy(request, pk):
    system = _active_system(pk)
    try:
        copied = services.copy_rating_system(request.user, system)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
        return redirect(system)
    messages.success(request, 'Rating system copied.')
    return redirect(copied)


# ---------------------------------------------------------------------------
# Ratings
# ---------------------------------------------------------------------------


@login_required
def rate_item(request, item_pk, category_pk):
    item = _active_item(item_pk)
    category = get_object_or_404(
        Category,
        pk=category_pk,
        is_deleted=False,
        subject=item.subject,
    )
    existing = Rating.objects.filter(
        user=request.user, item=item, category=category, is_deleted=False
    ).first()
    if existing is not None:
        messages.info(request, 'Edit your existing rating below.')
        return redirect('ratings:rating_edit', pk=existing.pk)

    initial_system = services.last_used_system_for(request.user, category)
    form = forms.RatingForm(
        request.POST or None,
        user=request.user,
        item=item,
        category=category,
        initial_system=initial_system,
    )
    if request.method == 'POST' and form.is_valid():
        try:
            services.create_rating(
                request.user,
                item,
                category,
                form.cleaned_data['rating_system'],
                form.cleaned_data['score'],
                form.cleaned_data['frozen_version'],
            )
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'Rating saved.')
            return redirect(item)
    return render(
        request,
        'ratings/rating_form.html',
        {
            'form': form,
            'item': item,
            'category': category,
            'rating': None,
            'has_systems': RatingSystem.objects.filter(is_deleted=False).exists(),
            'system_versions': form.system_versions_map(),
            'guide': form.guide,
        },
    )


@login_required
def rating_edit(request, pk):
    rating = get_object_or_404(
        Rating.objects.select_related(
            'user', 'item', 'item__subject', 'category', 'rating_system', 'frozen_version'
        ),
        pk=pk,
        is_deleted=False,
    )
    if rating.item.is_deleted or rating.category.is_deleted:
        raise Http404
    if rating.item.subject.is_deleted or rating.category.subject.is_deleted:
        raise Http404
    _ensure_editor(request.user, rating.user_id)
    initial = {'score': rating.score}
    form = forms.RatingForm(
        request.POST or None,
        user=request.user,
        item=rating.item,
        category=rating.category,
        initial_system=rating.rating_system,
        initial_version=rating.frozen_version if rating.is_frozen else None,
        initial=initial,
    )
    if request.method == 'POST' and form.is_valid():
        try:
            services.update_rating(
                request.user,
                rating,
                form.cleaned_data['rating_system'],
                form.cleaned_data['score'],
                form.cleaned_data['frozen_version'],
            )
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'Rating updated.')
            return redirect(rating.item)
    return render(
        request,
        'ratings/rating_form.html',
        {
            'form': form,
            'item': rating.item,
            'category': rating.category,
            'rating': rating,
            'has_systems': RatingSystem.objects.filter(is_deleted=False).exists(),
            'system_versions': form.system_versions_map(),
            'guide': form.guide,
        },
    )


@login_required
@require_POST
def rating_delete(request, pk):
    rating = get_object_or_404(
        Rating.objects.select_related('item', 'category', 'user'),
        pk=pk,
        is_deleted=False,
    )
    item = rating.item
    services.soft_delete_rating(request.user, rating)
    messages.success(request, 'Rating deleted.')
    return redirect(item)


# ---------------------------------------------------------------------------
# Users and accounts
# ---------------------------------------------------------------------------


def user_public(request, username):
    user = get_object_or_404(User, username=username, is_active=True)
    from lists import services as list_services
    from lists.models import UserList

    active_ratings = Rating.objects.filter(
        user=user,
        is_deleted=False,
        item__is_deleted=False,
        item__subject__is_deleted=False,
        category__is_deleted=False,
        rating_system__is_deleted=False,
    )
    stats = {
        'ratings': active_ratings.count(),
        'items': active_ratings.values('item_id').distinct().count(),
        'lists': UserList.objects.filter(
            owner=user, is_deleted=False
        ).count(),
    }
    ratings = list(
        active_ratings.select_related(
            'item', 'item__subject', 'category', 'rating_system'
        )
        .order_by('-updated_at')[: settings.LIST_PREVIEW_LIMIT]
    )
    user_lists_queryset = (
        UserList.objects.filter(owner=user, is_deleted=False)
        .annotate(
            active_item_count=Count(
                'entries',
                filter=Q(
                    entries__is_deleted=False,
                    entries__item__is_deleted=False,
                ),
                distinct=True,
            )
        )
        .order_by('-updated_at', 'pk')
    )
    user_lists_page = _paginate(
        request, list(user_lists_queryset), page_param='lists_page'
    )
    return render(
        request,
        'ratings/user_public.html',
        {
            'profile_user': user,
            'ratings': ratings,
            'stats': stats,
            'user_lists': user_lists_page.object_list,
            'lists_page_obj': user_lists_page,
            'top_lists': list_services.user_top_lists_by_subject(
                user,
                limit=5,
                max_subjects=settings.SUBJECT_DISPLAY_LIMIT,
            ),
            'recent_events': services.public_user_events(user)[
                : settings.LIST_PREVIEW_LIMIT
            ],
        },
    )


def user_history(request, username):
    user = get_object_or_404(User, username=username, is_active=True)
    events = services.public_user_events(user)
    page_obj = _paginate(request, events)
    return render(
        request,
        'ratings/user_history.html',
        {
            'profile_user': user,
            'events': page_obj.object_list,
            'page_obj': page_obj,
        },
    )


def register(request):
    if request.method == 'POST':
        form = forms.RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Welcome to RateEverything.')
            return redirect('ratings:home')
    else:
        form = forms.RegistrationForm()
    return render(request, 'ratings/register.html', {'form': form})


@login_required
def profile_edit(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    form = forms.ProfileForm(request.POST or None, instance=profile)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Profile updated.')
        return redirect('ratings:profile_edit')
    return render(request, 'ratings/profile_edit.html', {'form': form})
