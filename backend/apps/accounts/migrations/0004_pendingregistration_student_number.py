from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_user_student_number")]
    operations = [
        migrations.AddField(
            model_name="pendingregistration",
            name="student_number",
            field=models.CharField(max_length=32, null=True, blank=True),
        ),
    ]
