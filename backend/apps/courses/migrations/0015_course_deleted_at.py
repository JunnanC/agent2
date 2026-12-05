from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("courses", "0014_student_roster_activation")]
    operations = [
        migrations.AddField(
            model_name="course",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        )
    ]
