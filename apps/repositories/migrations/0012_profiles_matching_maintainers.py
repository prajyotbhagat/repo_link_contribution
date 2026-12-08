from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('repositories', '0011_issue_ai_cache_metadata')]
    operations = [
        migrations.AddField(model_name='issue', name='embedding', field=models.JSONField(blank=True, null=True)),
        migrations.CreateModel(name='UserProfile', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('skills', models.JSONField(blank=True, default=list)), ('bio', models.TextField(blank=True)),
            ('embedding', models.JSONField(blank=True, null=True)), ('updated_at', models.DateTimeField(auto_now=True)),
            ('user', models.OneToOneField(on_delete=models.deletion.CASCADE, related_name='profile', to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name='SavedIssue', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('issue', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='saves', to='repositories.issue')),
            ('user', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='saved_issues', to=settings.AUTH_USER_MODEL)),
        ], options={'unique_together': {('user', 'issue')}}),
        migrations.CreateModel(name='Contribution', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('status', models.CharField(choices=[('planned', 'Planned'), ('in_progress', 'In progress'), ('submitted', 'Submitted'), ('merged', 'Merged'), ('abandoned', 'Abandoned')], default='planned', max_length=20)),
            ('note', models.TextField(blank=True)), ('updated_at', models.DateTimeField(auto_now=True)),
            ('issue', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='contributions', to='repositories.issue')),
            ('user', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='contributions', to=settings.AUTH_USER_MODEL)),
        ], options={'unique_together': {('user', 'issue')}}),
        migrations.CreateModel(name='RepositoryClaim', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('status', models.CharField(choices=[('pending', 'Pending review'), ('approved', 'Approved'), ('rejected', 'Rejected')], default='pending', max_length=20)),
            ('created_at', models.DateTimeField(auto_now_add=True)), ('reviewed_at', models.DateTimeField(blank=True, null=True)),
            ('repository', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='claims', to='repositories.repository')),
            ('user', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='repository_claims', to=settings.AUTH_USER_MODEL)),
        ], options={'unique_together': {('repository', 'user')}}),
        migrations.CreateModel(name='GuideFeedback', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('helpful', models.BooleanField()), ('comment', models.TextField(blank=True)), ('created_at', models.DateTimeField(auto_now_add=True)),
            ('issue', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='guide_feedback', to='repositories.issue')),
            ('user', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='guide_feedback', to=settings.AUTH_USER_MODEL)),
        ], options={'unique_together': {('issue', 'user')}}),
    ]
