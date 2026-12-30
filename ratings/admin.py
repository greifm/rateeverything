from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from . import providers, services
from .models import (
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
    UserProfile,
)

admin.site.site_header = 'RateEverything admin'
admin.site.site_title = 'RateEverything admin'


class SuperuserOnlyAdminMixin:
    """Keep private profile data and subject maintenance to superusers."""

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


class SoftDeleteAdmin(admin.ModelAdmin):
    actions = ['restore_selected']
    readonly_fields = ('created_at', 'updated_at')

    def has_delete_permission(self, request, obj=None):
        # Deletion is always a soft delete performed by marking is_deleted.
        return False

    def restore_object(self, actor, obj):
        obj.is_deleted = False
        obj.save(update_fields=['is_deleted', 'updated_at'])
        return obj

    @admin.action(description='Restore selected soft-deleted records')
    def restore_selected(self, request, queryset):
        restored = 0
        for obj in queryset.filter(is_deleted=True):
            try:
                self.restore_object(request.user, obj)
            except (ValidationError, IntegrityError) as error:
                self.message_user(
                    request,
                    f'Could not restore {obj}: {error}',
                    messages.ERROR,
                )
                continue
            restored += 1
        self.message_user(
            request,
            f'Restored {restored} record(s).',
            messages.SUCCESS,
        )


class ReadOnlyContentAdmin(SoftDeleteAdmin):
    """Content is edited through audited app workflows; admin restores only."""

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)


@admin.register(UserProfile)
class UserProfileAdmin(SuperuserOnlyAdminMixin, SoftDeleteAdmin):
    list_display = ('user', 'country', 'state', 'is_deleted')
    search_fields = ('user__username',)
    list_filter = ('is_deleted',)


class SubjectAdminForm(forms.ModelForm):
    provider = forms.ChoiceField(
        required=False,
        label='Search provider',
        help_text=(
            'Choose a provider declared in ratings/providers.py. A subject '
            'only needs a provider key to use its search and item checks.'
        ),
    )

    class Meta:
        model = Subject
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [('', 'None')]
        choices.extend(
            (spec.key, f'{spec.name} ({spec.subject_type})')
            for spec in providers.provider_specs()
        )
        current = self.instance.provider if self.instance else ''
        known_keys = {key for key, label in choices}
        if current and current not in known_keys:
            choices.append((current, f'{current} (unregistered provider)'))
        self.fields['provider'].choices = choices


@admin.register(Subject)
class SubjectAdmin(SuperuserOnlyAdminMixin, SoftDeleteAdmin):
    form = SubjectAdminForm
    list_display = ('name', 'slug', 'external_database_name', 'provider', 'is_deleted')
    search_fields = ('name', 'slug', 'external_database_name')
    list_filter = ('is_deleted', 'provider')
    prepopulated_fields = {'slug': ('name',)}

    def get_readonly_fields(self, request, obj=None):
        return ('created_at', 'updated_at', 'is_deleted')


@admin.register(Item)
class ItemAdmin(ReadOnlyContentAdmin):
    list_display = (
        'name',
        'subject',
        'external_id',
        'is_incomplete',
        'created_by',
        'is_deleted',
    )
    search_fields = ('name', 'external_id', 'created_by__username')
    list_filter = ('subject', 'is_incomplete', 'is_deleted')
    list_select_related = ('subject', 'created_by')

    def restore_object(self, actor, obj):
        return services.restore_item(actor, obj)


@admin.register(Category)
class CategoryAdmin(ReadOnlyContentAdmin):
    list_display = ('name', 'subject', 'weight', 'created_by', 'is_deleted')
    search_fields = ('name', 'created_by__username')
    list_filter = ('subject', 'is_deleted')
    list_select_related = ('subject', 'created_by')

    def restore_object(self, actor, obj):
        return services.restore_category(actor, obj)


@admin.register(CategorySelection)
class CategorySelectionAdmin(ReadOnlyContentAdmin):
    list_display = ('user', 'category', 'is_deleted')
    search_fields = ('user__username', 'category__name')
    list_filter = ('is_deleted',)
    list_select_related = ('user', 'category')


@admin.register(RatingSystem)
class RatingSystemAdmin(ReadOnlyContentAdmin):
    list_display = ('name', 'owner', 'max_value', 'is_deleted')
    search_fields = ('name', 'owner__username')
    list_filter = ('is_deleted',)
    list_select_related = ('owner',)

    def restore_object(self, actor, obj):
        return services.restore_rating_system(actor, obj)


@admin.register(RatingSystemVersion)
class RatingSystemVersionAdmin(ReadOnlyContentAdmin):
    list_display = ('rating_system', 'label', 'kind', 'created_by', 'is_deleted')
    search_fields = ('rating_system__name',)
    list_filter = ('kind', 'is_deleted')
    list_select_related = ('rating_system', 'created_by')


@admin.register(RatingBand)
class RatingBandAdmin(ReadOnlyContentAdmin):
    list_display = ('version', 'lower', 'upper', 'description', 'is_deleted')
    list_filter = ('is_deleted',)
    list_select_related = ('version', 'version__rating_system')


@admin.register(Rating)
class RatingAdmin(ReadOnlyContentAdmin):
    list_display = (
        'user',
        'item',
        'category',
        'score',
        'rating_system',
        'is_frozen',
        'is_deleted',
    )
    search_fields = ('user__username', 'item__name', 'category__name')
    list_filter = ('is_deleted', 'rating_system')
    list_select_related = ('user', 'item', 'category', 'rating_system')

    @admin.display(boolean=True, description='Frozen version')
    def is_frozen(self, obj):
        return obj.is_frozen

    def restore_object(self, actor, obj):
        return services.restore_rating(actor, obj)


@admin.register(PrimaryCategory)
class PrimaryCategoryAdmin(ReadOnlyContentAdmin):
    list_display = ('user', 'subject', 'category', 'is_deleted')
    search_fields = ('user__username', 'subject__name', 'category__name')
    list_filter = ('subject', 'is_deleted')
    list_select_related = ('user', 'subject', 'category')


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = (
        'created_at',
        'action',
        'entity_type',
        'entity_id',
        'actor',
        'summary',
    )
    list_filter = ('action', 'entity_type')
    search_fields = ('summary', 'actor__username')
    readonly_fields = tuple(field.name for field in AuditEvent._meta.fields)
    list_select_related = (
        'actor',
        'item',
        'category',
        'user_list',
        'rating',
        'rating_system',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
