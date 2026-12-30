import os
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lists import services as list_services
from lists.models import ListItem, UserList
from ratings import providers, services
from ratings.models import Category, Item, Rating, RatingSystem, Subject

User = get_user_model()

FALLBACK_MOVIES = [
    {
        'name': 'Jaws (1975)',
        'external_url': 'https://www.themoviedb.org/movie/578',
        'external_id': '578',
        'image_url': '',
    },
    {
        'name': 'Jaws 2 (1978)',
        'external_url': 'https://www.themoviedb.org/movie/579',
        'external_id': '579',
        'image_url': '',
    },
]

FALLBACK_CAFES = [
    {
        'name': 'Market Lane Coffee, Carlton',
        'external_url': 'https://www.openstreetmap.org/node/4971977992',
        'external_id': 'node/4971977992',
    },
    {
        'name': 'Market Lane Coffee, Melbourne',
        'external_url': 'https://www.openstreetmap.org/node/9863043017',
        'external_id': 'node/9863043017',
    },
]


class Command(BaseCommand):
    help = (
        'Populate the local database with UAT data. Makes at most one TMDB '
        'search and one Nominatim search per run; use --offline to skip both.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--offline',
            action='store_true',
            help='Do not call external providers; use bundled sample items.',
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                'seed_uat is only available when DEBUG=True for local/UAT use.'
            )
        password = os.environ.get('UAT_PASSWORD', '')
        if not password:
            raise CommandError(
                'Set UAT_PASSWORD to a strong UAT password before seeding.'
            )
        if len(password) < 12:
            raise CommandError(
                'UAT_PASSWORD must be at least 12 characters.'
            )
        if password == 'UAT-Password-2026!':
            raise CommandError(
                'The retired default UAT password is not allowed.'
            )
        offline = options['offline']
        movie = Subject.objects.get(slug='movie')
        cafe = Subject.objects.get(slug='cafe')

        movie_results = self._fetch_results(
            movie, 'Jaws', '', offline, FALLBACK_MOVIES
        )
        cafe_results = self._fetch_results(
            cafe,
            'Market Lane Coffee',
            'Melbourne',
            offline,
            FALLBACK_CAFES,
        )

        with transaction.atomic():
            users = self._ensure_users(password)
            alice = users['uat_alice']
            bob = users['uat_bob']
            carol = users['uat_carol']

            movie_items = [
                self._ensure_item(alice, movie, result)
                for result in movie_results
            ]
            cafe_items = [
                self._ensure_item(bob, cafe, result)
                for result in cafe_results
            ]
            movie1, movie2 = movie_items[0], movie_items[1]
            cafe1, cafe2 = cafe_items[0], cafe_items[1]

            story = self._ensure_category(
                alice, movie, 'Story', 2, 'UAT film story category.'
            )
            acting = self._ensure_category(
                bob, movie, 'Acting', 1, 'UAT acting category.'
            )
            cinematography = self._ensure_category(
                carol, movie, 'Cinematography', 1, 'UAT cinematography category.'
            )
            coffee = self._ensure_category(
                alice, cafe, 'Coffee', 2, 'UAT coffee category.'
            )
            food = self._ensure_category(
                bob, cafe, 'Food', 1, 'UAT food category.'
            )
            service = self._ensure_category(
                carol, cafe, 'Service', 1, 'UAT service category.'
            )
            for user in (alice, bob, carol):
                for category in (
                    story,
                    acting,
                    cinematography,
                    coffee,
                    food,
                    service,
                ):
                    services.accept_category(user, category)

            services.set_primary_category(alice, movie, story)
            services.set_primary_category(bob, movie, acting)
            services.set_primary_category(alice, cafe, coffee)
            services.set_primary_category(bob, cafe, food)
            services.set_primary_category(carol, cafe, coffee)

            system_100, created = self._ensure_system(
                alice,
                'UAT 100 Scale',
                100,
                'ranges',
                '',
                [
                    {'lower': 0, 'upper': 50, 'description': 'Weak'},
                    {'lower': 50, 'upper': 80, 'description': 'Good'},
                    {'lower': 80, 'upper': 100, 'description': 'Excellent'},
                ],
            )
            if created:
                services.update_rating_system(
                    alice,
                    system_100,
                    'UAT 100 Scale',
                    'ranges',
                    '',
                    [
                        {'lower': 0, 'upper': 50, 'description': 'Weaak'},
                        {'lower': 50, 'upper': 80, 'description': 'Good'},
                        {'lower': 80, 'upper': 100, 'description': 'Excellent'},
                    ],
                )

            system_10, created = self._ensure_system(
                bob,
                'UAT 10 Scale',
                10,
                'ranges',
                '',
                [
                    {'lower': 0, 'upper': 5, 'description': 'Low'},
                    {'lower': 5, 'upper': 10, 'description': 'High'},
                ],
            )
            if created:
                services.update_rating_system(
                    bob,
                    system_10,
                    'UAT 10 Scale',
                    'ranges',
                    '',
                    [
                        {'lower': 0, 'upper': 4, 'description': 'Low'},
                        {'lower': 4, 'upper': 10, 'description': 'High'},
                    ],
                )

            system_5, _ = self._ensure_system(
                carol,
                'UAT 5-Scale Description',
                5,
                'description',
                'A whole-scale description for UAT.',
                [],
            )
            system_3, _ = self._ensure_system(
                alice,
                'UAT 3 Scale',
                3,
                'ranges',
                '',
                [
                    {'lower': 0, 'upper': 1, 'description': 'Meh'},
                    {'lower': 1, 'upper': 2, 'description': 'Okay'},
                    {'lower': 2, 'upper': 3, 'description': 'Great'},
                ],
            )

            self._ensure_rating(
                alice,
                movie1,
                story,
                system_100,
                '85.0',
                update_to='87.5',
            )
            self._ensure_rating(bob, movie1, story, system_10, '8.2')
            self._ensure_rating(carol, movie1, story, system_5, '4.5')
            self._ensure_rating(alice, movie1, acting, system_3, '2.5')
            self._ensure_rating(bob, movie1, acting, system_100, '78')
            self._ensure_rating(alice, movie1, cinematography, system_100, '92')
            self._ensure_rating(carol, movie1, cinematography, system_5, '4.8')

            self._ensure_rating(alice, movie2, story, system_100, '75')
            self._ensure_rating(bob, movie2, story, system_10, '7.5')
            self._ensure_rating(carol, movie2, story, system_5, '4.0')
            self._ensure_rating(alice, movie2, acting, system_3, '2.0')
            self._ensure_rating(bob, movie2, acting, system_100, '70')
            self._ensure_rating(carol, movie2, cinematography, system_5, '4.5')

            self._ensure_rating(alice, cafe1, coffee, system_100, '90.5')
            self._ensure_rating(bob, cafe1, coffee, system_10, '9.0')
            self._ensure_rating(carol, cafe1, coffee, system_5, '4.5')
            self._ensure_rating(alice, cafe1, food, system_3, '2.5')
            self._ensure_rating(bob, cafe1, food, system_10, '8.0')
            self._ensure_rating(carol, cafe1, food, system_5, '4.0')
            self._ensure_rating(alice, cafe1, service, system_100, '85')
            self._ensure_rating(bob, cafe1, service, system_5, '4.0')

            self._ensure_rating(alice, cafe2, coffee, system_100, '78')
            self._ensure_rating(bob, cafe2, coffee, system_10, '7.0')
            self._ensure_rating(carol, cafe2, coffee, system_5, '3.5')
            self._ensure_rating(bob, cafe2, food, system_10, '6.5')
            self._ensure_rating(carol, cafe2, food, system_5, '3.5')
            self._ensure_rating(alice, cafe2, service, system_100, '80')
            self._ensure_rating(carol, cafe2, service, system_5, '4.5')

            self._ensure_list(
                alice,
                'UAT Movie Favourites',
                'UAT list of films.',
                [movie1, movie2],
            )
            self._ensure_list(
                bob,
                'UAT Cafes To Try',
                'UAT list of cafes.',
                [cafe1, cafe2],
            )
            self._ensure_list(
                carol,
                'UAT Mixed Picks',
                'UAT list across subjects.',
                [movie1, cafe1],
            )

            incomplete = self._ensure_incomplete_cafe(alice, cafe)
            archived = self._ensure_archived_item(alice, movie)

        self.stdout.write(self.style.SUCCESS('UAT data seeded.'))
        self.stdout.write(
            'Movies: ' + ', '.join(item.name for item in movie_items)
        )
        self.stdout.write(
            'Cafes: ' + ', '.join(item.name for item in cafe_items)
        )
        self.stdout.write(f'Incomplete cafe: {incomplete.name}')
        self.stdout.write(
            f'Archived item (soft-deleted): {archived.name}'
        )
        self.stdout.write(
            'Accounts: uat_alice (Content Admins), uat_bob, uat_carol, '
            'uat_superuser (superuser)'
        )
        self.stdout.write(
            'All UAT accounts use the password supplied in UAT_PASSWORD.'
        )

    def _fetch_results(self, subject, query, suburb, offline, fallback):
        results = []
        if offline:
            self.stdout.write(
                f'{subject.name}: offline mode, using sample items.'
            )
        else:
            try:
                if suburb:
                    results = providers.search_subject(
                        subject, query, limit=2, suburb=suburb
                    )
                else:
                    results = providers.search_subject(
                        subject, query, limit=2
                    )
                self.stdout.write(
                    f'{subject.name}: provider returned {len(results)} result(s).'
                )
            except providers.ProviderError as error:
                self.stdout.write(
                    self.style.WARNING(
                        f'{subject.name}: provider unavailable '
                        f'({error}); using sample items.'
                    )
                )
        valid = []
        seen = set()
        for result in list(results) + list(fallback):
            name = (result.get('name') or '').strip()
            external_url = (result.get('external_url') or '').strip()
            if not name or not external_url:
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            valid.append(result)
            if len(valid) >= 2:
                break
        return valid

    def _ensure_users(self, password):
        group, _ = Group.objects.get_or_create(
            name=services.CONTENT_ADMIN_GROUP
        )
        specs = [
            ('uat_alice', False, False, True),
            ('uat_bob', False, False, False),
            ('uat_carol', False, False, False),
            ('uat_superuser', True, True, False),
        ]
        users = {}
        for username, is_staff, is_superuser, is_content_admin in specs:
            user, _ = User.objects.get_or_create(username=username)
            user.is_active = True
            user.is_staff = is_staff
            user.is_superuser = is_superuser
            if is_superuser and not user.email:
                user.email = f'{username}@example.invalid'
            user.set_password(password)
            user.save()
            if is_content_admin:
                user.groups.add(group)
            users[username] = user
        return users

    def _ensure_item(self, creator, subject, result):
        name = result['name'].strip()
        existing = Item.objects.filter(
            subject=subject, name__iexact=name, is_deleted=False
        ).first()
        if existing is not None:
            return existing
        candidate = name
        counter = 1
        while Item.objects.filter(
            subject=subject, name__iexact=candidate
        ).exists():
            candidate = f'{name} (UAT {counter})'
            counter += 1
        return services.create_item(
            creator,
            subject,
            candidate,
            result['external_url'],
            result.get('external_id', ''),
            result.get('image_url', ''),
            result.get('external_rating'),
        )

    def _ensure_category(self, creator, subject, name, weight, description=''):
        category = Category.objects.filter(
            subject=subject, name=name, is_deleted=False
        ).first()
        if category is not None:
            return category
        return services.create_category(
            creator,
            subject,
            name,
            weight=weight,
            description=description,
        )

    def _ensure_system(
        self, owner, name, max_value, kind, description, bands
    ):
        system = RatingSystem.objects.filter(
            owner=owner, name=name, is_deleted=False
        ).first()
        if system is not None:
            return system, False
        system = services.create_rating_system(
            owner, name, max_value, kind, description, bands
        )
        return system, True

    def _ensure_rating(
        self, user, item, category, system, score, update_to=None
    ):
        rating = Rating.objects.filter(
            user=user, item=item, category=category, is_deleted=False
        ).first()
        if rating is not None:
            return rating
        rating = services.create_rating(
            user, item, category, system, Decimal(str(score))
        )
        if update_to is not None:
            rating = services.update_rating(
                user, rating, system, Decimal(str(update_to))
            )
        return rating

    def _ensure_list(self, owner, name, description, items):
        user_list = UserList.objects.filter(
            owner=owner, name=name, is_deleted=False
        ).first()
        if user_list is None:
            user_list = list_services.create_list(owner, name, description)
        for item in items:
            exists = ListItem.objects.filter(
                user_list=user_list, item=item, is_deleted=False
            ).exists()
            if not exists:
                list_services.add_item(owner, user_list, item)
        return user_list

    def _ensure_incomplete_cafe(self, creator, subject):
        name = 'Runyeh Coffee, Heathridge'
        item = Item.objects.filter(
            subject=subject, name__iexact=name
        ).first()
        if item is not None:
            return item
        return services.create_incomplete_item(
            creator, subject, 'runyeh coffee', 'heathridge'
        )

    def _ensure_archived_item(self, creator, subject):
        name = 'UAT Archived Film'
        item = Item.objects.filter(
            subject=subject, name__iexact=name
        ).first()
        if item is not None:
            return item
        item = services.create_item(
            creator,
            subject,
            name,
            'https://example.com/uat/archived-film',
        )
        services.soft_delete_item(creator, item)
        return item
