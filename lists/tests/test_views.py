from decimal import Decimal

from django.urls import reverse

from ratings import services as rating_services
from ratings.tests.base import AppTestCase

from lists import services
from lists.models import ListItem, UserList


class ListsViewTests(AppTestCase):
    def test_public_list_pages_render(self):
        user_list = services.create_list(self.alice, 'Favourites')
        services.add_item(self.alice, user_list, self.jaws)
        urls = [
            reverse('lists:home'),
            reverse('lists:top'),
            reverse('lists:user_top', args=['alice']),
            user_list.get_absolute_url(),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_anonymous_cannot_create_list(self):
        response = self.client.get(reverse('lists:list_create'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_create_edit_delete_list_views(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('lists:list_create'),
            {'name': 'Favourites', 'description': 'Test list'},
        )
        user_list = UserList.objects.get(name='Favourites')
        self.assertRedirects(response, user_list.get_absolute_url())
        response = self.client.post(
            reverse('lists:list_edit', args=[user_list.pk]),
            {'name': 'Renamed', 'description': 'Updated'},
        )
        self.assertRedirects(response, user_list.get_absolute_url())
        user_list.refresh_from_db()
        self.assertEqual(user_list.name, 'Renamed')
        response = self.client.post(
            reverse('lists:list_delete', args=[user_list.pk])
        )
        self.assertRedirects(response, reverse('lists:home'))
        user_list.refresh_from_db()
        self.assertTrue(user_list.is_deleted)
        self.assertEqual(
            self.client.get(user_list.get_absolute_url()).status_code, 404
        )

    def test_add_and_remove_item_views(self):
        user_list = services.create_list(self.alice, 'Favourites')
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('lists:add_item'),
            {
                'list': user_list.pk,
                'item': self.jaws.pk,
                'next': user_list.get_absolute_url(),
            },
        )
        self.assertRedirects(response, user_list.get_absolute_url())
        self.assertTrue(
            ListItem.objects.filter(
                user_list=user_list, item=self.jaws, is_deleted=False
            ).exists()
        )
        response = self.client.get(user_list.get_absolute_url())
        self.assertContains(response, 'Jaws 1993')
        response = self.client.post(
            reverse(
                'lists:list_remove_item',
                args=[user_list.pk, self.jaws.pk],
            ),
            {'next': user_list.get_absolute_url()},
        )
        self.assertRedirects(response, user_list.get_absolute_url())
        self.assertFalse(
            ListItem.objects.filter(
                user_list=user_list, item=self.jaws, is_deleted=False
            ).exists()
        )

    def test_add_to_list_from_item_page(self):
        user_list = services.create_list(self.alice, 'Favourites')
        self.client.force_login(self.alice)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(response, 'Add to list')
        response = self.client.post(
            reverse('lists:add_item'),
            {
                'list': user_list.pk,
                'item': self.jaws.pk,
                'next': self.jaws.get_absolute_url(),
            },
        )
        self.assertRedirects(response, self.jaws.get_absolute_url())
        self.assertTrue(
            ListItem.objects.filter(
                user_list=user_list, item=self.jaws, is_deleted=False
            ).exists()
        )

    def test_non_owner_cannot_manage_list(self):
        user_list = services.create_list(self.alice, 'Favourites')
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.get(
                reverse('lists:list_edit', args=[user_list.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('lists:list_delete', args=[user_list.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('lists:add_item'),
                {'list': user_list.pk, 'item': self.jaws.pk},
            ).status_code,
            403,
        )

    def test_top_pages_show_rankings(self):
        rating_services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        response = self.client.get(reverse('lists:top'))
        self.assertContains(response, 'Jaws 1993')
        self.assertContains(response, 'Top items — all users')
        response = self.client.get(
            reverse('lists:user_top', args=['alice'])
        )
        self.assertContains(response, 'Jaws 1993')
        response = self.client.get(reverse('lists:home'))
        self.assertContains(response, 'Top lists across all users')
        self.assertContains(response, 'Jaws 1993')
