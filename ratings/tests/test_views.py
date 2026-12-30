from datetime import timedelta
from decimal import Decimal
import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from lists import services as list_services
from ratings import services
from ratings.models import Category, Item, Rating, RatingSystem, Subject

from .base import AppTestCase

User = get_user_model()


class PublicViewTests(AppTestCase):
    def test_public_pages_render(self):
        urls = [
            reverse('ratings:home'),
            reverse('ratings:subject_detail', args=['movie']),
            reverse('ratings:subject_detail', args=['cafe']),
            reverse('ratings:subject_categories', args=['movie']),
            reverse('ratings:subject_categories', args=['cafe']),
            reverse('ratings:item_detail', args=[self.jaws.pk]),
            reverse('ratings:item_history', args=[self.jaws.pk]),
            reverse('ratings:rating_system_list'),
            reverse('ratings:rating_system_detail', args=[self.range_system.pk]),
            reverse('ratings:user_public', args=['alice']),
            reverse('ratings:user_history', args=['alice']),
            reverse('login'),
            reverse('ratings:register'),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_theme_toggle_markup(self):
        response = self.client.get(reverse('ratings:home'))
        self.assertContains(response, 'data-theme="light"')
        self.assertContains(response, reverse('ratings:toggle_theme'))
        self.assertContains(response, 'class="theme-toggle"')
        self.assertContains(response, 'class="icon-sun"')
        self.assertContains(response, 'class="icon-moon"')
        self.assertContains(response, 'Switch to dark mode')
        self.assertContains(response, 'ratings/style.css?v=')

    def test_mobile_navigation_toggle_markup(self):
        response = self.client.get(reverse('ratings:home'))
        self.assertContains(response, 'id="nav-toggle"')
        self.assertContains(
            response, 'aria-controls="primary-nav account-nav"'
        )
        self.assertContains(response, 'aria-expanded="false"')
        self.assertContains(response, 'id="primary-nav"')
        self.assertContains(response, 'id="account-nav"')

    def test_footer_attributes_only_active_subject_providers(self):
        response = self.client.get(reverse('ratings:home'))
        self.assertContains(response, 'Movie search via')
        self.assertContains(response, 'TMDB')
        self.assertContains(response, 'Cafe search data ©')
        self.assertContains(response, 'OpenStreetMap contributors')
        self.cafe.is_deleted = True
        self.cafe.save(update_fields=['is_deleted', 'updated_at'])
        response = self.client.get(reverse('ratings:home'))
        self.assertContains(response, 'Movie search via')
        self.assertNotContains(response, 'OpenStreetMap contributors')

    def test_security_headers_and_content_security_policy(self):
        response = self.client.get(reverse('ratings:home'))
        csp = response['Content-Security-Policy']
        self.assertIn("default-src 'self'", csp)
        self.assertIn("img-src 'self' https://image.tmdb.org data:", csp)
        nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
        self.assertContains(response, f'<script nonce="{nonce}">')
        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Referrer-Policy'], 'same-origin')
        self.assertIn('camera=()', response['Permissions-Policy'])
        self.assertContains(response, 'class="skip-link"')
        self.assertContains(response, 'id="main"')

    def test_theme_toggle_view_defaults_light_and_persists_dark(self):
        home_url = reverse('ratings:home')
        response = self.client.get(home_url)
        self.assertContains(response, 'data-theme="light"')
        response = self.client.post(
            reverse('ratings:toggle_theme'), {'next': home_url}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], home_url)
        self.assertEqual(
            response.cookies['rateeverything_theme'].value, 'dark'
        )
        self.assertTrue(response.cookies['rateeverything_theme']['httponly'])
        response = self.client.get(home_url)
        self.assertContains(response, 'data-theme="dark"')
        self.assertContains(response, 'Switch to light mode')
        response = self.client.post(
            reverse('ratings:toggle_theme'), {'next': home_url}
        )
        self.assertEqual(
            response.cookies['rateeverything_theme'].value, 'light'
        )
        response = self.client.get(home_url)
        self.assertContains(response, 'data-theme="light"')
        self.assertContains(response, 'Switch to dark mode')

    def test_external_reference_url_is_rendered_as_provider_link(self):
        item = services.create_item(
            self.alice,
            self.movie,
            'Secret Reference Film',
            'https://secret.example.invalid/title/987',
        )
        response = self.client.get(item.get_absolute_url())
        self.assertContains(response, 'Secret Reference Film')
        self.assertContains(
            response,
            (
                '<a href="https://secret.example.invalid/title/987" '
                'target="_blank" rel="noopener noreferrer">TMDB</a>'
            ),
        )
        html = response.content.decode()
        self.assertLess(
            html.index('History</a>'), html.index('secret.example.invalid')
        )

    def test_inactive_user_history_is_not_public(self):
        self.bob.is_active = False
        self.bob.save(update_fields=['is_active'])
        self.assertEqual(
            self.client.get(
                reverse('ratings:user_public', args=['bob'])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse('ratings:user_history', args=['bob'])
            ).status_code,
            404,
        )

    def test_soft_deleted_item_returns_404(self):
        services.soft_delete_item(self.alice, self.jaws)
        self.assertEqual(
            self.client.get(self.jaws.get_absolute_url()).status_code, 404
        )
        self.assertEqual(
            self.client.get(
                reverse('ratings:item_history', args=[self.jaws.pk])
            ).status_code,
            404,
        )

    def test_anonymous_writes_redirect_to_login(self):
        url = reverse('ratings:item_create', args=['movie'])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])
        before = Item.objects.count()
        response = self.client.post(
            url,
            {
                'name': 'Anonymous Film',
                'external_url': 'https://example.com/anon',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Item.objects.count(), before)

    def test_history_shows_active_rating_events(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        response = self.client.get(
            reverse('ratings:item_history', args=[self.jaws.pk])
        )
        self.assertContains(response, 'Rated Story')
        self.assertContains(response, 'Added &quot;Jaws 1993&quot; to Movie')

    def test_history_hides_soft_deleted_rating_events(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        services.soft_delete_rating(self.alice, rating)
        response = self.client.get(
            reverse('ratings:item_history', args=[self.jaws.pk])
        )
        self.assertNotContains(response, 'Rated Story')
        response = self.client.get(
            reverse('ratings:user_history', args=['alice'])
        )
        self.assertNotContains(response, 'Rated Story')

    def test_history_hides_soft_deleted_item_activity(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        services.soft_delete_item(self.alice, self.jaws)
        response = self.client.get(
            reverse('ratings:user_history', args=['alice'])
        )
        self.assertNotContains(response, 'Rated Story')
        self.assertNotContains(response, 'Jaws 1993')

    def test_subject_page_orders_items_by_recent_activity(self):
        now = timezone.now()
        other = services.create_item(
            self.bob, self.movie, 'Aaa Older', 'https://example.com/aaa'
        )
        Item.objects.filter(pk=self.jaws.pk).update(
            created_at=now - timedelta(hours=3),
            updated_at=now - timedelta(hours=3),
        )
        Item.objects.filter(pk=other.pk).update(
            created_at=now - timedelta(hours=5),
            updated_at=now - timedelta(hours=5),
        )
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        Rating.objects.filter(pk=rating.pk).update(
            updated_at=now - timedelta(minutes=5)
        )
        response = self.client.get(
            reverse('ratings:subject_detail', args=['movie'])
        )
        names = [
            row['item'].name for row in response.context['item_rows']
        ]
        self.assertEqual(names[:2], ['Jaws 1993', 'Aaa Older'])

    def test_home_recent_items_ordered_by_recent_activity(self):
        now = timezone.now()
        other = services.create_item(
            self.bob, self.movie, 'Aaa Older', 'https://example.com/aaa'
        )
        Item.objects.filter(pk=self.jaws.pk).update(
            created_at=now - timedelta(hours=3),
            updated_at=now - timedelta(hours=3),
        )
        Item.objects.filter(pk=other.pk).update(
            created_at=now - timedelta(hours=5),
            updated_at=now - timedelta(hours=5),
        )
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        Rating.objects.filter(pk=rating.pk).update(
            updated_at=now - timedelta(minutes=5)
        )
        response = self.client.get(reverse('ratings:home'))
        names = [item.name for item in response.context['recent_items']]
        self.assertEqual(names[:2], ['Jaws 1993', 'Aaa Older'])

    def test_home_dashboard_has_hot_and_top_lists(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        response = self.client.get(reverse('ratings:home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['hot_subject'].slug, 'movie')
        self.assertEqual(
            response.context['hot_items'][0]['item'].name, 'Jaws 1993'
        )
        by_subject = {
            row['subject'].slug: row['items']
            for row in response.context['top_by_subject']
        }
        self.assertEqual(
            [row['item'].name for row in by_subject['movie']],
            ['Jaws 1993'],
        )
        self.assertEqual(response.context['stats']['ratings'], 1)
        self.assertContains(response, 'Hottest items')
        self.assertContains(response, 'Hot subject: Movie')
        self.assertContains(response, 'Top 5 by subject')
        self.assertContains(response, 'Recent changes')
        self.assertContains(response, 'id="activity-feed"')

    def test_recent_activity_fragment(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        response = self.client.get(
            reverse('ratings:recent_activity_fragment')
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rated Story on &quot;Jaws 1993&quot;')

    def test_home_summary_boxes_link_to_summary_at_bottom(self):
        summary_url = reverse('ratings:summary')
        response = self.client.get(reverse('ratings:home'))
        html = response.content.decode()
        for anchor in ('items', 'ratings', 'lists', 'users'):
            self.assertContains(response, f'href="{summary_url}#{anchor}"')
        self.assertLess(html.index('Recent changes'), html.index('Site summary'))
        self.assertLess(html.index('Site summary'), html.index('</main>'))

    def test_summary_page_sections_and_data(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        user_list = list_services.create_list(self.alice, 'Favourites')
        list_services.add_item(self.alice, user_list, self.jaws)
        services.create_incomplete_item(
            self.alice, self.cafe, 'runyeh coffee', 'heathridge'
        )
        response = self.client.get(reverse('ratings:summary'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['stats']['ratings'], 1)
        self.assertEqual(response.context['stats']['lists'], 1)
        self.assertEqual(response.context['incomplete_count'], 1)
        for anchor in ('items', 'ratings', 'lists', 'users'):
            self.assertContains(response, f'id="{anchor}"')
        self.assertContains(response, 'Runyeh Coffee, Heathridge')
        self.assertContains(response, 'Favourites')
        self.assertContains(response, 'alice')
        self.assertContains(response, 'INCOMPLETE')


class PermissionViewTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.bob)

    def test_non_owner_cannot_edit_or_delete_item(self):
        self.assertEqual(
            self.client.get(
                reverse('ratings:item_edit', args=[self.jaws.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('ratings:item_delete', args=[self.jaws.pk])
            ).status_code,
            403,
        )
        self.jaws.refresh_from_db()
        self.assertFalse(self.jaws.is_deleted)

    def test_non_owner_cannot_edit_or_delete_category(self):
        self.assertEqual(
            self.client.get(
                reverse('ratings:category_edit', args=[self.story.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('ratings:category_delete', args=[self.story.pk])
            ).status_code,
            403,
        )
        self.story.refresh_from_db()
        self.assertFalse(self.story.is_deleted)

    def test_non_owner_cannot_edit_or_delete_rating_system(self):
        self.assertEqual(
            self.client.get(
                reverse('ratings:rating_system_edit', args=[self.range_system.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('ratings:rating_system_delete', args=[self.range_system.pk])
            ).status_code,
            403,
        )
        self.range_system.refresh_from_db()
        self.assertFalse(self.range_system.is_deleted)

    def test_non_owner_cannot_edit_or_delete_rating(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        self.assertEqual(
            self.client.get(
                reverse('ratings:rating_edit', args=[rating.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('ratings:rating_delete', args=[rating.pk])
            ).status_code,
            403,
        )
        rating.refresh_from_db()
        self.assertFalse(rating.is_deleted)


class ContentViewTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.alice)

    def test_subject_page_orders_items_under_actions_and_links_categories(self):
        response = self.client.get(
            reverse('ratings:subject_detail', args=['movie'])
        )
        html = response.content.decode()
        self.assertLess(html.index('+ ADD ITEM'), html.index('<h2>Items</h2>'))
        self.assertContains(
            response,
            reverse('ratings:subject_categories', args=['movie']),
        )
        self.assertNotContains(response, 'id="categories"')
        self.assertNotContains(response, 'Your overall category')

    def test_soft_deleted_subject_hides_items_and_categories(self):
        other = services.create_item(
            self.bob,
            self.movie,
            'Other Film',
            'https://example.com/other-film',
        )
        Subject.objects.filter(pk=self.movie.pk).update(is_deleted=True)
        self.movie.refresh_from_db()
        self.assertEqual(
            self.client.get(self.jaws.get_absolute_url()).status_code, 404
        )
        self.assertEqual(
            self.client.get(
                reverse('ratings:category_detail', args=[self.story.pk])
            ).status_code,
            404,
        )
        with self.assertRaises(ValidationError):
            services.create_rating(
                self.bob,
                other,
                self.story,
                self.range_system,
                Decimal('50'),
            )

    def test_malformed_rating_system_post_is_handled(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse(
                'ratings:rate_item',
                args=[self.jaws.pk, self.story.pk],
            ),
            {
                'rating_system': 'not-an-integer',
                'version': '',
                'score': '50',
            },
        )
        self.assertEqual(response.status_code, 200)

    def test_owner_can_create_and_edit_item(self):
        response = self.client.post(
            reverse('ratings:item_create', args=['movie']),
            {
                'name': 'Jaws 2',
                'token': services.sign_item_result(
                    self.movie,
                    'https://www.themoviedb.org/movie/123',
                    '123',
                ),
            },
        )
        item = Item.objects.get(name='Jaws 2')
        self.assertRedirects(response, item.get_absolute_url())
        self.assertEqual(item.created_by, self.alice)
        self.assertEqual(item.external_id, '123')
        response = self.client.post(
            reverse('ratings:item_edit', args=[item.pk]),
            {'name': "Jaws 2 (Director's Cut)"},
        )
        item.refresh_from_db()
        self.assertEqual(item.name, "Jaws 2 (Director's Cut)")
        self.assertEqual(item.external_url, 'https://www.themoviedb.org/movie/123')
        self.assertRedirects(response, item.get_absolute_url())
        self.assertTrue(
            any(
                'Renamed item' in event.summary
                for event in services.public_item_events(item)
            )
        )

    def test_item_form_rejects_case_insensitive_duplicate(self):
        response = self.client.post(
            reverse('ratings:item_create', args=['movie']),
            {
                'name': 'jaws 1993',
                'token': services.sign_item_result(
                    self.movie,
                    'https://www.themoviedb.org/movie/1',
                    '1',
                ),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already exists')
        self.assertEqual(
            Item.objects.filter(name__iexact='jaws 1993').count(), 1
        )

    def test_category_create_and_copy_attribution(self):
        response = self.client.post(
            reverse('ratings:category_create', args=['movie']),
            {'name': 'Sound', 'weight': '3', 'description': 'Audio'},
        )
        self.assertEqual(response.status_code, 302)
        created = Category.objects.get(
            name='Sound', created_by=self.alice, weight=3
        )
        self.assertEqual(
            response['Location'],
            f"{reverse('ratings:subject_categories', args=['movie'])}"
            f"#category-{created.pk}",
        )
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse('ratings:category_copy', args=[self.story.pk])
        )
        self.assertEqual(response.status_code, 302)
        copied = Category.objects.get(created_by=self.bob, name='Story')
        self.assertEqual(copied.copied_from_username, 'alice')
        self.assertEqual(
            response['Location'],
            f"{reverse('ratings:subject_categories', args=['movie'])}"
            f"#category-{copied.pk}",
        )
        response = self.client.get(
            reverse('ratings:subject_categories', args=['movie'])
        )
        self.assertContains(response, 'Reimplemented from alice')

    def test_owner_can_edit_category_view(self):
        response = self.client.post(
            reverse('ratings:category_edit', args=[self.story.pk]),
            {'name': 'Plot', 'weight': '5', 'description': 'New description'},
        )
        self.assertEqual(response.status_code, 302)
        self.story.refresh_from_db()
        self.assertEqual(self.story.name, 'Plot')
        self.assertEqual(self.story.weight, 5)
        self.assertEqual(self.story.description, 'New description')
        events = [
            event
            for event in services.public_user_events(self.alice)
            if event.entity_type == 'category'
            and event.entity_id == self.story.pk
        ]
        self.assertTrue(any(event.action == 'update' for event in events))

    def _rating_system_form_data(self):
        return {
            'name': 'Ten range',
            'max_value': '10',
            'kind': 'ranges',
            'description': '',
            'bands-TOTAL_FORMS': '2',
            'bands-INITIAL_FORMS': '0',
            'bands-MIN_NUM_FORMS': '0',
            'bands-MAX_NUM_FORMS': '1000',
            'bands-0-lower': '0',
            'bands-0-upper': '5',
            'bands-0-description': 'Low',
            'bands-1-lower': '5',
            'bands-1-upper': '10',
            'bands-1-description': 'High',
        }

    def test_rating_system_create_with_ranges(self):
        response = self.client.post(
            reverse('ratings:rating_system_create'),
            self._rating_system_form_data(),
        )
        system = RatingSystem.objects.get(name='Ten range')
        self.assertRedirects(response, system.get_absolute_url())
        self.assertEqual(system.max_value, 10)
        self.assertEqual(system.current_version.label, 'v1.0')
        self.assertEqual(system.current_version.bands.count(), 2)

    def test_rating_system_create_description_only(self):
        data = {
            'name': 'Five star',
            'max_value': '5',
            'kind': 'description',
            'description': 'One description for the whole scale',
            'bands-TOTAL_FORMS': '0',
            'bands-INITIAL_FORMS': '0',
            'bands-MIN_NUM_FORMS': '0',
            'bands-MAX_NUM_FORMS': '1000',
        }
        response = self.client.post(
            reverse('ratings:rating_system_create'), data
        )
        system = RatingSystem.objects.get(name='Five star')
        self.assertRedirects(response, system.get_absolute_url())
        self.assertEqual(system.current_version.kind, 'description')
        self.assertEqual(system.current_version.bands.count(), 0)

    def test_invalid_gap_shows_form_error(self):
        data = self._rating_system_form_data()
        data.update(
            {
                'name': 'Broken range',
                'bands-1-lower': '6',
            }
        )
        response = self.client.post(
            reverse('ratings:rating_system_create'), data
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'adjacent')
        self.assertFalse(RatingSystem.objects.filter(name='Broken range').exists())

    def test_rating_system_edit_creates_minor_version(self):
        data = {
            'name': self.range_system.name,
            'max_value': '100',
            'kind': 'ranges',
            'description': '',
            'bands-TOTAL_FORMS': '2',
            'bands-INITIAL_FORMS': '0',
            'bands-MIN_NUM_FORMS': '0',
            'bands-MAX_NUM_FORMS': '1000',
            'bands-0-lower': '0',
            'bands-0-upper': '50',
            'bands-0-description': 'Weaak',
            'bands-1-lower': '50',
            'bands-1-upper': '100',
            'bands-1-description': 'Strong',
        }
        response = self.client.post(
            reverse('ratings:rating_system_edit', args=[self.range_system.pk]),
            data,
        )
        self.assertRedirects(response, self.range_system.get_absolute_url())
        self.range_system.refresh_from_db()
        self.assertEqual(self.range_system.current_version.label, 'v1.1')
        self.assertEqual(self.range_system.versions.count(), 2)

    def test_rating_system_copy_view_attribution(self):
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse('ratings:rating_system_copy', args=[self.range_system.pk])
        )
        copied = RatingSystem.objects.get(owner=self.bob, name='100 range')
        self.assertRedirects(response, copied.get_absolute_url())
        self.assertEqual(copied.copied_from_username, 'alice')
        self.assertEqual(copied.versions.count(), 1)
        response = self.client.get(copied.get_absolute_url())
        self.assertContains(response, 'Reimplemented from alice')

    def test_rating_flow_freeze_and_edit(self):
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            [
                {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                {'lower': 50, 'upper': 100, 'description': 'Strong'},
            ],
        )
        v10 = self.range_system.versions.get(major=1, minor=0)
        url = reverse('ratings:rate_item', args=[self.jaws.pk, self.story.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['form'].initial['rating_system'],
            self.range_system.pk,
        )
        response = self.client.post(
            url,
            {
                'rating_system': self.range_system.pk,
                'version': str(v10.pk),
                'score': '88.50',
            },
        )
        rating = Rating.objects.get(
            user=self.alice,
            item=self.jaws,
            category=self.story,
            is_deleted=False,
        )
        self.assertRedirects(response, self.jaws.get_absolute_url())
        self.assertEqual(rating.score, Decimal('88.50'))
        self.assertTrue(rating.is_frozen)
        self.assertEqual(rating.frozen_version_id, v10.pk)
        response = self.client.get(url)
        self.assertRedirects(
            response, reverse('ratings:rating_edit', args=[rating.pk])
        )
        response = self.client.post(
            reverse('ratings:rating_edit', args=[rating.pk]),
            {
                'rating_system': self.range_system.pk,
                'version': '',
                'score': '70.00',
            },
        )
        rating.refresh_from_db()
        self.assertRedirects(response, self.jaws.get_absolute_url())
        self.assertEqual(rating.score, Decimal('70.00'))
        self.assertFalse(rating.is_frozen)

    def test_primary_category_view_only_changes_current_user(self):
        categories_url = reverse(
            'ratings:subject_categories', args=['movie']
        )
        response = self.client.post(
            reverse('ratings:set_primary', args=['movie']),
            {
                'category': str(self.story.pk),
                'next': categories_url,
            },
        )
        self.assertRedirects(response, categories_url)
        self.assertEqual(
            services.get_primary_category(self.alice, self.movie), self.story
        )
        self.assertIsNone(services.get_primary_category(self.bob, self.movie))
        response = self.client.get(categories_url)
        self.assertContains(
            response,
            'Current primary category: <strong>Story</strong>',
        )

    def test_item_delete_view_hides_item(self):
        response = self.client.post(
            reverse('ratings:item_delete', args=[self.jaws.pk])
        )
        self.assertRedirects(
            response, reverse('ratings:subject_detail', args=['movie'])
        )
        self.jaws.refresh_from_db()
        self.assertTrue(self.jaws.is_deleted)
        self.assertEqual(
            self.client.get(self.jaws.get_absolute_url()).status_code, 404
        )

    def test_rating_delete_view_hides_rating(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        response = self.client.post(
            reverse('ratings:rating_delete', args=[rating.pk])
        )
        self.assertRedirects(response, self.jaws.get_absolute_url())
        rating.refresh_from_db()
        self.assertTrue(rating.is_deleted)


class CategoryAcceptanceViewTests(AppTestCase):
    def test_anonymous_categories_page_is_read_only(self):
        response = self.client.get(
            reverse('ratings:subject_categories', args=['movie'])
        )
        self.assertContains(response, 'Story')
        self.assertContains(response, 'Log in')
        self.assertContains(response, 'to add categories to your list')
        self.assertNotContains(response, 'ADD TO MY CATEGORIES')
        self.assertNotContains(response, 'REMOVE FROM MY CATEGORIES')
        self.assertNotContains(response, 'SAVE PRIMARY')

    def test_anonymous_item_page_links_to_categories(self):
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(response, 'ADD CATEGORIES')
        self.assertContains(
            response,
            reverse('ratings:subject_categories', args=['movie']),
        )

    def test_categories_page_lists_my_categories_first(self):
        services.create_category(self.bob, self.movie, 'Zed', weight=1)
        self.client.force_login(self.bob)
        response = self.client.get(
            reverse('ratings:subject_categories', args=['movie'])
        )
        names = [
            row['category'].name
            for row in response.context['category_rows']
        ]
        self.assertEqual(names[0], 'Zed')
        self.assertEqual(set(names[1:]), {'Acting', 'Story'})
        self.assertContains(response, 'REMOVE FROM MY CATEGORIES')
        self.assertContains(response, 'ADD TO MY CATEGORIES')

    def test_item_page_only_shows_accepted_categories(self):
        services.create_category(self.bob, self.movie, 'Sound', weight=1)
        item_url = self.jaws.get_absolute_url()
        response = self.client.get(item_url)
        for name in ('Story', 'Acting', 'Sound'):
            self.assertContains(response, name)
        self.client.force_login(self.alice)
        response = self.client.get(item_url)
        self.assertContains(response, 'Story')
        self.assertContains(response, 'Acting')
        self.assertNotContains(response, 'Sound')
        self.client.force_login(self.bob)
        response = self.client.get(item_url)
        self.assertContains(response, 'Sound')
        self.assertNotContains(response, 'Story')
        self.assertNotContains(response, 'Acting')

    def test_item_page_empty_accepted_state(self):
        self.client.force_login(self.bob)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(
            response, "haven't added any Movie categories to your list yet"
        )
        self.assertContains(
            response, 'Choose categories for Movie'
        )
        self.assertNotContains(response, 'Story')
        self.assertNotContains(response, 'Acting')

    def test_toggle_category_acceptance_view(self):
        self.client.force_login(self.bob)
        url = reverse(
            'ratings:category_toggle_accept', args=[self.story.pk]
        )
        response = self.client.post(
            url, {'next': self.jaws.get_absolute_url()}
        )
        self.assertRedirects(response, self.jaws.get_absolute_url())
        self.assertIn(
            self.story.pk,
            services.accepted_category_ids(self.bob, self.movie),
        )
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(response, 'Story')
        response = self.client.post(
            url, {'next': self.jaws.get_absolute_url()}
        )
        self.assertRedirects(response, self.jaws.get_absolute_url())
        self.assertNotIn(
            self.story.pk,
            services.accepted_category_ids(self.bob, self.movie),
        )
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertNotContains(response, 'Story')

    def test_categories_page_primary_form_lists_only_accepted_categories(self):
        services.accept_category(self.bob, self.acting)
        self.client.force_login(self.bob)
        response = self.client.get(
            reverse('ratings:subject_categories', args=['movie'])
        )
        form = response.context['primary_form']
        self.assertIsNotNone(form)
        self.assertEqual(
            list(form.fields['category'].queryset.values_list('name', flat=True)),
            ['Acting'],
        )

    def test_item_page_links_to_categories_and_has_no_primary_form(self):
        services.accept_category(self.bob, self.acting)
        self.client.force_login(self.bob)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(
            response,
            reverse('ratings:subject_categories', args=['movie']),
        )
        self.assertContains(response, 'ADD CATEGORIES')
        self.assertNotIn('primary_form', response.context)
        self.assertNotContains(response, 'SAVE PRIMARY')
        self.assertNotContains(response, 'Your overall category')

    def test_item_page_hides_ratings_for_unaccepted_categories(self):
        services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70'),
        )
        self.client.force_login(self.bob)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertNotContains(response, 'Story')
        services.accept_category(self.bob, self.story)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(response, 'Story')


class RatingGuideViewTests(AppTestCase):
    def test_rate_page_shows_initial_rating_scale_guide(self):
        self.client.force_login(self.alice)
        response = self.client.get(
            reverse('ratings:rate_item', args=[self.jaws.pk, self.story.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rating scale')
        self.assertContains(response, '100 range')
        self.assertContains(response, '0–50')
        self.assertContains(response, '50–100')
        self.assertContains(response, 'Weak')
        self.assertContains(response, 'Strong')
        html = response.content.decode()
        self.assertLess(html.index('Save rating'), html.index('id="rating-guide"'))

    def test_rating_form_defaults_to_category_last_used_system(self):
        coffee_system = services.create_rating_system(
            self.alice,
            'Coffee scale',
            5,
            'description',
            'Coffee scale',
            [],
        )
        food = services.create_category(self.alice, self.movie, 'Food')
        coffee = services.create_category(self.alice, self.cafe, 'Coffee')
        coffee_item = services.create_item(
            self.alice,
            self.cafe,
            'Coffee One',
            'https://example.com/coffee-one',
        )
        food_rating = services.create_rating(
            self.alice,
            self.jaws,
            food,
            self.range_system,
            Decimal('70'),
        )
        coffee_rating = services.create_rating(
            self.alice,
            coffee_item,
            coffee,
            coffee_system,
            Decimal('4'),
        )
        now = timezone.now()
        Rating.objects.filter(pk=food_rating.pk).update(
            updated_at=now - timedelta(hours=1)
        )
        Rating.objects.filter(pk=coffee_rating.pk).update(updated_at=now)
        other_food = services.create_item(
            self.alice,
            self.movie,
            'Food Two',
            'https://example.com/food-two',
        )
        other_coffee = services.create_item(
            self.alice,
            self.cafe,
            'Coffee Two',
            'https://example.com/coffee-two',
        )
        self.client.force_login(self.alice)

        food_response = self.client.get(
            reverse('ratings:rate_item', args=[other_food.pk, food.pk])
        )
        self.assertEqual(food_response.status_code, 200)
        self.assertEqual(
            food_response.context['form'].initial['rating_system'],
            self.range_system.pk,
        )
        coffee_response = self.client.get(
            reverse('ratings:rate_item', args=[other_coffee.pk, coffee.pk])
        )
        self.assertEqual(coffee_response.status_code, 200)
        self.assertEqual(
            coffee_response.context['form'].initial['rating_system'],
            coffee_system.pk,
        )

    def test_rating_guide_endpoint_returns_current_and_frozen_versions(self):
        current = self.range_system.current_version
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            [
                {
                    'lower': Decimal('0'),
                    'upper': Decimal('50'),
                    'description': 'New weak',
                },
                {
                    'lower': Decimal('50'),
                    'upper': Decimal('100'),
                    'description': 'New strong',
                },
            ],
        )
        url = reverse('ratings:rating_system_guide')
        response = self.client.get(url, {'system': self.range_system.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'New weak')
        self.assertContains(response, 'New strong')
        response = self.client.get(
            url,
            {
                'system': self.range_system.pk,
                'version': current.pk,
            },
        )
        self.assertContains(response, 'Weak')
        self.assertContains(response, 'Strong')

    def test_rating_guide_endpoint_description_scale_and_missing_data(self):
        system = services.create_rating_system(
            self.alice,
            'Mood scale',
            5,
            'description',
            'A calm-to-excited scale.',
            [],
        )
        response = self.client.get(
            reverse('ratings:rating_system_guide'),
            {'system': system.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'A calm-to-excited scale.')
        self.assertContains(response, 'Whole-scale description')
        self.assertEqual(
            self.client.get(
                reverse('ratings:rating_system_guide'),
                {'system': 'not-an-int'},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse('ratings:rating_system_guide'),
                {
                    'system': self.range_system.pk,
                    'version': system.current_version.pk,
                },
            ).status_code,
            404,
        )

    def test_rating_edit_initial_score_has_compact_format(self):
        rating = services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70.00'),
        )
        self.client.force_login(self.alice)
        response = self.client.get(
            reverse('ratings:rating_edit', args=[rating.pk])
        )
        self.assertEqual(
            response.context['form']['score'].value(), '70'
        )

    def test_rating_display_uses_compact_scores(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('70.00'),
        )
        self.client.force_login(self.alice)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(response, '70/100')
        self.assertNotContains(response, '70.00/100')


class ProfileViewTests(AppTestCase):
    def test_profile_shows_top_lists_stats_lists_and_engagement(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('40'),
        )
        great = services.create_item(
            self.bob, self.movie, 'Great Film', 'https://example.com/great'
        )
        services.create_rating(
            self.alice,
            great,
            self.story,
            self.range_system,
            Decimal('90'),
        )
        user_list = list_services.create_list(self.alice, 'Favourites')
        list_services.add_item(self.alice, user_list, self.jaws)
        response = self.client.get(
            reverse('ratings:user_public', args=['alice'])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['stats']['ratings'], 2)
        self.assertEqual(response.context['stats']['items'], 2)
        self.assertEqual(response.context['stats']['lists'], 1)
        by_subject = {
            row['subject'].slug: row['items']
            for row in response.context['top_lists']
        }
        self.assertEqual(
            [row['item'].name for row in by_subject['movie']],
            ['Great Film', 'Jaws 1993'],
        )
        jaws_row = next(
            row
            for row in by_subject['movie']
            if row['item'].pk == self.jaws.pk
        )
        self.assertEqual(jaws_row['score'], Decimal('0.8'))
        self.assertEqual(jaws_row['average'], Decimal('0.6'))
        self.assertEqual(jaws_row['difference'], Decimal('0.2'))
        self.assertContains(response, '+20%')
        self.assertContains(response, 'Favourites')
        self.assertContains(response, 'Great Film')
        self.assertContains(response, 'Recent engagement')
        self.assertContains(response, 'Recent activity')
        self.assertContains(response, 'Created list')


class AdvancedTableViewTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.great = services.create_item(
            self.bob, self.movie, 'Great Film', 'https://example.com/great'
        )
        self.cafe_category = services.create_category(
            self.alice, self.cafe, 'Coffee', weight=1
        )
        self.cafe_item = services.create_item(
            self.alice, self.cafe, 'Good Cafe', 'https://example.com/cafe'
        )
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        services.create_rating(
            self.bob,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('40'),
        )
        services.create_rating(
            self.alice,
            self.great,
            self.story,
            self.range_system,
            Decimal('90'),
        )
        services.create_rating(
            self.alice,
            self.cafe_item,
            self.cafe_category,
            self.range_system,
            Decimal('50'),
        )
        Item.objects.filter(pk=self.jaws.pk).update(
            external_rating=Decimal('0.50')
        )
        Item.objects.filter(pk=self.great.pk).update(
            external_rating=Decimal('0.90')
        )

    def test_anonymous_table_columns_and_sorting(self):
        url = reverse('ratings:item_table')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        for label in (
            'Advanced item table',
            'My rating',
            'Average',
            'Difference',
            'External rating',
            'External difference',
            'Last activity',
        ):
            self.assertContains(response, label)
        response = self.client.get(url, {'sort': 'average', 'dir': 'desc'})
        names = [
            row['item'].name for row in response.context['rows']
        ]
        self.assertEqual(names[:2], ['Great Film', 'Jaws 1993'])
        response = self.client.get(url, {'sort': 'average', 'dir': 'asc'})
        names = [
            row['item'].name for row in response.context['rows']
        ]
        self.assertEqual(names[0], 'Good Cafe')

    def test_subject_filter(self):
        response = self.client.get(
            reverse('ratings:item_table'), {'subject': 'movie'}
        )
        self.assertEqual(response.status_code, 200)
        names = [
            row['item'].name for row in response.context['rows']
        ]
        self.assertEqual(set(names), {'Jaws 1993', 'Great Film'})
        self.assertNotContains(response, 'Good Cafe')

    def test_authenticated_my_rating_average_and_difference(self):
        self.client.force_login(self.alice)
        url = reverse('ratings:item_table')
        response = self.client.get(url, {'sort': 'my', 'dir': 'desc'})
        names = [
            row['item'].name for row in response.context['rows']
        ]
        self.assertEqual(names[:2], ['Great Film', 'Jaws 1993'])
        jaws_row = next(
            row
            for row in response.context['rows']
            if row['item'].pk == self.jaws.pk
        )
        self.assertEqual(jaws_row['my_rating'], Decimal('0.8'))
        self.assertEqual(jaws_row['average'], Decimal('0.6'))
        self.assertEqual(jaws_row['difference'], Decimal('0.2'))
        self.assertContains(response, '+20%')
        response = self.client.get(
            url, {'sort': 'difference', 'dir': 'desc'}
        )
        self.assertEqual(
            response.context['rows'][0]['item'].name, 'Jaws 1993'
        )

    def test_external_rating_columns_values_and_sorting(self):
        self.client.force_login(self.alice)
        url = reverse('ratings:item_table')
        response = self.client.get(url)
        jaws_row = next(
            row
            for row in response.context['rows']
            if row['item'].pk == self.jaws.pk
        )
        self.assertEqual(jaws_row['external_rating'], Decimal('0.50'))
        self.assertEqual(jaws_row['external_difference'], Decimal('0.10'))
        cafe_row = next(
            row
            for row in response.context['rows']
            if row['item'].pk == self.cafe_item.pk
        )
        self.assertIsNone(cafe_row['external_rating'])
        self.assertIsNone(cafe_row['external_difference'])
        self.assertContains(response, '<td>50%</td>', html=False)
        self.assertContains(response, '+10%')

        response = self.client.get(
            url, {'sort': 'external_rating', 'dir': 'desc'}
        )
        names = [
            row['item'].name for row in response.context['rows']
        ]
        self.assertEqual(names, ['Great Film', 'Jaws 1993', 'Good Cafe'])
        response = self.client.get(
            url, {'sort': 'external_rating', 'dir': 'asc'}
        )
        names = [
            row['item'].name for row in response.context['rows']
        ]
        self.assertEqual(names, ['Jaws 1993', 'Great Film', 'Good Cafe'])


class CategoryDetailViewTests(AppTestCase):
    def test_categories_page_category_title_links_to_detail(self):
        response = self.client.get(
            reverse('ratings:subject_categories', args=['movie'])
        )
        self.assertContains(
            response,
            reverse('ratings:category_detail', args=[self.story.pk]),
        )

    def test_category_detail_shows_details_ratings_and_history(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        services.update_category(
            self.alice, self.story, 'Story', 3, 'Updated description'
        )
        url = reverse('ratings:category_detail', args=[self.story.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Story')
        self.assertContains(response, 'weight 3')
        self.assertContains(response, 'Updated description')
        self.assertContains(response, 'Jaws 1993')
        self.assertContains(response, 'alice')
        self.assertContains(response, 'Rated Story')
        self.assertContains(response, 'Updated category')
        self.assertContains(response, 'Log in')

        self.client.force_login(self.alice)
        response = self.client.get(url)
        self.assertContains(response, 'Your rating systems for Movie')
        self.assertEqual(
            [
                row['system'].name
                for row in response.context['user_rating_systems']
            ],
            ['100 range'],
        )
        self.assertEqual(
            response.context['user_rating_systems'][0]['rating_count'], 1
        )
        self.assertContains(
            response,
            reverse(
                'ratings:rating_system_detail',
                args=[self.range_system.pk],
            ),
        )

    def test_category_detail_lists_systems_from_all_my_ratings_in_subject(self):
        services.create_rating(
            self.alice,
            self.jaws,
            self.story,
            self.range_system,
            Decimal('80'),
        )
        other_system = services.create_rating_system(
            self.bob, 'Other scale', 10, 'description', 'Ten scale', []
        )
        services.create_rating(
            self.alice,
            self.jaws,
            self.acting,
            other_system,
            Decimal('7'),
        )
        cafe_category = services.create_category(
            self.alice, self.cafe, 'Coffee', weight=1
        )
        cafe_item = services.create_item(
            self.alice, self.cafe, 'Some Cafe', 'https://example.com/some-cafe'
        )
        cafe_system = services.create_rating_system(
            self.bob, 'Cafe scale', 5, 'description', 'Five scale', []
        )
        services.create_rating(
            self.alice,
            cafe_item,
            cafe_category,
            cafe_system,
            Decimal('4'),
        )
        self.client.force_login(self.alice)
        response = self.client.get(
            reverse('ratings:category_detail', args=[self.story.pk])
        )
        self.assertEqual(response.status_code, 200)
        names = {
            row['system'].name
            for row in response.context['user_rating_systems']
        }
        self.assertEqual(names, {'100 range', 'Other scale'})
        self.assertContains(
            response,
            reverse(
                'ratings:rating_system_detail',
                args=[self.range_system.pk],
            ),
        )
        self.assertContains(
            response,
            reverse(
                'ratings:rating_system_detail',
                args=[other_system.pk],
            ),
        )
        self.assertNotContains(response, 'Cafe scale')

    def test_deleted_category_detail_returns_404(self):
        services.soft_delete_category(self.alice, self.story)
        response = self.client.get(
            reverse('ratings:category_detail', args=[self.story.pk])
        )
        self.assertEqual(response.status_code, 404)


class AccountViewTests(AppTestCase):
    def test_registration_creates_user_and_logs_in(self):
        response = self.client.post(
            reverse('ratings:register'),
            {
                'username': 'carol',
                'password1': 'very-strong-pass-123',
                'password2': 'very-strong-pass-123',
            },
        )
        self.assertRedirects(response, reverse('ratings:home'))
        user = User.objects.get(username='carol')
        self.assertEqual(user.email, '')
        self.assertTrue(hasattr(user, 'profile'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_standard_login_and_logout(self):
        User.objects.create_user('dave', password='very-strong-pass-123')
        response = self.client.post(
            reverse('login'),
            {
                'username': 'dave',
                'password': 'very-strong-pass-123',
            },
        )
        self.assertRedirects(response, reverse('ratings:home'))
        self.assertIn('_auth_user_id', self.client.session)
        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('ratings:home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_profile_location_is_private(self):
        self.alice.email = 'alice@example.com'
        self.alice.save(update_fields=['email'])
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('ratings:profile_edit'),
            {'country': 'AU', 'state': 'Private State'},
        )
        self.assertRedirects(response, reverse('ratings:profile_edit'))
        self.alice.profile.refresh_from_db()
        self.assertEqual(self.alice.profile.country.code, 'AU')
        self.assertEqual(self.alice.profile.state, 'Private State')
        self.client.logout()
        response = self.client.get(
            reverse('ratings:user_public', args=['alice'])
        )
        self.assertNotContains(response, 'Private State')
        self.assertNotContains(response, 'Australia')
        self.assertNotContains(response, 'alice@example.com')
        response = self.client.get(
            reverse('ratings:user_history', args=['alice'])
        )
        self.assertNotContains(response, 'Private State')


@override_settings(LOGIN_RATE_LIMIT_ATTEMPTS=2, LOGIN_RATE_LIMIT_WINDOW=60)
class LoginRateLimitTests(AppTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        User.objects.create_user('dave', password='very-strong-pass-123')

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def test_repeated_failed_logins_are_throttled(self):
        url = reverse('login')
        bad = {'username': 'dave', 'password': 'wrong-password'}
        self.assertEqual(self.client.post(url, bad).status_code, 200)
        self.assertEqual(self.client.post(url, bad).status_code, 200)
        response = self.client.post(url, bad)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response['Retry-After'], '60')
        self.assertContains(
            response, 'Too many authentication attempts', status_code=429
        )

    def test_successful_login_resets_failure_count(self):
        url = reverse('login')
        bad = {'username': 'dave', 'password': 'wrong-password'}
        good = {'username': 'dave', 'password': 'very-strong-pass-123'}
        self.client.post(url, bad)
        self.assertRedirects(
            self.client.post(url, good),
            reverse('ratings:home'),
        )
        self.client.logout()
        self.assertEqual(self.client.post(url, bad).status_code, 200)
        self.assertEqual(self.client.post(url, bad).status_code, 200)
        self.assertEqual(self.client.post(url, bad).status_code, 429)

    @override_settings(
        LOGIN_RATE_LIMIT_ATTEMPTS=10,
        LOGIN_RATE_LIMIT_IP_ATTEMPTS=2,
    )
    def test_ip_limit_blocks_username_rotation(self):
        url = reverse('login')
        for username in ('unknown-one', 'unknown-two'):
            self.client.post(
                url,
                {'username': username, 'password': 'wrong-password'},
            )
        response = self.client.post(
            url,
            {'username': 'unknown-three', 'password': 'wrong-password'},
        )
        self.assertEqual(response.status_code, 429)

    @override_settings(
        LOGIN_RATE_LIMIT_ATTEMPTS=1,
        LOGIN_RATE_LIMIT_IP_ATTEMPTS=10,
    )
    def test_registration_attempts_are_throttled(self):
        url = reverse('ratings:register')
        bad = {
            'username': 'new-user',
            'password1': 'short',
            'password2': 'short',
        }
        self.assertEqual(self.client.post(url, bad).status_code, 200)
        self.assertEqual(self.client.post(url, bad).status_code, 429)


class AdminViewTests(AppTestCase):
    def test_admin_subject_form_lists_registered_providers(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:ratings_subject_add'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'TMDB (movie)')
        self.assertContains(response, 'OpenStreetMap Nominatim (cafe)')

    def test_superuser_can_restore_item_via_admin_action(self):
        services.soft_delete_item(self.alice, self.jaws)
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:ratings_item_changelist'))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse('admin:ratings_item_changelist'),
            {
                'action': 'restore_selected',
                '_selected_action': [str(self.jaws.pk)],
                'select_across': '0',
                'index': '0',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.jaws.refresh_from_db()
        self.assertFalse(self.jaws.is_deleted)

    def test_admin_rating_system_max_is_readonly(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse(
                'admin:ratings_ratingsystem_change',
                args=[self.range_system.pk],
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(
            'max_value', response.context['adminform'].form.fields
        )


class ItemSearchViewTests(AppTestCase):
    def test_movie_search_results_and_create(self):
        results = [
            {
                'name': 'Jaws (1975)',
                'external_url': 'https://www.themoviedb.org/movie/578',
                'external_id': '578',
                'subtitle': '1975 · movie',
                'image_url': 'https://image.tmdb.org/t/p/w185/jaws.jpg',
                'external_rating': Decimal('0.75'),
            }
        ]
        self.client.force_login(self.alice)
        url = reverse('ratings:item_create', args=['movie'])
        with patch('ratings.providers.search_subject', return_value=results):
            response = self.client.get(url, {'query': 'Jaws'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Jaws (1975)')
        self.assertContains(response, 'Use this item')
        token = response.context['results'][0]['token']

        with patch('ratings.providers.search_subject', return_value=results):
            response = self.client.post(
                url,
                {
                    'name': 'Jaws (1975)',
                    'token': token,
                    'query': 'Jaws',
                },
            )
        item = Item.objects.get(name='Jaws (1975)')
        self.assertRedirects(response, item.get_absolute_url())
        self.assertEqual(item.external_id, '578')
        self.assertEqual(item.external_url, 'https://www.themoviedb.org/movie/578')
        self.assertEqual(
            item.main_image_url,
            'https://image.tmdb.org/t/p/w185/jaws.jpg',
        )
        self.assertEqual(item.external_rating, Decimal('0.75'))
        detail = self.client.get(item.get_absolute_url())
        self.assertContains(
            detail,
            (
                '<a href="https://www.themoviedb.org/movie/578" '
                'target="_blank" rel="noopener noreferrer">TMDB</a>'
            ),
        )
        self.assertContains(detail, 'class="item-poster"')
        self.assertContains(detail, 'https://image.tmdb.org/t/p/w185/jaws.jpg')

    def test_item_create_rejects_unsigned_provider_fields(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('ratings:item_create', args=['movie']),
            {
                'name': 'Unsigned Film',
                'external_url': 'https://www.themoviedb.org/movie/999',
                'external_id': '999',
                'image_url': 'https://image.tmdb.org/t/p/w185/evil.jpg',
                'external_rating': '0.99',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Item.objects.filter(name='Unsigned Film').exists())

    def test_cafe_search_result_rendering(self):
        results = [
            {
                'name': 'Lisa Cafe, Brunswick',
                'external_url': 'https://www.openstreetmap.org/node/123',
                'external_id': 'node/123',
                'subtitle': 'Lisa Cafe, Brunswick, Victoria, Australia',
                'address': 'Lisa Cafe, Brunswick, Victoria, Australia',
            }
        ]
        self.client.force_login(self.alice)
        url = reverse('ratings:item_create', args=['cafe'])
        with patch(
            'ratings.providers.search_subject', return_value=results
        ) as mock:
            response = self.client.get(
                url, {'query': 'Lisa Cafe', 'suburb': 'Brunswick'}
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Lisa Cafe, Brunswick')
        self.assertContains(response, 'Address: Lisa Cafe, Brunswick, Victoria, Australia')
        self.assertContains(response, 'OpenStreetMap')
        self.assertEqual(mock.call_args.kwargs.get('suburb'), 'Brunswick')

    def test_cafe_no_results_offers_and_creates_incomplete_item(self):
        self.client.force_login(self.alice)
        search_url = reverse('ratings:item_create', args=['cafe'])
        with patch('ratings.providers.search_subject', return_value=[]):
            response = self.client.get(
                search_url,
                {'query': 'runyeh coffee', 'suburb': 'heathridge'},
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No results found')
        self.assertContains(response, 'Runyeh Coffee, Heathridge')
        self.assertContains(response, 'CREATE INCOMPLETE ITEM')
        self.assertTrue(response.context['can_create_incomplete'])
        response = self.client.post(
            reverse('ratings:item_create_incomplete', args=['cafe']),
            {'query': 'runyeh coffee', 'suburb': 'heathridge'},
        )
        item = Item.objects.get(name='Runyeh Coffee, Heathridge')
        self.assertRedirects(response, item.get_absolute_url())
        self.assertTrue(item.is_incomplete)
        self.assertEqual(item.external_url, '')
        self.assertEqual(item.external_id, '')
        self.assertIsNone(item.external_rating)
        detail = self.client.get(item.get_absolute_url())
        self.assertContains(detail, 'INCOMPLETE')
        self.assertContains(detail, 'could not be matched')
        self.assertNotContains(detail, 'class="item-poster"')
        self.assertNotContains(detail, '>OpenStreetMap Nominatim</a>')
        subject_page = self.client.get(
            reverse('ratings:subject_detail', args=['cafe'])
        )
        self.assertContains(subject_page, 'INCOMPLETE')
        table = self.client.get(reverse('ratings:item_table'))
        self.assertContains(table, 'INCOMPLETE')

    def test_movie_no_results_does_not_offer_incomplete_item(self):
        self.client.force_login(self.alice)
        url = reverse('ratings:item_create', args=['movie'])
        with patch('ratings.providers.search_subject', return_value=[]):
            response = self.client.get(url, {'query': 'No Such Film'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No results found')
        self.assertNotContains(response, 'CREATE INCOMPLETE ITEM')
        response = self.client.post(
            reverse('ratings:item_create_incomplete', args=['movie']),
            {'query': 'No Such Film', 'suburb': ''},
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Item.objects.filter(name='No Such Film').exists())

    def test_cafe_no_results_capitalises_suburb_in_message(self):
        self.client.force_login(self.alice)
        with patch('ratings.providers.search_subject', return_value=[]):
            response = self.client.get(
                reverse('ratings:item_create', args=['cafe']),
                {'query': 'Runyeh', 'suburb': 'heathridge'},
            )
        self.assertContains(response, 'No cafe matches')
        self.assertContains(response, 'Runyeh, Heathridge')
        self.assertNotContains(response, 'Runyeh, heathridge')

    def test_item_image_display_follows_provider_support(self):
        cafe_item = services.create_item(
            self.alice,
            self.cafe,
            'Cafe With Stored Image',
            'https://example.com/cafe-with-image',
        )
        Item.objects.filter(pk=cafe_item.pk).update(
            main_image_url='https://image.tmdb.org/t/p/w185/cafe.jpg'
        )
        response = self.client.get(cafe_item.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="item-poster"')

    @override_settings(TMDB_API_KEY='')
    def test_missing_provider_config_shows_error(self):
        self.client.force_login(self.alice)
        url = reverse('ratings:item_create', args=['movie'])
        response = self.client.get(url, {'query': 'Jaws'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'not configured')


class ContentAdminDeleteViewTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.bob_item = services.create_item(
            self.bob, self.movie, 'Bob Film', 'https://example.com/bob-film'
        )
        self.bob_category = services.create_category(
            self.bob, self.movie, 'Bob Category', weight=1
        )
        self.bob_system = services.create_rating_system(
            self.bob, 'Bob Scale', 5, 'description', 'Five scale', []
        )

    def test_normal_owner_does_not_see_delete_options(self):
        self.client.force_login(self.bob)
        response = self.client.get(self.bob_item.get_absolute_url())
        self.assertNotContains(
            response,
            reverse('ratings:item_delete', args=[self.bob_item.pk]),
        )
        self.assertNotContains(
            response,
            reverse('ratings:category_delete', args=[self.bob_category.pk]),
        )
        response = self.client.get(
            reverse('ratings:category_detail', args=[self.bob_category.pk])
        )
        self.assertNotContains(
            response,
            reverse('ratings:category_delete', args=[self.bob_category.pk]),
        )
        response = self.client.get(
            reverse('ratings:rating_system_detail', args=[self.bob_system.pk])
        )
        self.assertNotContains(
            response,
            reverse(
                'ratings:rating_system_delete', args=[self.bob_system.pk]
            ),
        )
        self.assertEqual(
            self.client.post(
                reverse('ratings:item_delete', args=[self.bob_item.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse(
                    'ratings:category_delete', args=[self.bob_category.pk]
                )
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse(
                    'ratings:rating_system_delete',
                    args=[self.bob_system.pk],
                )
            ).status_code,
            403,
        )
        self.bob_item.refresh_from_db()
        self.bob_category.refresh_from_db()
        self.bob_system.refresh_from_db()
        self.assertFalse(self.bob_item.is_deleted)
        self.assertFalse(self.bob_category.is_deleted)
        self.assertFalse(self.bob_system.is_deleted)

    def test_content_admin_sees_and_can_use_delete_options(self):
        self.client.force_login(self.alice)
        response = self.client.get(self.jaws.get_absolute_url())
        self.assertContains(
            response, reverse('ratings:item_delete', args=[self.jaws.pk])
        )
        response = self.client.get(
            reverse('ratings:subject_categories', args=['movie'])
        )
        self.assertContains(
            response,
            reverse('ratings:category_delete', args=[self.story.pk]),
        )
        response = self.client.get(
            reverse(
                'ratings:rating_system_detail', args=[self.range_system.pk]
            )
        )
        self.assertContains(
            response,
            reverse(
                'ratings:rating_system_delete', args=[self.range_system.pk]
            ),
        )
        response = self.client.post(
            reverse('ratings:item_delete', args=[self.bob_item.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.bob_item.refresh_from_db()
        self.assertTrue(self.bob_item.is_deleted)


@override_settings(
    LIST_PAGE_SIZE=2,
    LIST_PREVIEW_LIMIT=2,
    SUBJECT_DISPLAY_LIMIT=2,
    FORM_OPTION_LIMIT=2,
)
class ListingLimitViewTests(AppTestCase):
    def _create_item(self, name):
        return services.create_item(
            self.alice,
            self.movie,
            name,
            f'https://example.com/{name.lower().replace(" ", "-")}',
        )

    def test_subject_items_paginate(self):
        self._create_item('Extra A')
        self._create_item('Extra B')
        url = reverse('ratings:subject_detail', args=['movie'])
        response = self.client.get(url)
        self.assertEqual(len(response.context['item_rows']), 2)
        self.assertEqual(response.context['page_obj'].number, 1)
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(url, {'page': 2})
        self.assertEqual(
            [row['item'].name for row in response.context['item_rows']],
            ['Jaws 1993'],
        )
        self.assertContains(response, 'Page 2 of 2')

    def test_categories_page_paginates_and_scopes_primary_form_to_page(self):
        services.create_category(self.bob, self.movie, 'Zed', weight=1)
        services.accept_category(self.bob, self.story)
        self.client.force_login(self.bob)
        url = reverse('ratings:subject_categories', args=['movie'])
        response = self.client.get(url)
        self.assertEqual(
            [row['category'].name for row in response.context['category_rows']],
            ['Zed', 'Acting'],
        )
        self.assertTrue(response.context['primary_form_limited'])
        self.assertEqual(
            list(
                response.context['primary_form']
                .fields['category']
                .queryset.values_list('name', flat=True)
            ),
            ['Zed'],
        )
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(url, {'page': 2})
        self.assertEqual(
            [row['category'].name for row in response.context['category_rows']],
            ['Story'],
        )
        self.assertContains(response, 'Page 2 of 2')
        self.assertEqual(
            list(
                response.context['primary_form']
                .fields['category']
                .queryset.values_list('name', flat=True)
            ),
            ['Story'],
        )

    def test_item_table_paginates_and_preserves_sort_query(self):
        self._create_item('Extra A')
        self._create_item('Extra B')
        url = reverse('ratings:item_table')
        response = self.client.get(url, {'sort': 'item', 'dir': 'asc'})
        self.assertEqual(len(response.context['rows']), 2)
        self.assertContains(response, '?sort=item&amp;dir=asc&amp;page=2')
        response = self.client.get(
            url, {'sort': 'item', 'dir': 'asc', 'page': 2}
        )
        self.assertEqual(
            [row['item'].name for row in response.context['rows']],
            ['Jaws 1993'],
        )

    def test_item_page_paginates_categories_and_caps_previews(self):
        services.create_category(self.alice, self.movie, 'Zed', weight=1)
        for user in (self.alice, self.bob, self.admin):
            services.create_rating(
                user,
                self.jaws,
                self.story,
                self.range_system,
                Decimal('70'),
            )
        for index in range(3):
            list_services.create_list(self.alice, f'List {index}')
        self.client.force_login(self.alice)
        url = self.jaws.get_absolute_url()
        response = self.client.get(url)
        self.assertEqual(len(response.context['category_rows']), 2)
        self.assertEqual(response.context['page_obj'].paginator.count, 3)
        self.assertEqual(len(response.context['rating_rows']), 2)
        self.assertEqual(response.context['rating_row_count'], 3)
        self.assertEqual(len(response.context['user_overall_rows']), 2)
        self.assertEqual(response.context['user_overall_count'], 3)
        self.assertEqual(len(response.context['user_lists']), 2)
        self.assertEqual(response.context['user_lists_total'], 3)
        self.assertContains(response, 'Showing the latest 2 of 3 rating entries')
        self.assertContains(response, 'Showing the top 2 of 3 users')
        self.assertContains(response, 'Showing 2 of 3 lists')
        response = self.client.get(url, {'page': 2})
        self.assertEqual(len(response.context['category_rows']), 1)

    def test_category_detail_paginates_ratings_systems_and_events(self):
        for user in (self.alice, self.bob, self.admin):
            services.create_rating(
                user,
                self.jaws,
                self.story,
                self.range_system,
                Decimal('70'),
            )
        bob_system = services.create_rating_system(
            self.bob, 'Bob Scale', 10, 'description', 'Ten', []
        )
        admin_system = services.create_rating_system(
            self.admin, 'Admin Scale', 5, 'description', 'Five', []
        )
        third = services.create_category(
            self.alice, self.movie, 'Craft', weight=1
        )
        services.create_rating(
            self.alice, self.jaws, self.acting, bob_system, Decimal('8')
        )
        services.create_rating(
            self.alice, self.jaws, third, admin_system, Decimal('4')
        )
        self.client.force_login(self.alice)
        url = reverse('ratings:category_detail', args=[self.story.pk])
        response = self.client.get(url)
        self.assertEqual(len(response.context['ratings']), 2)
        self.assertEqual(response.context['stats']['ratings'], 3)
        self.assertEqual(len(response.context['user_rating_systems']), 2)
        self.assertEqual(len(response.context['events']), 2)
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(
            url,
            {'page': 2, 'systems_page': 2, 'events_page': 2},
        )
        self.assertEqual(len(response.context['ratings']), 1)
        self.assertEqual(len(response.context['user_rating_systems']), 1)
        self.assertEqual(len(response.context['events']), 2)

    def test_rating_system_list_and_detail_paginate(self):
        services.create_rating_system(
            self.bob, 'Bob Scale', 10, 'description', 'Ten', []
        )
        services.create_rating_system(
            self.admin, 'Admin Scale', 5, 'description', 'Five', []
        )
        list_url = reverse('ratings:rating_system_list')
        response = self.client.get(list_url)
        self.assertEqual(len(response.context['rows']), 2)
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(list_url, {'page': 2})
        self.assertEqual(len(response.context['rows']), 1)
        bands = [
            {'lower': Decimal('0'), 'upper': Decimal('50'), 'description': 'Weak 1'},
            {'lower': Decimal('50'), 'upper': Decimal('100'), 'description': 'Strong 1'},
        ]
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            bands,
        )
        bands = [
            {'lower': Decimal('0'), 'upper': Decimal('50'), 'description': 'Weak 2'},
            {'lower': Decimal('50'), 'upper': Decimal('100'), 'description': 'Strong 2'},
        ]
        services.update_rating_system(
            self.alice,
            self.range_system,
            self.range_system.name,
            'ranges',
            '',
            bands,
        )
        detail_url = self.range_system.get_absolute_url()
        response = self.client.get(detail_url)
        self.assertEqual(len(response.context['versions']), 2)
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(
            detail_url, {'page': 2, 'events_page': 2}
        )
        self.assertEqual(len(response.context['versions']), 1)
        self.assertEqual(len(response.context['events']), 1)

    def test_item_and_user_history_paginate(self):
        for user in (self.alice, self.bob, self.admin):
            services.create_rating(
                user,
                self.jaws,
                self.story,
                self.range_system,
                Decimal('70'),
            )
        item_url = reverse('ratings:item_history', args=[self.jaws.pk])
        response = self.client.get(item_url)
        self.assertEqual(len(response.context['events']), 2)
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(item_url, {'page': 2})
        self.assertEqual(len(response.context['events']), 2)
        user_url = reverse('ratings:user_history', args=['alice'])
        response = self.client.get(user_url)
        self.assertGreater(
            response.context['page_obj'].paginator.num_pages, 1
        )
        response = self.client.get(user_url, {'page': 2})
        self.assertEqual(response.context['page_obj'].number, 2)

    def test_user_public_lists_paginate(self):
        for index in range(3):
            list_services.create_list(self.alice, f'List {index}')
        url = reverse('ratings:user_public', args=['alice'])
        response = self.client.get(url)
        self.assertEqual(len(response.context['user_lists']), 2)
        self.assertContains(response, 'Page 1 of 2')
        response = self.client.get(url, {'lists_page': 2})
        self.assertEqual(len(response.context['user_lists']), 1)
        self.assertContains(response, 'Page 2 of 2')

    def test_subject_lists_are_capped(self):
        Subject.objects.create(
            name='Book',
            slug='book',
            external_database_name='Books',
        )
        response = self.client.get(reverse('ratings:home'))
        self.assertEqual(len(response.context['subjects']), 2)
        self.assertEqual(response.context['subject_count'], 3)
        self.assertEqual(len(response.context['nav_subjects']), 2)
        self.assertContains(response, 'Showing the first 2 of 3 subjects.')
        response = self.client.get(reverse('ratings:summary'))
        self.assertEqual(len(response.context['subject_summaries']), 2)
        self.assertEqual(response.context['subject_count'], 3)
        response = self.client.get(reverse('lists:home'))
        self.assertEqual(len(response.context['subject_lists']), 2)
        self.assertEqual(response.context['subject_count'], 3)
        response = self.client.get(reverse('lists:top'))
        self.assertEqual(len(response.context['subject_lists']), 2)
        self.assertEqual(response.context['subject_count'], 3)
