from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('workspaces', '0009_studentworkspace')]
    operations = [
        migrations.AddField(model_name='studentworkspace', name='preparation_error',
                            field=models.CharField(blank=True, default='', max_length=40)),
        migrations.AddField(model_name='studentworkspace', name='preparation_trace_id',
                            field=models.CharField(blank=True, default='', max_length=64)),
    ]
