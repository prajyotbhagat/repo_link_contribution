import time

from django.core.management.base import BaseCommand

from apps.analytics.summarizer import (
    generate_structured_learning_guide,
    is_valid_structured_learning_guide,
)
from apps.repositories.models import Issue


class Command(BaseCommand):
    help = 'Generate valid web-only structured guides for existing issues.'

    def add_arguments(self, parser):
        parser.add_argument('--batch-size', type=int, default=20)
        parser.add_argument('--sleep', type=float, default=1.0)
        parser.add_argument('--force', action='store_true', help='Regenerate existing invalid or truncated guides.')

    def handle(self, *args, **options):
        batch_size = max(1, options['batch_size'])
        force = options['force']
        candidates = Issue.objects.order_by('id').iterator()
        generated = skipped = failed = 0

        for issue in candidates:
            valid = is_valid_structured_learning_guide(issue.guide_structured)
            if valid:
                skipped += 1
                continue
            if issue.guide_structured is not None and not force:
                skipped += 1
                continue
            guide = generate_structured_learning_guide(
                issue.title, issue.body or '', issue.difficulty, issue.est_hours,
            )
            if not is_valid_structured_learning_guide(guide):
                failed += 1
                self.stderr.write(f'Unable to generate guide for issue {issue.id}.')
                continue
            issue.guide_structured = guide
            issue.save(update_fields=['guide_structured'])
            generated += 1
            self.stdout.write(f'Generated guide for issue {issue.id}.')
            if generated >= batch_size:
                break
            if options['sleep']:
                time.sleep(options['sleep'])

        self.stdout.write(self.style.SUCCESS(
            f'Finished: {generated} generated, {skipped} skipped, {failed} failed.'
        ))
