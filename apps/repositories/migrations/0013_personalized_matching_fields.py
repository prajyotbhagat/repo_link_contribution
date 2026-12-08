from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('repositories', '0012_profiles_matching_maintainers')]
    operations = [
        migrations.AddField(model_name='issue', name='difficulty', field=models.PositiveSmallIntegerField(default=3)),
        migrations.AddField(model_name='issue', name='est_hours', field=models.PositiveSmallIntegerField(default=4)),
        migrations.AddField(model_name='issue', name='comment_count', field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name='userprofile', name='level', field=models.PositiveSmallIntegerField(default=1)),
        migrations.AddField(model_name='userprofile', name='hours_per_week', field=models.PositiveSmallIntegerField(default=2)),
        migrations.AddField(model_name='userprofile', name='interests_text', field=models.TextField(blank=True)),
    ]
