import django.db.models.deletion
from django.db import migrations, models


def backfill_user_lists(apps, schema_editor):
    AuditEvent = apps.get_model('ratings', 'AuditEvent')
    UserList = apps.get_model('lists', 'UserList')
    events = AuditEvent.objects.filter(
        entity_type='user_list', user_list__isnull=True
    )
    for event in events.iterator():
        if UserList.objects.filter(pk=event.entity_id).exists():
            AuditEvent.objects.filter(pk=event.pk).update(
                user_list_id=event.entity_id
            )


class Migration(migrations.Migration):
    dependencies = [
        ('lists', '0001_initial'),
        ('ratings', '0011_create_content_admin_group'),
    ]

    operations = [
        migrations.AddField(
            model_name='auditevent',
            name='user_list',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='history_events',
                to='lists.userlist',
            ),
        ),
        migrations.RunPython(backfill_user_lists, migrations.RunPython.noop),
    ]
