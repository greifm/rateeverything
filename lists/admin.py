from django.contrib import admin

from ratings.admin import ReadOnlyContentAdmin

from .models import ListItem, UserList


@admin.register(UserList)
class UserListAdmin(ReadOnlyContentAdmin):
    list_display = ('name', 'owner', 'is_deleted', 'updated_at')
    search_fields = ('name', 'owner__username')
    list_filter = ('is_deleted',)
    list_select_related = ('owner',)


@admin.register(ListItem)
class ListItemAdmin(ReadOnlyContentAdmin):
    list_display = ('user_list', 'item', 'is_deleted', 'created_at')
    search_fields = ('user_list__name', 'item__name')
    list_filter = ('is_deleted',)
    list_select_related = ('user_list', 'item')
