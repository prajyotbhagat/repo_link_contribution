import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import AuditLog, Contribution, GitHubIdentity, GitHubSyncState, WebhookEvent
from .services.events import process_pending_outbox_events
from .services.github_sync import sync_identity_contributions
from .services.ranking import capture_leaderboard_snapshots
from .services.scoring import rebuild_developer_reputation
from .services.webhook_processor import process_webhook_event, revalidate_pr_contribution

logger = logging.getLogger(__name__)


@shared_task(bind=True, name='reputation.process_webhook_event', max_retries=5)
def process_webhook_event_task(self, event_id):
    try:
        with transaction.atomic():
            event = WebhookEvent.objects.select_for_update().get(pk=event_id)
            if event.status in ('processed', 'ignored'):
                return event.status
        return process_webhook_event(event)
    except WebhookEvent.DoesNotExist:
        logger.warning('WebhookEvent %s no longer exists; skipping task', event_id)
        return 'missing'
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            WebhookEvent.objects.filter(pk=event_id).update(
                status='failed',
                error_message=f"Dead-lettered after {self.max_retries} retries: {exc}"[:2000],
            )
            AuditLog.objects.create(
                action='webhook_dead_lettered',
                target_type='WebhookEvent',
                target_id=str(event_id),
                details={'error': str(exc)[:500], 'retries': self.request.retries},
            )
            logger.error('WebhookEvent %s exhausted retries and was dead-lettered', event_id, exc_info=True)
            raise
        delay = min(60 * (2 ** self.request.retries), 3600)
        logger.warning('Retrying webhook event %s in %ss', event_id, delay, exc_info=True)
        raise self.retry(exc=exc, countdown=delay)


@shared_task(bind=True, name='reputation.sync_identity', max_retries=3)
def sync_identity_task(self, identity_id, backfill=False):
    try:
        identity = GitHubIdentity.objects.get(pk=identity_id)
        return sync_identity_contributions(identity, backfill=backfill)
    except GitHubIdentity.DoesNotExist:
        logger.warning('GitHubIdentity %s not found; skipping sync', identity_id)
        return {'status': 'missing'}
    except Exception as exc:
        raise self.retry(exc=exc, countdown=min(60 * (2 ** self.request.retries), 1800))


@shared_task(name='reputation.sync_all_connected_identities')
def sync_all_connected_identities():
    queued = 0
    for identity_id in GitHubIdentity.objects.exclude(oauth_access_token_encrypted='').values_list('id', flat=True):
        sync_identity_task.delay(identity_id)
        queued += 1
    return {'queued': queued}


@shared_task(name='reputation.reconcile_pending_contributions')
def reconcile_pending_contributions():
    """Periodically re-validate unverified webhook PRs and rebuild stale scores."""
    checked = 0
    verified = 0
    pending_prs = Contribution.objects.filter(
        source='webhook',
        verification_status='under_review',
        suspicious_flag=False,
        is_merged=True,
    ).order_by('-occurred_at')[:50]

    for contrib in pending_prs:
        checked += 1
        if revalidate_pr_contribution(contrib):
            verified += 1
    return {'checked': checked, 'verified': verified}


@shared_task(name='reputation.refresh_all_reputations_and_snapshots')
def refresh_all_reputations_and_snapshots():
    for identity in GitHubIdentity.objects.iterator():
        rebuild_developer_reputation(identity)
    return {'snapshots': capture_leaderboard_snapshots()}


@shared_task(name='reputation.process_outbox_events')
def process_outbox_events():
    """Reliability safety net: drain pending OutboxEvents and stuck webhook deliveries."""
    outbox_res = process_pending_outbox_events(limit=100)
    requeued = 0
    stuck = WebhookEvent.objects.filter(status='pending').order_by('received_at')[:20]
    for ev in stuck:
        try:
            process_webhook_event(ev)
            requeued += 1
        except Exception:
            logger.warning('Pending WebhookEvent %s retry failed during sweep', ev.delivery_id, exc_info=True)
    return {**outbox_res, 'webhook_retried': requeued}


@shared_task(name='reputation.retry_due_failed_syncs')
def retry_due_failed_syncs():
    """Automatically retry GitHub syncs that failed or hit rate limits once backoff elapses."""
    now = timezone.now()
    due_states = GitHubSyncState.objects.select_related('identity').filter(
        status__in=('error', 'rate_limited'),
        next_retry_at__isnull=False,
        next_retry_at__lte=now,
        consecutive_failures__lt=6,
    ).exclude(identity__oauth_access_token_encrypted='')[:20]
    queued = 0
    for state in due_states:
        sync_identity_task.delay(state.identity_id, backfill=not state.initial_backfill_completed)
        queued += 1
    return {'queued': queued}
