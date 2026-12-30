from django.db import migrations


GROUP_NAME = 'Content Admins'


def create_content_admin_group(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.get_or_create(name=GROUP_NAME)


def remove_content_admin_group(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name=GROUP_NAME).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('ratings', '0010_item_main_image_url'),
    ]

    operations = [
        migrations.RunPython(
            create_content_admin_group, remove_content_admin_group
        ),
    ]
