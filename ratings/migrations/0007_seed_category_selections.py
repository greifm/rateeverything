from django.db import migrations


def seed_category_selections(apps, schema_editor):
    Category = apps.get_model('ratings', 'Category')
    CategorySelection = apps.get_model('ratings', 'CategorySelection')
    for category in Category.objects.filter(is_deleted=False):
        exists = CategorySelection.objects.filter(
            user_id=category.created_by_id,
            category_id=category.pk,
            is_deleted=False,
        ).exists()
        if not exists:
            CategorySelection.objects.create(
                user_id=category.created_by_id,
                category_id=category.pk,
            )


class Migration(migrations.Migration):
    dependencies = [
        ('ratings', '0006_alter_auditevent_entity_type_categoryselection'),
    ]

    operations = [
        migrations.RunPython(seed_category_selections, migrations.RunPython.noop),
    ]
