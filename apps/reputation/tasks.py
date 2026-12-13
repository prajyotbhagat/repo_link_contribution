import logging

from celery import shared_task
from django.db import transaction

from .models import GitHubIdentity, WebhookEvent
from .services.github_sync import sync_identity_contributions
from .services.ranking import capture_leaderboard_snapshots
from .services.scoring import rebuild_developer_reputation
from .services.webhook_processor import process_webhook_event

logger = logging.getLogger(__name__)


@shared_task(bind=True, name='reputation.process_webhook_event', max_retries=5)
def process_webhook_event_task(self, event_id):
    try:
        with transaction.atomic():
            event = WebhookEvent.objects.select_for_update().get(pk=event_id)
            if event.status in ('processed', 'ignored'):
                return event.status
        return process_webhook_event(event)
    except Exception as exc:
        delay = min(60 * (2 ** self.request.retries), 3600)
        logger.warning('Retrying webhook event %s in %ss', event_id, delay, exc_info=True)
        raise self.retry(exc=exc, countdown=delay)


@shared_task(bind=True, name='reputation.sync_identity', max_retries=3)
def sync_identity_task(self, identity_id, backfill=False):
    try:
        return sync_identity_contributions(GitHubIdentity.objects.get(pk=identity_id), backfill=backfill)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=min(60 * (2 ** self.request.retries), 1800))


@shared_task(name='reputation.sync_all_connected_identities')
def sync_all_connected_identities():
    queued = 0
    for identity_id in GitHubIdentity.objects.exclude(oauth_access_token_encrypted='').values_list('id', flat=True):
        sync_identity_task.delay(identity_id)
        queued += 1
    return {'queued': queued}


@shared_task(name='reputation.refresh_all_reputations_and_snapshots')
def refresh_all_reputations_and_snapshots():
    for identity in GitHubIdentity.objects.iterator():
        rebuild_developer_reputation(identity)
    return {'snapshots': capture_leaderboard_snapshots()}
