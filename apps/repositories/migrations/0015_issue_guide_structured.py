from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('repositories', '0014_saved_issue_status_and_feedback')]
    operations = [
        migrations.AddField(model_name='issue', name='guide_structured', field=models.JSONField(blank=True, null=True)),
    ]
