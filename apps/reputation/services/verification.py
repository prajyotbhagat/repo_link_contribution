from datetime import timedelta
import re
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.timezone import make_aware
from apps.repositories.models import Issue as RepoIssue, Repository
from apps.reputation.models import Contribution, GitHubIdentity, ReputationNotification
from apps.reputation.services.identity import resolve_or_create_github_identity
from apps.reputation.services.scoring import (
    award_contribution_score,
    calculate_contribution_complexity,
    calculate_repository_significance,
    get_scoring_config,
    reverse_contribution_score,
)


DOCS_PATH_RE = re.compile(r'(^|/)(readme|docs?|changelog|contributing|guide)([./_-]|$)', re.I)
REVERT_TITLE_RE = re.compile(r'^revert\s+["\']?(.+?)["\']?$', re.I)
LINKED_ISSUE_RE = re.compile(r'(?:fixe[sd]?|close[sd]?|resolve[sd]?)\s+#(\d+)', re.I)


def _parse_dt(value):
    if not value:
        return timezone.now()
    dt = parse_datetime(value)
    if not dt:
        return timezone.now()
    return make_aware(dt) if dt.tzinfo is None else dt


def _match_repository(repo_payload: dict | None) -> Repository | None:
    if not repo_payload:
        return None
    gh_id = repo_payload.get('id')
    full_name = repo_payload.get('full_name')
    if gh_id:
        repo = Repository.objects.filter(github_id=gh_id).first()
        if repo:
            return repo
    if full_name:
        return Repository.objects.filter(full_name__iexact=full_name).first()
    return None


def _is_docs_pr(pr: dict, changed_files_list: list[str] | None = None) -> bool:
    labels = [str(l.get('name', '')).lower() for l in pr.get('labels', []) if isinstance(l, dict)]
    if any(lbl in ('documentation', 'docs', 'doc') for lbl in labels):
        return True
    if changed_files_list:
        return all(DOCS_PATH_RE.search(path) for path in changed_files_list)
    title = (pr.get('title') or '').lower()
    return title.startswith('docs:') or title.startswith('doc:')


def _is_significant_feature(pr: dict, changed_files_count: int) -> bool:
    labels = [str(l.get('name', '')).lower() for l in pr.get('labels', []) if isinstance(l, dict)]
    if any(lbl in ('feature', 'enhancement', 'breaking-change', 'major') for lbl in labels) and changed_files_count >= 5:
        return True
    title = (pr.get('title') or '').lower()
    return title.startswith('feat!:') or (title.startswith('feat:') and changed_files_count >= 6)


def _is_spam_pr(pr: dict, changed_files_count: int) -> tuple[bool, str]:
    title = (pr.get('title') or '').strip().lower()
    body = (pr.get('body') or '').strip()
    additions = int(pr.get('additions') or 0)
    deletions = int(pr.get('deletions') or 0)
    if title in ('test', 'asdf', 'update', 'fix', '.') and not body and additions + deletions <= 2:
        return True, 'Low-signal trivial PR flagged for review.'
    if changed_files_count == 0 and additions == 0 and deletions == 0:
        return True, 'Empty diff PR.'
    return False, ''


def _check_daily_burst(identity: GitHubIdentity, repo_full_name: str, contrib_types: list[str], limit: int) -> bool:
    since = timezone.now() - timedelta(days=1)
    count = Contribution.objects.filter(
        identity=identity,
        repository_full_name=repo_full_name,
        contribution_type__in=contrib_types,
        occurred_at__gte=since,
    ).count()
    return count >= limit


def _create_verified_notification(contribution: Contribution):
    ReputationNotification.objects.create(
        user=contribution.identity.user,
        identity=contribution.identity,
        kind='contribution_verified',
        title=f"Contribution verified: {contribution.get_contribution_type_display()}",
        message=f"{contribution.title} in {contribution.repository_full_name}",
        metadata={
            'contribution_id': str(contribution.id),
            'repository': contribution.repository_full_name,
        },
    )


@transaction.atomic
def process_pull_request_event(
    *,
    action: str,
    pr: dict,
    repo_payload: dict,
    source: str = 'webhook',
    changed_files_list: list[str] | None = None,
    live_validated: bool = False,
) -> Contribution | None:
    """Process a GitHub pull request event through verification & scoring."""
    user_data = pr.get('user') or {}
    if not user_data.get('id'):
        return None

    identity = resolve_or_create_github_identity(
        github_user_id=user_data['id'],
        username=user_data.get('login', f"user-{user_data['id']}"),
        avatar_url=user_data.get('avatar_url', ''),
        profile_url=user_data.get('html_url', ''),
        account_type=user_data.get('type', 'User'),
    )

    repo = _match_repository(repo_payload)
    repo_full_name = repo.full_name if repo else repo_payload.get('full_name', '')
    repo_id = repo.github_id if repo else repo_payload.get('id') or repo_full_name
    language = (repo.language if repo else repo_payload.get('language')) or ''
    topics = (repo.topics if repo else repo_payload.get('topics')) or []
    pr_number = pr.get('number')
    external_key = f"pr:{repo_id}:{pr_number}"

    merged = bool(pr.get('merged') or pr.get('merged_at'))
    state = pr.get('state', 'open')
    changed_files = int(pr.get('changed_files') or len(changed_files_list or []))
    commits_count = int(pr.get('commits') or 1)
    review_comments = int(pr.get('review_comments') or 0) + int(pr.get('comments') or 0)
    body_text = pr.get('body') or ''
    linked_issues = LINKED_ISSUE_RE.findall(f"{pr.get('title', '')}\n{body_text}")
    labels = [str(l.get('name', '')).lower() for l in pr.get('labels', []) if isinstance(l, dict)]
    has_tests = any('test' in lbl for lbl in labels) or any(
        'test' in p.lower() for p in (changed_files_list or [])
    )

    significance = calculate_repository_significance(repo, repo_payload)
    is_docs = _is_docs_pr(pr, changed_files_list)
    if merged:
        if is_docs:
            ctype = 'merged_docs_pr'
        elif _is_significant_feature(pr, changed_files):
            ctype = 'significant_feature_pr'
        else:
            ctype = 'merged_pr'
    else:
        ctype = 'pr_opened'

    complexity = calculate_contribution_complexity(
        contribution_type=ctype,
        changed_files=changed_files,
        review_comments=review_comments,
        commits_count=commits_count,
        linked_issues_count=len(linked_issues),
        has_tests=has_tests,
        body_length=len(body_text),
    )

    suspicious = False
    suspicious_reason = ''
    if identity.is_bot:
        verification_status = 'rejected'
        suspicious = True
        suspicious_reason = 'Automated bot account.'
    elif action in ('opened', 'reopened', 'synchronize', 'edited', 'ready_for_review') and not merged:
        verification_status = 'pending'
    elif action == 'closed' and not merged:
        verification_status = 'rejected'
    elif merged and source == 'webhook' and not live_validated:
        # A delivery is an assertion, not proof: a merged webhook must be
        # confirmed through the installation API before it can earn XP.
        verification_status = 'under_review'
        suspicious_reason = 'Awaiting GitHub API validation of merged pull request.'
    elif merged:
        spam, spam_reason = _is_spam_pr(pr, changed_files)
        if spam:
            verification_status = 'under_review'
            suspicious = True
            suspicious_reason = spam_reason
        else:
            verification_status = 'verified'
    else:
        verification_status = 'pending'

    occurred_at = _parse_dt(pr.get('merged_at') or pr.get('closed_at') or pr.get('created_at'))
    defaults = {
        'identity': identity,
        'repository': repo,
        'repository_full_name': repo_full_name,
        'repository_language': language,
        'repository_topics': topics,
        'contribution_type': ctype,
        'verification_status': verification_status,
        'source': source,
        'title': (pr.get('title') or f"PR #{pr_number}")[:500],
        'description': body_text[:4000],
        'github_url': pr.get('html_url', ''),
        'github_number': pr_number,
        'commit_sha': pr.get('merge_commit_sha') or (pr.get('head') or {}).get('sha') or '',
        'pr_state': 'merged' if merged else state,
        'is_merged': merged,
        'is_documentation': is_docs,
        'suspicious_flag': suspicious,
        'suspicious_reason': suspicious_reason,
        'complexity_score': complexity,
        'repository_significance': significance,
        'metadata': {
            'changed_files': changed_files,
            'commits': commits_count,
            'commit_shas': pr.get('commit_shas') or [],
            'review_comments': review_comments,
            'linked_issues': linked_issues,
            'labels': labels,
        },
        'occurred_at': occurred_at,
        'verified_at': timezone.now() if verification_status == 'verified' else None,
    }

    existing = Contribution.objects.filter(external_key=external_key).first()
    if existing and existing.verification_status == 'reversed':
        # Never overwrite a manual/revert reversal back to verified automatically
        return existing

    contribution, created = Contribution.objects.update_or_create(
        external_key=external_key,
        defaults=defaults,
    )

    if verification_status == 'verified':
        if created or not existing or existing.verification_status != 'verified':
            _create_verified_notification(contribution)
        award_contribution_score(contribution)

        # Handle revert PRs: if this merged PR reverts an earlier merged PR in the same repo, reverse the original
        revert_match = REVERT_TITLE_RE.match((pr.get('title') or '').strip())
        if revert_match:
            reverted_title = revert_match.group(1).strip()
            target = Contribution.objects.filter(
                repository_full_name=repo_full_name,
                title__iexact=reverted_title,
                verification_status='verified',
                is_merged=True,
            ).exclude(id=contribution.id).first()
            if target:
                reverse_contribution_score(
                    target,
                    reason=f"Reverted by merged PR #{pr_number}: {contribution.title}",
                )

        # Verify accepted issue resolutions when a merged PR closes a real tracked issue
        for issue_num_str in linked_issues[:2]:
            try:
                issue_num = int(issue_num_str)
            except (TypeError, ValueError):
                continue
            linked_key = f"issue:{repo_id}:{issue_num}"
            linked_issue = Contribution.objects.filter(external_key=linked_key).first()
            repo_issue = RepoIssue.objects.filter(repository=repo, github_issue_number=issue_num).first() if repo else None
            if not linked_issue and not repo_issue:
                continue
            # Anti-abuse: do not award issue resolution if the same developer opened and immediately self-closed a trivial issue
            if linked_issue and linked_issue.identity_id == identity.id and (occurred_at - linked_issue.occurred_at) < timedelta(hours=1):
                continue
            res_key = f"issue_res:{repo_id}:{issue_num}"
            res_existing = Contribution.objects.filter(external_key=res_key).first()
            if res_existing and res_existing.verification_status == 'reversed':
                continue
            issue_title = (linked_issue.title if linked_issue else repo_issue.title) or f"Issue #{issue_num}"
            res_contrib, res_created = Contribution.objects.update_or_create(
                external_key=res_key,
                defaults={
                    'identity': identity,
                    'repository': repo,
                    'repository_full_name': repo_full_name,
                    'repository_language': language,
                    'repository_topics': topics,
                    'contribution_type': 'accepted_issue_resolution',
                    'verification_status': 'verified',
                    'source': source,
                    'title': f"Resolved #{issue_num}: {issue_title}"[:500],
                    'description': f"Resolved by merged PR #{pr_number}",
                    'github_url': (linked_issue.github_url if linked_issue else (repo_issue.issue_url if repo_issue else pr.get('html_url', ''))),
                    'github_number': issue_num,
                    'complexity_score': min(2.0, complexity),
                    'repository_significance': significance,
                    'metadata': {'resolved_by_pr': pr_number, 'issue_number': issue_num},
                    'occurred_at': occurred_at,
                    'verified_at': timezone.now(),
                },
            )
            if res_created or not res_existing or res_existing.verification_status != 'verified':
                _create_verified_notification(res_contrib)
            award_contribution_score(res_contrib)

    return contribution


@transaction.atomic
def process_pull_request_review_event(
    *,
    action: str,
    review: dict,
    pr: dict,
    repo_payload: dict,
    source: str = 'webhook',
) -> Contribution | None:
    reviewer = review.get('user') or {}
    pr_author = pr.get('user') or {}
    if not reviewer.get('id'):
        return None

    identity = resolve_or_create_github_identity(
        github_user_id=reviewer['id'],
        username=reviewer.get('login', f"user-{reviewer['id']}"),
        avatar_url=reviewer.get('avatar_url', ''),
        profile_url=reviewer.get('html_url', ''),
        account_type=reviewer.get('type', 'User'),
    )

    repo = _match_repository(repo_payload)
    repo_full_name = repo.full_name if repo else repo_payload.get('full_name', '')
    repo_id = repo.github_id if repo else repo_payload.get('id') or repo_full_name
    language = (repo.language if repo else repo_payload.get('language')) or ''
    topics = (repo.topics if repo else repo_payload.get('topics')) or []
    review_id = review.get('id')
    external_key = f"review:{repo_id}:{review_id}"

    review_state = (review.get('state') or '').lower()
    body = (review.get('body') or '').strip()
    min_chars = int(get_scoring_config().get('anti_abuse', {}).get('min_substantive_review_chars', 40))

    existing = Contribution.objects.filter(external_key=external_key).first()

    # Self-review protection & dismissed reviews
    is_self_review = pr_author.get('id') and int(reviewer['id']) == int(pr_author['id'])
    if action == 'dismissed' or review_state == 'dismissed':
        if existing:
            if existing.verification_status == 'verified':
                reverse_contribution_score(existing, reason='Pull request review dismissed.')
            elif existing.verification_status != 'reversed':
                existing.verification_status = 'rejected'
                existing.save(update_fields=['verification_status', 'updated_at'])
        return existing

    if existing and existing.verification_status == 'reversed':
        return existing

    if review_state == 'approved':
        ctype = 'approved_review'
    else:
        ctype = 'substantial_review_feedback'

    if identity.is_bot or is_self_review:
        status = 'rejected'
        suspicious = is_self_review
        reason = 'Self-review is ineligible for reputation.' if is_self_review else 'Bot account.'
    elif ctype == 'substantial_review_feedback' and len(body) < min_chars:
        status = 'rejected'
        suspicious = False
        reason = 'Review comment below substantive threshold.'
    elif (not existing or existing.verification_status != 'verified') and _check_daily_burst(
        identity,
        repo_full_name,
        ['approved_review', 'substantial_review_feedback'],
        int(get_scoring_config().get('anti_abuse', {}).get('max_comments_per_repo_per_day', 3)),
    ):
        status = 'under_review'
        suspicious = True
        reason = 'Daily review rate limit reached; queued for review.'
    else:
        status = 'verified'
        suspicious = False
        reason = ''

    significance = calculate_repository_significance(repo, repo_payload)
    complexity = calculate_contribution_complexity(
        contribution_type=ctype,
        review_comments=1,
        body_length=len(body),
    )

    contribution, created = Contribution.objects.update_or_create(
        external_key=external_key,
        defaults={
            'identity': identity,
            'repository': repo,
            'repository_full_name': repo_full_name,
            'repository_language': language,
            'repository_topics': topics,
            'contribution_type': ctype,
            'verification_status': status,
            'source': source,
            'title': f"Review on PR #{pr.get('number')}: {pr.get('title', '')}"[:500],
            'description': body[:4000],
            'github_url': review.get('html_url') or pr.get('html_url', ''),
            'github_number': pr.get('number'),
            'suspicious_flag': suspicious,
            'suspicious_reason': reason,
            'complexity_score': complexity,
            'repository_significance': significance,
            'metadata': {'review_state': review_state, 'pr_number': pr.get('number')},
            'occurred_at': _parse_dt(review.get('submitted_at')),
            'verified_at': timezone.now() if status == 'verified' else None,
        },
    )

    if status == 'verified':
        if created or not existing or existing.verification_status != 'verified':
            _create_verified_notification(contribution)
        award_contribution_score(contribution)

    return contribution


@transaction.atomic
def process_issue_event(
    *,
    action: str,
    issue: dict,
    repo_payload: dict,
    source: str = 'webhook',
) -> Contribution | None:
    if 'pull_request' in issue:
        return None
    author = issue.get('user') or {}
    if not author.get('id'):
        return None

    identity = resolve_or_create_github_identity(
        github_user_id=author['id'],
        username=author.get('login', f"user-{author['id']}"),
        avatar_url=author.get('avatar_url', ''),
        profile_url=author.get('html_url', ''),
        account_type=author.get('type', 'User'),
    )
    repo = _match_repository(repo_payload)
    repo_full_name = repo.full_name if repo else repo_payload.get('full_name', '')
    repo_id = repo.github_id if repo else repo_payload.get('id') or repo_full_name
    language = (repo.language if repo else repo_payload.get('language')) or ''
    topics = (repo.topics if repo else repo_payload.get('topics')) or []
    issue_num = issue.get('number')
    external_key = f"issue:{repo_id}:{issue_num}"

    labels = [str(l.get('name', '')).lower() for l in issue.get('labels', []) if isinstance(l, dict)]
    body = (issue.get('body') or '').strip()
    min_bug_chars = int(get_scoring_config().get('anti_abuse', {}).get('min_meaningful_bug_chars', 50))
    is_bug = any('bug' in lbl for lbl in labels) or 'reproduce' in body.lower() or 'expected' in body.lower()

    existing = Contribution.objects.filter(external_key=external_key).first()

    if action == 'reopened':
        res_existing = Contribution.objects.filter(external_key=f"issue_res:{repo_id}:{issue_num}").first()
        if res_existing and res_existing.verification_status == 'verified':
            reverse_contribution_score(res_existing, reason='Linked issue reopened.')
        if existing and existing.contribution_type == 'accepted_issue_resolution' and existing.verification_status == 'verified':
            reverse_contribution_score(existing, reason='Issue reopened.')
        elif existing and existing.verification_status == 'rejected':
            existing.verification_status = 'pending'
            existing.save(update_fields=['verification_status', 'updated_at'])
        return existing

    if action == 'closed':
        reason_state = issue.get('state_reason')
        if reason_state in ('not_planned', 'duplicate'):
            if existing:
                if existing.verification_status == 'verified':
                    reverse_contribution_score(existing, reason=f'Issue closed as {reason_state}.')
                elif existing.verification_status != 'reversed':
                    existing.verification_status = 'rejected'
                    existing.save(update_fields=['verification_status', 'updated_at'])
            return existing
        # Verify accepted bug report only if closed as completed
        if existing and existing.verification_status == 'pending' and is_bug and len(body) >= min_bug_chars and not identity.is_bot:
            existing.verification_status = 'verified'
            existing.verified_at = timezone.now()
            existing.save(update_fields=['verification_status', 'verified_at', 'updated_at'])
            _create_verified_notification(existing)
            award_contribution_score(existing)
            return existing
        return existing

    if existing and existing.verification_status == 'reversed':
        return existing

    # Opened / labeled / edited
    if identity.is_bot:
        status = 'rejected'
        suspicious = True
        reason = 'Automated bot account.'
    elif not is_bug or len(body) < min_bug_chars:
        status = 'pending'
        suspicious = False
        reason = ''
    elif (not existing or existing.verification_status != 'verified') and _check_daily_burst(
        identity,
        repo_full_name,
        ['meaningful_bug_report'],
        int(get_scoring_config().get('anti_abuse', {}).get('max_issues_per_repo_per_day', 5)),
    ):
        status = 'under_review'
        suspicious = True
        reason = 'Possible issue farming burst detected.'
    else:
        status = 'verified'
        suspicious = False
        reason = ''

    significance = calculate_repository_significance(repo, repo_payload)
    complexity = calculate_contribution_complexity(
        contribution_type='meaningful_bug_report',
        body_length=len(body),
    )

    contribution, created = Contribution.objects.update_or_create(
        external_key=external_key,
        defaults={
            'identity': identity,
            'repository': repo,
            'repository_full_name': repo_full_name,
            'repository_language': language,
            'repository_topics': topics,
            'contribution_type': 'meaningful_bug_report',
            'verification_status': status,
            'source': source,
            'title': (issue.get('title') or f"Issue #{issue_num}")[:500],
            'description': body[:4000],
            'github_url': issue.get('html_url', ''),
            'github_number': issue_num,
            'suspicious_flag': suspicious,
            'suspicious_reason': reason,
            'complexity_score': complexity,
            'repository_significance': significance,
            'metadata': {'labels': labels, 'state': issue.get('state')},
            'occurred_at': _parse_dt(issue.get('created_at')),
            'verified_at': timezone.now() if status == 'verified' else None,
        },
    )

    if status == 'verified':
        if created or not existing or existing.verification_status != 'verified':
            _create_verified_notification(contribution)
        award_contribution_score(contribution)

    return contribution


@transaction.atomic
def process_issue_comment_event(
    *,
    action: str,
    comment: dict,
    issue: dict,
    repo_payload: dict,
    source: str = 'webhook',
) -> Contribution | None:
    """Process issue_comment events safely without allowing unlimited comment farming."""
    commenter = comment.get('user') or {}
    if not commenter.get('id') or not comment.get('id'):
        return None

    repo = _match_repository(repo_payload)
    repo_full_name = repo.full_name if repo else repo_payload.get('full_name', '')
    repo_id = repo.github_id if repo else repo_payload.get('id') or repo_full_name
    ext_key = f"issue_comment:{repo_id}:{comment.get('id')}"

    existing = Contribution.objects.filter(external_key=ext_key).first()
    if action == 'deleted':
        if existing:
            if existing.verification_status == 'verified':
                reverse_contribution_score(existing, reason='Issue comment deleted.')
            elif existing.verification_status != 'reversed':
                existing.verification_status = 'rejected'
                existing.save(update_fields=['verification_status', 'updated_at'])
        return existing

    # Only PR-conversation comments from non-authors with substantial technical content can be considered
    is_pr_comment = 'pull_request' in issue
    issue_author = issue.get('user') or {}
    if not is_pr_comment or (issue_author.get('id') and int(commenter['id']) == int(issue_author['id'])):
        return None

    body = (comment.get('body') or '').strip()
    min_chars = int(get_scoring_config().get('anti_abuse', {}).get('min_substantive_review_chars', 40))
    if len(body) < min_chars:
        return None

    synthetic_review = {
        'id': f"ic-{comment.get('id')}",
        'user': commenter,
        'state': 'commented',
        'body': body,
        'html_url': comment.get('html_url', ''),
        'submitted_at': comment.get('created_at'),
    }
    return process_pull_request_review_event(
        action='submitted',
        review=synthetic_review,
        pr=issue,
        repo_payload=repo_payload,
        source=source,
    )


@transaction.atomic
def process_release_event(
    *,
    action: str,
    release: dict,
    repo_payload: dict,
    source: str = 'webhook',
) -> Contribution | None:
    """Process published GitHub releases for verified_release_contribution scoring."""
    if action not in ('published', 'released') or release.get('draft'):
        return None
    author = release.get('author') or {}
    if not author.get('id') or not release.get('id'):
        return None

    identity = resolve_or_create_github_identity(
        github_user_id=author['id'],
        username=author.get('login', f"user-{author['id']}"),
        avatar_url=author.get('avatar_url', ''),
        profile_url=author.get('html_url', ''),
        account_type=author.get('type', 'User'),
    )
    repo = _match_repository(repo_payload)
    repo_full_name = repo.full_name if repo else repo_payload.get('full_name', '')
    repo_id = repo.github_id if repo else repo_payload.get('id') or repo_full_name
    language = (repo.language if repo else repo_payload.get('language')) or ''
    topics = (repo.topics if repo else repo_payload.get('topics')) or []
    ext_key = f"release:{repo_id}:{release.get('id')}"

    existing = Contribution.objects.filter(external_key=ext_key).first()
    if existing and existing.verification_status == 'reversed':
        return existing

    status = 'rejected' if identity.is_bot else 'verified'
    tag = release.get('tag_name') or release.get('name') or 'Release'
    body = (release.get('body') or '').strip()

    contribution, created = Contribution.objects.update_or_create(
        external_key=ext_key,
        defaults={
            'identity': identity,
            'repository': repo,
            'repository_full_name': repo_full_name,
            'repository_language': language,
            'repository_topics': topics,
            'contribution_type': 'verified_release_contribution',
            'verification_status': status,
            'source': source,
            'title': f"Release {tag}: {release.get('name') or tag}"[:500],
            'description': body[:4000],
            'github_url': release.get('html_url', ''),
            'suspicious_flag': identity.is_bot,
            'suspicious_reason': 'Automated bot account.' if identity.is_bot else '',
            'complexity_score': calculate_contribution_complexity(
                contribution_type='verified_release_contribution',
                body_length=len(body),
            ),
            'repository_significance': calculate_repository_significance(repo, repo_payload),
            'metadata': {'tag_name': tag, 'prerelease': bool(release.get('prerelease'))},
            'occurred_at': _parse_dt(release.get('published_at') or release.get('created_at')),
            'verified_at': timezone.now() if status == 'verified' else None,
        },
    )

    if status == 'verified':
        if created or not existing or existing.verification_status != 'verified':
            _create_verified_notification(contribution)
        award_contribution_score(contribution)

    return contribution


@transaction.atomic
def process_push_event(*, payload: dict, source: str = 'webhook') -> list[Contribution]:
    """Track push commits safely without awarding unlimited commit points or duplicating PR commits."""
    repo_payload = payload.get('repository') or {}
    repo = _match_repository(repo_payload)
    repo_full_name = repo.full_name if repo else repo_payload.get('full_name', '')
    repo_id = repo.github_id if repo else repo_payload.get('id') or repo_full_name
    language = (repo.language if repo else repo_payload.get('language')) or ''
    topics = (repo.topics if repo else repo_payload.get('topics')) or []
    sender = payload.get('sender') or {}
    if not sender.get('id'):
        return []

    identity = resolve_or_create_github_identity(
        github_user_id=sender['id'],
        username=sender.get('login', f"user-{sender['id']}"),
        avatar_url=sender.get('avatar_url', ''),
        profile_url=sender.get('html_url', ''),
        account_type=sender.get('type', 'User'),
    )

    merged_prs = Contribution.objects.filter(
        repository_full_name=repo_full_name,
        is_merged=True,
    ).only('commit_sha', 'metadata')
    merged_shas = set()
    for pr_c in merged_prs:
        if pr_c.commit_sha:
            merged_shas.add(pr_c.commit_sha)
        for s in (pr_c.metadata or {}).get('commit_shas') or []:
            merged_shas.add(s)

    created_records = []
    for commit in (payload.get('commits') or [])[:20]:
        sha = commit.get('id')
        if not sha or sha in merged_shas:
            continue

        ext_key = f"commit:{repo_id}:{sha}"
        msg = (commit.get('message') or '').splitlines()[0][:500]
        rec, _ = Contribution.objects.get_or_create(
            external_key=ext_key,
            defaults={
                'identity': identity,
                'repository': repo,
                'repository_full_name': repo_full_name,
                'repository_language': language,
                'repository_topics': topics,
                'contribution_type': 'commit',
                'verification_status': 'verified' if not identity.is_bot else 'rejected',
                'source': source,
                'title': msg or f"Commit {sha[:7]}",
                'github_url': commit.get('url', ''),
                'commit_sha': sha,
                'complexity_score': 0.3,
                'repository_significance': calculate_repository_significance(repo, repo_payload),
                'metadata': {'ref': payload.get('ref', '')},
                'occurred_at': _parse_dt(commit.get('timestamp')),
                'verified_at': timezone.now() if not identity.is_bot else None,
            },
        )
        created_records.append(rec)

    return created_records
