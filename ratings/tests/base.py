from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from ratings import services
from ratings.models import Subject

User = get_user_model()


class AppTestCase(TestCase):
    def setUp(self):
        self.movie = Subject.objects.get(slug='movie')
        self.cafe = Subject.objects.get(slug='cafe')
        self.alice = User.objects.create_user('alice')
        self.bob = User.objects.create_user('bob')
        self.admin = User.objects.create_superuser('admin', 'admin@example.com')
        self.content_admins, _ = Group.objects.get_or_create(
            name=services.CONTENT_ADMIN_GROUP
        )
        self.alice.groups.add(self.content_admins)
        self.jaws = services.create_item(
            self.alice,
            self.movie,
            'Jaws 1993',
            'https://example.com/jaws',
        )
        self.story = services.create_category(
            self.alice, self.movie, 'Story', weight=2
        )
        self.acting = services.create_category(
            self.alice, self.movie, 'Acting', weight=1
        )
        self.range_system = services.create_rating_system(
            self.alice,
            '100 range',
            100,
            'ranges',
            '',
            [
                {'lower': Decimal('0'), 'upper': Decimal('50'), 'description': 'Weak'},
                {'lower': Decimal('50'), 'upper': Decimal('100'), 'description': 'Strong'},
            ],
        )
