"""Centralized transactional outbox & downstream event fan-out for verified GitHub contributions."""

import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.repositories.models import Contribution as TrackedContribution, SavedIssue
from apps.reputation.models import Contribution, GitHubIdentity, GitHubSyncState, OutboxEvent
from apps.reputation.services.learning import evaluate_issue_guide_steps, evaluate_learning_progress

logger = logging.getLogger(__name__)


def get_or_create_sync_state(identity: GitHubIdentity) -> GitHubSyncState:
    state, _ = GitHubSyncState.objects.get_or_create(
        identity=identity,
        defaults={'status': identity.sync_status or 'idle'},
    )
    return state


def bump_identity_version(identity: GitHubIdentity) -> int:
    """Increment the identity's live state_version so polling/SSE clients detect updates instantly."""
    state = get_or_create_sync_state(identity)
    return state.bump_version(save=True)


def emit_outbox_event(
    *,
    event_type: str,
    payload: dict | None = None,
    identity: GitHubIdentity | None = None,
    user=None,
    dedup_key: str | None = None,
) -> OutboxEvent | None:
    """Persist an OutboxEvent inside the current DB transaction (idempotent if dedup_key is given)."""
    target_user = user if user is not None else (identity.user if identity else None)
    if dedup_key:
        existing = OutboxEvent.objects.filter(dedup_key=dedup_key).first()
        if existing:
            return existing
    try:
        return OutboxEvent.objects.create(
            event_type=event_type,
            dedup_key=dedup_key or None,
            user=target_user,
            identity=identity,
            payload=payload or {},
            status='pending',
        )
    except IntegrityError:
        return OutboxEvent.objects.filter(dedup_key=dedup_key).first()


def _sync_tracked_issues_for_contribution(contribution: Contribution) -> None:
    """Keep legacy SavedIssue and repositories.Contribution in sync with verified GitHub PRs."""
    user = contribution.identity.user
    if not user:
        return
    if contribution.contribution_type not in (
        'pr_opened', 'merged_pr', 'merged_docs_pr', 'significant_feature_pr', 'accepted_issue_resolution'
    ):
        return

    meta = contribution.metadata or {}
    linked_nums = {str(n) for n in (meta.get('linked_issues') or [])}
    if contribution.github_number and contribution.contribution_type == 'accepted_issue_resolution':
        linked_nums.add(str(contribution.github_number))
    if not linked_nums:
        return

    new_saved_status = 'merged' if contribution.is_merged or contribution.contribution_type == 'accepted_issue_resolution' else 'in_progress'
    new_contrib_status = 'merged' if new_saved_status == 'merged' else 'submitted'

    for num_str in linked_nums:
        if not num_str.isdigit():
            continue
        num = int(num_str)
        SavedIssue.objects.filter(
            user=user,
            issue__repository__full_name__iexact=contribution.repository_full_name,
            issue__github_issue_number=num,
        ).exclude(status='merged').update(status=new_saved_status, updated_at=timezone.now())

        TrackedContribution.objects.filter(
            user=user,
            issue__repository__full_name__iexact=contribution.repository_full_name,
            issue__github_issue_number=num,
        ).exclude(status='merged').update(status=new_contrib_status, updated_at=timezone.now())


def _sync_companion_for_contribution(contribution: Contribution, newly_completed_milestones: list) -> None:
    """Notify Radar Octocat companion of verified GitHub activity without breaking core transactions."""
    user = contribution.identity.user
    if not user or contribution.identity.is_bot:
        return
    try:
        from apps.companion.services import get_or_create_profile, record_companion_event

        profile = get_or_create_profile(user)
        if contribution.is_merged or contribution.contribution_type in ('merged_pr', 'merged_docs_pr', 'significant_feature_pr'):
            event_type = 'contribution_complete'
        elif contribution.contribution_type == 'pr_opened':
            event_type = 'contribution_start'
        else:
            return
        record_companion_event(
            profile,
            event_type=event_type,
            target_id=f"gh:{contribution.external_key}",
            metadata={
                'repository': contribution.repository_full_name,
                'title': contribution.title[:120],
                'milestones_unlocked': [m.milestone.slug for m in newly_completed_milestones],
            },
        )
    except Exception:
        logger.debug('Companion sync skipped for contribution %s', contribution.id, exc_info=True)


def dispatch_contribution_effects(contribution: Contribution, *, sync_inline: bool = True) -> None:
    """Record an outbox event and immediately propagate downstream effects when safe.

    Downstream steps:
    1. Sync linked SavedIssue & repositories.Contribution statuses.
    2. Evaluate Learn with Guide automatic milestones.
    3. Evaluate issue-specific LearnWithBugsGuide steps on saved/tracked issues in the same repo.
    4. Sync Radar Octocat companion XP/mood/achievements.
    5. Bump GitHubSyncState.state_version for real-time frontend refresh.
    """
    identity = contribution.identity
    dedup = f"contrib_effect:{contribution.id}:{contribution.contribution_type}:{contribution.verification_status}"
    event = emit_outbox_event(
        event_type='contribution_registered',
        dedup_key=dedup,
        identity=identity,
        user=identity.user,
        payload={
            'contribution_id': str(contribution.id),
            'contribution_type': contribution.contribution_type,
            'verification_status': contribution.verification_status,
            'repository_full_name': contribution.repository_full_name,
        },
    )

    if sync_inline and event and event.status != 'published':
        _apply_outbox_event(event)


def _apply_outbox_event(event: OutboxEvent) -> bool:
    """Execute a single OutboxEvent idempotently."""
    try:
        event.attempts += 1
        identity = event.identity
        user = event.user or (identity.user if identity else None)

        if event.event_type == 'contribution_registered':
            contrib_id = (event.payload or {}).get('contribution_id')
            contrib = Contribution.objects.select_related('identity', 'identity__user').filter(id=contrib_id).first()
            if contrib:
                _sync_tracked_issues_for_contribution(contrib)
                newly_completed = []
                if user:
                    newly_completed = evaluate_learning_progress(user, identity=contrib.identity, emit_notifications=True)
                    # Evaluate any saved/tracked issue guides in the same repo
                    saved_issues = SavedIssue.objects.filter(
                        user=user,
                        issue__repository__full_name__iexact=contrib.repository_full_name,
                    ).select_related('issue__repository')[:10]
                    for si in saved_issues:
                        evaluate_issue_guide_steps(user, si.issue, identity=contrib.identity)
                _sync_companion_for_contribution(contrib, newly_completed)
                bump_identity_version(contrib.identity)

        elif event.event_type == 'sync_completed':
            if identity and user:
                evaluate_learning_progress(user, identity=identity, emit_notifications=True)
            if identity:
                bump_identity_version(identity)

        event.status = 'published'
        event.published_at = timezone.now()
        event.last_error = ''
        event.save(update_fields=['status', 'published_at', 'attempts', 'last_error'])
        return True
    except Exception as exc:
        logger.exception('OutboxEvent %s processing failed', event.id)
        event.status = 'failed' if event.attempts >= 5 else 'pending'
        event.last_error = str(exc)[:1000]
        event.save(update_fields=['status', 'attempts', 'last_error'])
        return False


def process_pending_outbox_events(limit: int = 100) -> dict:
    """Drain pending outbox events (invoked by Celery Beat as reliability safety net)."""
    processed = 0
    failed = 0
    with transaction.atomic():
        events = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(status='pending')
            .order_by('created_at')[:limit]
        )
    for event in events:
        if _apply_outbox_event(event):
            processed += 1
        else:
            failed += 1
    return {'processed': processed, 'failed': failed}
