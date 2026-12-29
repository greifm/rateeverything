from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from ratings.models import Item, SoftDeleteModel


class UserList(SoftDeleteModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='item_lists',
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    items = models.ManyToManyField(
        Item,
        through='ListItem',
        related_name='user_lists',
    )

    class Meta:
        ordering = ['-updated_at', 'pk']

    def __str__(self):
        return f'{self.name} (by {self.owner.username})'

    def get_absolute_url(self):
        return reverse('lists:list_detail', kwargs={'pk': self.pk})


class ListItem(SoftDeleteModel):
    user_list = models.ForeignKey(
        UserList,
        on_delete=models.CASCADE,
        related_name='entries',
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name='list_entries',
    )

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['user_list', 'item'],
                condition=Q(is_deleted=False),
                name='one_active_entry_per_list_item',
            ),
        ]

    def __str__(self):
        return f'{self.item} in {self.user_list}'
