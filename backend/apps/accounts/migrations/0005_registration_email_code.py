from django.db import migrations, models


def invalidate_links(apps, schema_editor):
    apps.get_model("accounts", "PendingRegistration").objects.using(
        schema_editor.connection.alias
    ).all().delete()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_pendingregistration_student_number")]
    operations = [
        migrations.AddField(
            model_name="pendingregistration",
            name="last_sent_at",
            field=models.DateTimeField(null=True, blank=True),
        ),
        migrations.AddField(
            model_name="pendingregistration",
            name="failed_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.RunPython(invalidate_links, migrations.RunPython.noop),
    ]
