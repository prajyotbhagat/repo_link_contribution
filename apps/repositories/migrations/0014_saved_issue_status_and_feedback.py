from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('repositories', '0013_personalized_matching_fields')]
    operations = [
        migrations.AddField(model_name='savedissue', name='status', field=models.CharField(choices=[('saved', 'Saved'), ('in_progress', 'In progress'), ('merged', 'Merged')], default='saved', max_length=20)),
        migrations.AddField(model_name='savedissue', name='updated_at', field=models.DateTimeField(auto_now=True)),
        migrations.CreateModel(name='IssueFeedback', fields=[
          ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
          ('kind', models.CharField(choices=[('not_relevant', 'Not relevant'), ('guide_helpful', 'Guide helpful'), ('guide_unhelpful', 'Guide unhelpful')], max_length=20)),
          ('created_at', models.DateTimeField(auto_now_add=True)),
          ('issue', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='feedback', to='repositories.issue')),
          ('user', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='issue_feedback', to=settings.AUTH_USER_MODEL)),
        ], options={'unique_together': {('user', 'issue', 'kind')}}),
    ]
