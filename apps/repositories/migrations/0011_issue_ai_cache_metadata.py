# This migration intentionally records the durable Issue fields as the AI cache.
# Cached values are already stored in ai_summary and ai_learning_guide.
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("repositories", "0010_delete_repoagentsession")]
    operations = []
