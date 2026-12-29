from django.db import migrations


def seed_search_providers(apps, schema_editor):
    Subject = apps.get_model('ratings', 'Subject')
    movie = Subject.objects.filter(slug='movie').first()
    if movie:
        movie.provider = 'tmdb'
        movie.external_database_name = 'TMDB'
        movie.external_database_url = 'https://www.themoviedb.org/'
        movie.save(
            update_fields=[
                'provider',
                'external_database_name',
                'external_database_url',
            ]
        )
    cafe = Subject.objects.filter(slug='cafe').first()
    if cafe:
        cafe.provider = 'nominatim'
        cafe.external_database_name = 'OpenStreetMap'
        cafe.external_database_url = 'https://www.openstreetmap.org/'
        cafe.save(
            update_fields=[
                'provider',
                'external_database_name',
                'external_database_url',
            ]
        )


def unseed_search_providers(apps, schema_editor):
    Subject = apps.get_model('ratings', 'Subject')
    movie = Subject.objects.filter(slug='movie').first()
    if movie:
        movie.provider = ''
        movie.external_database_name = 'IMDb'
        movie.external_database_url = 'https://www.imdb.com/'
        movie.save(
            update_fields=[
                'provider',
                'external_database_name',
                'external_database_url',
            ]
        )
    cafe = Subject.objects.filter(slug='cafe').first()
    if cafe:
        cafe.provider = ''
        cafe.external_database_name = 'OpenStreetMap'
        cafe.external_database_url = 'https://www.openstreetmap.org/'
        cafe.save(
            update_fields=[
                'provider',
                'external_database_name',
                'external_database_url',
            ]
        )


class Migration(migrations.Migration):
    dependencies = [
        ('ratings', '0004_item_external_id_subject_provider'),
    ]

    operations = [
        migrations.RunPython(seed_search_providers, unseed_search_providers),
    ]
