from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("experiments", "0015_taskpublication_experiment_spec_and_more")]
    operations = [
        migrations.AddField(
            model_name="assessmentsession", name="submitted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="assessmentsession", name="submission_snapshot",
            field=models.JSONField(default=dict),
        ),
    ]
