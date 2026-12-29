from django.db import migrations


def seed_subjects(apps, schema_editor):
    Subject = apps.get_model('ratings', 'Subject')
    Subject.objects.update_or_create(
        slug='movie',
        defaults={
            'name': 'Movie',
            'description': 'Films, rated against shared categories.',
            'external_database_name': 'IMDb',
            'external_database_url': 'https://www.imdb.com/',
            'is_deleted': False,
        },
    )
    Subject.objects.update_or_create(
        slug='cafe',
        defaults={
            'name': 'Cafe',
            'description': 'Cafes, rated against shared categories.',
            'external_database_name': 'OpenStreetMap',
            'external_database_url': 'https://www.openstreetmap.org/',
            'is_deleted': False,
        },
    )


def unseed_subjects(apps, schema_editor):
    Subject = apps.get_model('ratings', 'Subject')
    Subject.objects.filter(slug__in=['movie', 'cafe']).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('ratings', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_subjects, unseed_subjects),
    ]
