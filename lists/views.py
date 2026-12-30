from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ratings import services as rating_services
from ratings.models import Item, Subject

from . import services
from .forms import UserListForm
from .models import UserList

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


def _safe_next(request, fallback):
    next_url = request.POST.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback


def _active_list(pk):
    return get_object_or_404(
        UserList.objects.select_related('owner'),
        pk=pk,
        is_deleted=False,
    )


def _ensure_owner(user, owner_id):
    if not (user.is_superuser or user.pk == owner_id):
        raise PermissionDenied


def _annotated_lists(queryset):
    return queryset.annotate(
        active_item_count=Count(
            'entries',
            filter=Q(
                entries__is_deleted=False,
                entries__item__is_deleted=False,
            ),
            distinct=True,
        )
    )


def _paginate(request, items, page_param='page'):
    return Paginator(items, settings.LIST_PAGE_SIZE).get_page(
        request.GET.get(page_param)
    )


def list_home(request):
    my_lists = []
    my_lists_page = None
    if request.user.is_authenticated:
        my_lists_queryset = _annotated_lists(
            UserList.objects.filter(
                owner=request.user, is_deleted=False
            ).select_related('owner')
        ).order_by('-updated_at', 'pk')
        my_lists_page = _paginate(
            request, my_lists_queryset, page_param='my_lists_page'
        )
        my_lists = my_lists_page.object_list
    public_lists_page = _paginate(
        request,
        _annotated_lists(
            UserList.objects.filter(is_deleted=False).select_related('owner')
        ).order_by('-updated_at', 'pk'),
        page_param='public_lists_page',
    )
    top_items = services.global_top_items(limit=10)
    subjects_queryset = Subject.objects.filter(is_deleted=False).order_by('name')
    subject_count = subjects_queryset.count()
    subjects = list(subjects_queryset[: settings.SUBJECT_DISPLAY_LIMIT])
    subject_lists = [
        {
            'subject': subject,
            'items': services.global_top_items(subject=subject, limit=5),
        }
        for subject in subjects
    ]
    return render(
        request,
        'lists/home.html',
        {
            'my_lists': my_lists,
            'my_lists_page_obj': my_lists_page,
            'public_lists': public_lists_page.object_list,
            'public_lists_page_obj': public_lists_page,
            'top_items': top_items,
            'subject_lists': subject_lists,
            'subject_count': subject_count,
        },
    )


def list_top(request):
    subjects_queryset = Subject.objects.filter(is_deleted=False).order_by('name')
    subject_count = subjects_queryset.count()
    subjects = list(subjects_queryset[: settings.SUBJECT_DISPLAY_LIMIT])
    return render(
        request,
        'lists/top.html',
        {
            'global_top': services.global_top_items(limit=20),
            'subject_lists': [
                {
                    'subject': subject,
                    'items': services.global_top_items(
                        subject=subject, limit=10
                    ),
                }
                for subject in subjects
            ],
            'top_users': services.users_with_ratings(limit=30),
            'subject_count': subject_count,
        },
    )


def user_top(request, username):
    profile_user = get_object_or_404(User, username=username, is_active=True)
    return render(
        request,
        'lists/user_top.html',
        {
            'profile_user': profile_user,
            'top_items': services.user_top_items(profile_user, limit=10),
            'subject_lists': services.user_top_lists_by_subject(
                profile_user,
                limit=5,
                max_subjects=settings.SUBJECT_DISPLAY_LIMIT,
            ),
        },
    )


@login_required
def list_create(request):
    form = UserListForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            user_list = services.create_list(
                request.user,
                form.cleaned_data['name'],
                form.cleaned_data['description'],
            )
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'List created.')
            return redirect(user_list)
    return render(
        request,
        'lists/list_form.html',
        {'form': form, 'user_list': None},
    )


@login_required
def list_edit(request, pk):
    user_list = _active_list(pk)
    _ensure_owner(request.user, user_list.owner_id)
    form = UserListForm(request.POST or None, instance=user_list)
    if request.method == 'POST' and form.is_valid():
        try:
            services.update_list(
                request.user,
                user_list,
                form.cleaned_data['name'],
                form.cleaned_data['description'],
            )
        except ValidationError as error:
            _add_service_errors(form, error)
        else:
            messages.success(request, 'List updated.')
            return redirect(user_list)
    return render(
        request,
        'lists/list_form.html',
        {'form': form, 'user_list': user_list},
    )


@login_required
@require_POST
def list_delete(request, pk):
    user_list = _active_list(pk)
    services.soft_delete_list(request.user, user_list)
    messages.success(request, 'List deleted.')
    return redirect('lists:home')


def list_detail(request, pk):
    user_list = _active_list(pk)
    entries = list(services.active_entries(user_list))
    entries_page = _paginate(request, entries)
    rows = [
        {
            'entry': entry,
            'item': entry.item,
            'summary': rating_services.item_summary(entry.item),
        }
        for entry in entries_page.object_list
    ]
    can_edit = request.user.is_authenticated and (
        user_list.owner_id == request.user.pk or request.user.is_superuser
    )
    available_items = []
    available_item_count = 0
    add_query = ''
    if can_edit:
        taken_item_ids = [entry.item_id for entry in entries]
        available_queryset = Item.objects.filter(
            is_deleted=False, subject__is_deleted=False
        ).exclude(pk__in=taken_item_ids)
        add_query = request.GET.get('add_q', '').strip()
        if add_query:
            available_queryset = available_queryset.filter(
                Q(name__icontains=add_query)
                | Q(subject__name__icontains=add_query)
            )
        available_item_count = available_queryset.count()
        available_items = list(
            available_queryset.select_related('subject')
            .order_by('name', 'pk')[: settings.LIST_PAGE_SIZE]
        )
    return render(
        request,
        'lists/list_detail.html',
        {
            'user_list': user_list,
            'rows': rows,
            'page_obj': entries_page,
            'available_items': available_items,
            'available_item_count': available_item_count,
            'add_query': add_query,
            'can_edit': can_edit,
        },
    )


@login_required
@require_POST
def list_add_item(request):
    list_id = request.POST.get('list')
    item_id = request.POST.get('item')
    if not list_id or not item_id:
        messages.error(request, 'Choose a list and an item.')
        return redirect(list_home)
    user_list = get_object_or_404(
        UserList.objects.select_related('owner'),
        pk=list_id,
        is_deleted=False,
    )
    item = get_object_or_404(Item, pk=item_id, is_deleted=False)
    try:
        services.add_item(request.user, user_list, item)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(
            request, f'Added "{item.name}" to "{user_list.name}".'
        )
    return redirect(
        _safe_next(request, user_list.get_absolute_url())
    )


@login_required
@require_POST
def list_remove_item(request, list_pk, item_pk):
    user_list = _active_list(list_pk)
    item = get_object_or_404(Item, pk=item_pk)
    services.remove_item(request.user, user_list, item)
    messages.success(request, f'Removed "{item.name}" from the list.')
    return redirect(
        _safe_next(request, user_list.get_absolute_url())
    )
