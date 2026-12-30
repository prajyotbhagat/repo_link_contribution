import hashlib
import hmac
import logging
import requests
from django.conf import settings
from django.utils import timezone
from apps.crawler.github_app import GitHubAppAuth
from apps.repositories.models import Repository
from apps.reputation.models import GitHubInstallation, WebhookEvent
from apps.reputation.services.verification import (
    process_discussion_comment_event,
    process_discussion_event,
    process_issue_comment_event,
    process_issue_event,
    process_pull_request_event,
    process_pull_request_review_event,
    process_push_event,
    process_release_event,
    process_repository_event,
)

logger = logging.getLogger(__name__)

SUPPORTED_WEBHOOK_EVENTS = {
    'pull_request',
    'pull_request_review',
    'pull_request_review_comment',
    'issues',
    'issue_comment',
    'discussion',
    'discussion_comment',
    'repository',
    'push',
    'release',
    'installation',
    'installation_repositories',
    'ping',
}


def verify_github_signature(raw_body: bytes, signature_header: str, secret: str | None = None) -> bool:
    """Verify X-Hub-Signature-256 against the raw request body using constant-time comparison."""
    webhook_secret = secret if secret is not None else getattr(settings, 'GITHUB_WEBHOOK_SECRET', '')
    if not webhook_secret or not signature_header:
        return False
    if not signature_header.startswith('sha256='):
        return False
    expected = 'sha256=' + hmac.new(
        webhook_secret.encode('utf-8'),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _fetch_pr_validation_context(repo_full_name: str, pr_number: int, installation_id: int | None):
    """Best-effort live GitHub API check so merged PR state & changed files are validated."""
    if not installation_id and repo_full_name:
        inst = GitHubInstallation.objects.filter(
            is_active=True,
            installed_repositories__full_name__iexact=repo_full_name,
        ).first()
        if inst:
            installation_id = inst.installation_id
    auth = GitHubAppAuth(installation_id=installation_id) if installation_id else GitHubAppAuth()
    if not auth.configured:
        return None, []
    try:
        headers = auth.headers()
        pr_resp = requests.get(
            f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}",
            headers=headers,
            timeout=15,
        )
        if pr_resp.status_code != 200:
            return None, []
        files_resp = requests.get(
            f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}/files",
            headers=headers,
            params={'per_page': 50},
            timeout=15,
        )
        files = [f.get('filename', '') for f in files_resp.json()] if files_resp.status_code == 200 else []
        return pr_resp.json(), files
    except Exception:
        logger.warning('Could not validate PR #%s on %s via GitHub API', pr_number, repo_full_name, exc_info=True)
        return None, []


def revalidate_pr_contribution(contribution) -> bool:
    """Re-validate an under_review webhook PR against the live GitHub API."""
    if not contribution.github_number or not contribution.repository_full_name:
        return False
    verified_pr, changed_files = _fetch_pr_validation_context(
        contribution.repository_full_name,
        contribution.github_number,
        None,
    )
    if not verified_pr:
        return False
    repo_payload = dict((verified_pr.get('base') or {}).get('repo') or {})
    if not repo_payload.get('full_name'):
        repo_payload['full_name'] = contribution.repository_full_name
    if not repo_payload.get('id'):
        if contribution.repository_id and contribution.repository:
            repo_payload['id'] = contribution.repository.github_id
        elif contribution.external_key.startswith('pr:'):
            parts = contribution.external_key.split(':', 2)
            if len(parts) == 3 and parts[1].isdigit():
                repo_payload['id'] = int(parts[1])
    updated = process_pull_request_event(
        action='closed' if verified_pr.get('state') == 'closed' else 'synchronize',
        pr=verified_pr,
        repo_payload=repo_payload,
        source='webhook',
        changed_files_list=changed_files,
        live_validated=True,
    )
    return bool(updated and updated.verification_status == 'verified')


def _upsert_installation(installation_payload: dict, repositories_list: list[dict] | None = None, active: bool = True):
    inst_id = installation_payload.get('id')
    if not inst_id:
        return None
    account = installation_payload.get('account') or {}
    installation, _ = GitHubInstallation.objects.update_or_create(
        installation_id=inst_id,
        defaults={
            'account_id': account.get('id') or 0,
            'account_login': account.get('login', ''),
            'account_type': account.get('type', 'User'),
            'target_type': installation_payload.get('target_type', 'User'),
            'repository_selection': installation_payload.get('repository_selection', 'selected'),
            'permissions': installation_payload.get('permissions') or {},
            'events': installation_payload.get('events') or [],
            'suspended_at': timezone.now() if installation_payload.get('suspended_at') else None,
            'is_active': active and not installation_payload.get('suspended_at'),
        },
    )
    if repositories_list:
        repo_ids = [r.get('id') for r in repositories_list if r.get('id')]
        matched_repos = Repository.objects.filter(github_id__in=repo_ids)
        installation.installed_repositories.add(*matched_repos)
    return installation


def process_webhook_event(event: WebhookEvent) -> str:
    """Process a persisted WebhookEvent asynchronously and update status."""
    event.status = 'processing'
    event.save(update_fields=['status'])

    payload = event.payload or {}
    etype = event.event_type
    action = event.action or payload.get('action', '')
    inst_payload = payload.get('installation') or {}
    inst_id = inst_payload.get('id')

    try:
        if etype == 'ping':
            event.status = 'processed'
            event.processed_at = timezone.now()
            event.save(update_fields=['status', 'processed_at'])
            return 'processed'

        if etype == 'installation':
            is_active = action not in ('deleted', 'suspend')
            installation = _upsert_installation(
                inst_payload,
                repositories_list=payload.get('repositories') or [],
                active=is_active,
            )
            if installation:
                event.installation = installation
            event.status = 'processed'
            event.processed_at = timezone.now()
            event.save(update_fields=['installation', 'status', 'processed_at'])
            return 'processed'

        if etype == 'installation_repositories':
            installation = _upsert_installation(inst_payload, active=True)
            if installation:
                event.installation = installation
                added_ids = [r.get('id') for r in (payload.get('repositories_added') or []) if r.get('id')]
                removed_ids = [r.get('id') for r in (payload.get('repositories_removed') or []) if r.get('id')]
                if added_ids:
                    installation.installed_repositories.add(*Repository.objects.filter(github_id__in=added_ids))
                if removed_ids:
                    installation.installed_repositories.remove(*Repository.objects.filter(github_id__in=removed_ids))
            event.status = 'processed'
            event.processed_at = timezone.now()
            event.save(update_fields=['installation', 'status', 'processed_at'])
            return 'processed'

        repo_payload = payload.get('repository') or {}

        if etype == 'pull_request':
            pr = payload.get('pull_request') or {}
            verified_pr, changed_files = _fetch_pr_validation_context(
                repo_payload.get('full_name', ''),
                pr.get('number'),
                inst_id,
            )
            effective_pr = verified_pr or pr
            process_pull_request_event(
                action=action,
                pr=effective_pr,
                repo_payload=repo_payload,
                source='webhook',
                changed_files_list=changed_files,
                live_validated=verified_pr is not None,
            )
            event.status = 'processed'

        elif etype == 'pull_request_review':
            review = payload.get('review') or {}
            pr = payload.get('pull_request') or {}
            process_pull_request_review_event(
                action=action,
                review=review,
                pr=pr,
                repo_payload=repo_payload,
                source='webhook',
            )
            event.status = 'processed'

        elif etype == 'pull_request_review_comment':
            comment = payload.get('comment') or {}
            pr = payload.get('pull_request') or {}
            # Treat substantive review comments via the same review verification path (with daily burst limit)
            synthetic_review = {
                'id': f"rc-{comment.get('id')}",
                'user': comment.get('user'),
                'state': 'commented',
                'body': comment.get('body', ''),
                'html_url': comment.get('html_url', ''),
                'submitted_at': comment.get('created_at'),
            }
            process_pull_request_review_event(
                action='submitted',
                review=synthetic_review,
                pr=pr,
                repo_payload=repo_payload,
                source='webhook',
            )
            event.status = 'processed'

        elif etype == 'issues':
            issue = payload.get('issue') or {}
            process_issue_event(
                action=action,
                issue=issue,
                repo_payload=repo_payload,
                source='webhook',
            )
            event.status = 'processed'

        elif etype == 'issue_comment':
            comment = payload.get('comment') or {}
            issue = payload.get('issue') or {}
            process_issue_comment_event(
                action=action,
                comment=comment,
                issue=issue,
                repo_payload=repo_payload,
                source='webhook',
            )
            event.status = 'processed'

        elif etype == 'release':
            release = payload.get('release') or {}
            process_release_event(
                action=action,
                release=release,
                repo_payload=repo_payload,
                source='webhook',
            )
            event.status = 'processed'

        elif etype == 'push':
            process_push_event(payload=payload, source='webhook')
            event.status = 'processed'

        elif etype == 'repository':
            process_repository_event(
                action=action,
                repo_payload=repo_payload,
                sender=payload.get('sender') or {},
                source='webhook',
                webhook_event=event,
            )
            event.status = 'processed'

        elif etype == 'discussion':
            discussion = payload.get('discussion') or {}
            process_discussion_event(
                action=action,
                discussion=discussion,
                repo_payload=repo_payload,
                source='webhook',
                webhook_event=event,
            )
            event.status = 'processed'

        elif etype == 'discussion_comment':
            comment = payload.get('comment') or {}
            discussion = payload.get('discussion') or {}
            process_discussion_comment_event(
                action=action,
                comment=comment,
                discussion=discussion,
                repo_payload=repo_payload,
                source='webhook',
                webhook_event=event,
            )
            event.status = 'processed'

        else:
            event.status = 'ignored'

        event.processed_at = timezone.now()
        event.save(update_fields=['status', 'processed_at'])
        return event.status

    except Exception as exc:
        logger.exception('Webhook event processing failed for %s', event.delivery_id)
        event.status = 'failed'
        event.error_message = str(exc)[:2000]
        event.retry_count += 1
        event.save(update_fields=['status', 'error_message', 'retry_count'])
        raise
