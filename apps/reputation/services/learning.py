"""Automatic Learn with Guide milestone and issue-guide step evaluation engine."""

from datetime import timedelta
import logging
import re

from django.db import transaction
from django.utils import timezone

from apps.repositories.models import Issue as RepoIssue
from apps.reputation.models import (
    Contribution,
    GitHubIdentity,
    GitHubSyncState,
    GuideStepProgress,
    LearningMilestone,
    UserLearningProgress,
)
from apps.reputation.services.notifications import notify_user_once

logger = logging.getLogger(__name__)

# Ordered learning journey milestones.
# Automatic milestones require verifiable GitHub contribution evidence.
# Manual milestones are strictly for educational/conceptual activities.
DEFAULT_MILESTONES = [
    {
        'slug': 'explore-open-source-basics',
        'title': 'Understand the Open-Source Workflow',
        'description': 'Read how forks, branches, commits, issues, and pull requests connect on GitHub.',
        'guide_tip': 'A good first contribution starts by reading a repo README, CONTRIBUTING.md, and picking a scoped issue.',
        'category': 'education',
        'verification_mode': 'manual',
        'condition_type': 'manual_reading',
        'condition_config': {},
        'order': 1,
        'prerequisite_slug': None,
        'xp_reward': 0,
    },
    {
        'slug': 'create-first-repo',
        'title': 'Create your first repository',
        'description': 'Create a public GitHub repository to practice version control and collaboration.',
        'guide_tip': 'Automatically verified as soon as a repository creation event or synced owned repository is detected.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'repo_created',
        'condition_config': {'types': ['repo_created']},
        'order': 2,
        'prerequisite_slug': 'explore-open-source-basics',
        'xp_reward': 10,
    },
    {
        'slug': 'make-first-commit',
        'title': 'Make your first commit',
        'description': 'Author a meaningful commit with a clear commit message on GitHub.',
        'guide_tip': 'Keep commit messages concise and descriptive (e.g., "fix: handle empty config in loader").',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'commit',
        'condition_config': {'types': ['commit']},
        'order': 3,
        'prerequisite_slug': 'create-first-repo',
        'xp_reward': 5,
    },
    {
        'slug': 'push-your-code',
        'title': 'Push your code',
        'description': 'Push a local branch or commit to a remote GitHub repository.',
        'guide_tip': 'Automatically verified via GitHub push webhook events (with ref metadata) or pushed commits.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'push',
        'condition_config': {'types': ['commit'], 'require_push_ref': True},
        'order': 4,
        'prerequisite_slug': 'make-first-commit',
        'xp_reward': 5,
    },
    {
        'slug': 'create-an-issue',
        'title': 'Create an issue',
        'description': 'Open a clear, reproducible issue or feature request on GitHub.',
        'guide_tip': 'Include steps to reproduce, expected behavior, and actual behavior for bug reports.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'issue_opened',
        'condition_config': {'types': ['meaningful_bug_report']},
        'order': 5,
        'prerequisite_slug': 'push-your-code',
        'xp_reward': 5,
    },
    {
        'slug': 'create-pull-request',
        'title': 'Create a pull request',
        'description': 'Open a pull request proposing a code or documentation change.',
        'guide_tip': 'Reference related issues using "Closes #<number>" so RepoRadar tracks resolution automatically.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'pr_opened',
        'condition_config': {'types': ['pr_opened', 'merged_pr', 'merged_docs_pr', 'significant_feature_pr']},
        'order': 6,
        'prerequisite_slug': 'create-an-issue',
        'xp_reward': 10,
    },
    {
        'slug': 'review-others-pr',
        'title': "Review someone else's PR",
        'description': 'Submit a constructive code review or approval on another developer’s pull request.',
        'guide_tip': 'Self-reviews do not count. Focus on clarity, edge cases, tests, and maintainability.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'review_submitted',
        'condition_config': {'types': ['approved_review', 'substantial_review_feedback']},
        'order': 7,
        'prerequisite_slug': 'create-pull-request',
        'xp_reward': 10,
    },
    {
        'slug': 'get-pr-merged',
        'title': 'Get your PR merged',
        'description': 'Have a verified pull request accepted and merged into a repository.',
        'guide_tip': 'Automatically completed when GitHub confirms your PR is merged via webhook or API sync.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'merged_pr',
        'condition_config': {'types': ['merged_pr', 'merged_docs_pr', 'significant_feature_pr']},
        'order': 8,
        'prerequisite_slug': 'review-others-pr',
        'xp_reward': 20,
    },
    {
        'slug': 'participate-discussions',
        'title': 'Participate in discussions',
        'description': 'Start a GitHub Discussion or post a helpful reply in a repository discussion.',
        'guide_tip': 'Help others debug issues, propose ideas, or answer questions in GitHub Discussions.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'discussion_activity',
        'condition_config': {'types': ['discussion', 'discussion_comment']},
        'order': 9,
        'prerequisite_slug': 'get-pr-merged',
        'xp_reward': 5,
    },
    {
        'slug': 'resolve-linked-issue',
        'title': 'Resolve a tracked issue',
        'description': 'Merge a pull request that resolves a real tracked GitHub issue.',
        'guide_tip': 'Link your PR to an existing issue with "Fixes #<number>" to earn resolution credit.',
        'category': 'github_activity',
        'verification_mode': 'automatic',
        'condition_type': 'issue_resolved',
        'condition_config': {'types': ['accepted_issue_resolution']},
        'order': 10,
        'prerequisite_slug': 'participate-discussions',
        'xp_reward': 15,
    },
    {
        'slug': 'complete-contribution-reflection',
        'title': 'Complete contribution checklist & reflection',
        'description': 'Review what you learned from contributing and note your next open-source goal.',
        'guide_tip': 'This conceptual reflection step can be marked done manually once you finish reviewing your journey.',
        'category': 'education',
        'verification_mode': 'manual',
        'condition_type': 'manual_quiz',
        'condition_config': {},
        'order': 11,
        'prerequisite_slug': 'resolve-linked-issue',
        'xp_reward': 0,
    },
]

# Keywords to classify individual issue-level LearnWithBugsGuide steps.
_PR_STEP_RE = re.compile(r'\b(open|create|submit|raise)\s+(a\s+)?(pull\s+request|pr)\b', re.I)
_MERGE_STEP_RE = re.compile(r'\b(merge|land)\s+(your\s+|the\s+|a\s+)?(pull\s+request|pr)\b', re.I)
_PUSH_STEP_RE = re.compile(r'\b(push|publish)\b.*\b(branch|commit|fork|changes|code|github|remote)\b', re.I)
_COMMIT_STEP_RE = re.compile(r'\b(make|create|write|stage)\s+(a\s+|your\s+)?commit\b|\bgit\s+commit\b', re.I)
_REVIEW_STEP_RE = re.compile(r'\b(review|address\s+review|respond\s+to\s+review)\b', re.I)


def ensure_default_milestones() -> list[LearningMilestone]:
    """Idempotently seed/refresh default LearningMilestone records in the database."""
    by_slug: dict[str, LearningMilestone] = {}
    for item in DEFAULT_MILESTONES:
        obj, _ = LearningMilestone.objects.update_or_create(
            slug=item['slug'],
            defaults={
                'title': item['title'],
                'description': item['description'],
                'guide_tip': item['guide_tip'],
                'category': item['category'],
                'verification_mode': item['verification_mode'],
                'condition_type': item['condition_type'],
                'condition_config': item['condition_config'],
                'order': item['order'],
                'xp_reward': item['xp_reward'],
                'is_active': True,
            },
        )
        by_slug[item['slug']] = obj

    for item in DEFAULT_MILESTONES:
        prereq_slug = item.get('prerequisite_slug')
        prereq_obj = by_slug.get(prereq_slug) if prereq_slug else None
        current = by_slug[item['slug']]
        if current.prerequisite_id != (prereq_obj.id if prereq_obj else None):
            current.prerequisite = prereq_obj
            current.save(update_fields=['prerequisite', 'updated_at'])

    return list(LearningMilestone.objects.filter(is_active=True).order_by('order', 'id'))


def _find_evidence_for_milestone(milestone: LearningMilestone, contributions_qs):
    """Return the earliest verified/eligible Contribution proving completion of milestone, or None."""
    if milestone.verification_mode != 'automatic':
        return None

    cfg = milestone.condition_config or {}
    ctypes = cfg.get('types') or []
    ctype_cond = milestone.condition_type

    if ctype_cond == 'repo_created':
        return (
            contributions_qs.filter(contribution_type='repo_created', verification_status='verified')
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'commit':
        return (
            contributions_qs.filter(contribution_type='commit', verification_status='verified')
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'push':
        # Push evidence: commit registered from push webhook with a git ref, or any verified commit via push source
        candidates = contributions_qs.filter(contribution_type='commit', verification_status='verified').order_by('occurred_at')
        for c in candidates:
            meta = c.metadata or {}
            if meta.get('ref') or meta.get('pushed') or c.source == 'webhook':
                return c
        return None
    if ctype_cond == 'issue_opened':
        # Any non-rejected issue authored by the user proves issue creation on GitHub
        return (
            contributions_qs.filter(
                contribution_type='meaningful_bug_report',
                verification_status__in=('verified', 'pending', 'under_review'),
                suspicious_flag=False,
            )
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'pr_opened':
        return (
            contributions_qs.filter(
                contribution_type__in=ctypes or ['pr_opened', 'merged_pr', 'merged_docs_pr', 'significant_feature_pr'],
                verification_status__in=('verified', 'pending', 'under_review'),
                suspicious_flag=False,
            )
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'review_submitted':
        return (
            contributions_qs.filter(
                contribution_type__in=['approved_review', 'substantial_review_feedback'],
                verification_status='verified',
                suspicious_flag=False,
            )
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'merged_pr':
        return (
            contributions_qs.filter(
                contribution_type__in=['merged_pr', 'merged_docs_pr', 'significant_feature_pr'],
                is_merged=True,
                verification_status='verified',
            )
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'discussion_activity':
        return (
            contributions_qs.filter(
                contribution_type__in=['discussion', 'discussion_comment'],
                verification_status='verified',
                suspicious_flag=False,
            )
            .order_by('occurred_at')
            .first()
        )
    if ctype_cond == 'issue_resolved':
        return (
            contributions_qs.filter(
                contribution_type='accepted_issue_resolution',
                verification_status='verified',
            )
            .order_by('occurred_at')
            .first()
        )
    if ctypes:
        return (
            contributions_qs.filter(contribution_type__in=ctypes, verification_status='verified')
            .order_by('occurred_at')
            .first()
        )
    return None


def _compute_learning_streak_days(user, identity: GitHubIdentity | None) -> int:
    """Compute consecutive active learning/contribution days ending today or yesterday."""
    active_dates = set()
    for dt in UserLearningProgress.objects.filter(
        user=user, status='completed', completed_at__isnull=False
    ).values_list('completed_at', flat=True):
        active_dates.add(dt.date())

    if identity:
        for dt in Contribution.objects.filter(
            identity=identity, verification_status='verified'
        ).values_list('occurred_at', flat=True)[:180]:
            if dt:
                active_dates.add(dt.date())

    if not active_dates:
        return 0

    today = timezone.now().date()
    cursor = today if today in active_dates else (today - timedelta(days=1))
    if cursor not in active_dates:
        return 0

    streak = 0
    while cursor in active_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


@transaction.atomic
def evaluate_learning_progress(user, identity: GitHubIdentity | None = None, *, emit_notifications: bool = True) -> list[UserLearningProgress]:
    """Evaluate all learning milestones against the user's real GitHub contributions."""
    if not user:
        return []

    milestones = ensure_default_milestones()
    if identity is None:
        identity = GitHubIdentity.objects.filter(user=user).first()

    contributions_qs = (
        Contribution.objects.filter(identity=identity)
        if identity and not identity.is_bot
        else Contribution.objects.none()
    )

    existing_map = {
        p.milestone_id: p
        for p in UserLearningProgress.objects.filter(user=user).select_related('milestone', 'evidence_contribution')
    }
    newly_completed: list[UserLearningProgress] = []
    completed_ids: set[int] = set()
    now = timezone.now()

    # Pass 1: evaluate automatic milestones against verifiable GitHub evidence
    for milestone in milestones:
        prog = existing_map.get(milestone.id)
        if prog is None:
            prog = UserLearningProgress(user=user, milestone=milestone, status='locked')
            existing_map[milestone.id] = prog

        if prog.status == 'completed':
            # Double-check: never clear manual; if auto evidence was reversed, keep historical completed unless missing
            completed_ids.add(milestone.id)
            continue

        if milestone.verification_mode == 'automatic' and identity:
            evidence = _find_evidence_for_milestone(milestone, contributions_qs)
            if evidence:
                prog.status = 'completed'
                prog.completed_via = 'auto_github'
                prog.evidence_contribution = evidence
                prog.evidence_url = evidence.github_url or (
                    f"https://github.com/{evidence.repository_full_name}" if evidence.repository_full_name else ''
                )
                prog.evidence_title = evidence.title[:300]
                prog.evidence_repo = evidence.repository_full_name[:255]
                prog.evidence_metadata = {
                    'contribution_id': str(evidence.id),
                    'contribution_type': evidence.contribution_type,
                    'occurred_at': evidence.occurred_at.isoformat() if evidence.occurred_at else None,
                    'source': evidence.source,
                }
                prog.completed_at = evidence.occurred_at or now
                if not prog.unlocked_at:
                    prog.unlocked_at = now
                prog.save()
                completed_ids.add(milestone.id)
                newly_completed.append(prog)

                if emit_notifications:
                    notify_user_once(
                        identity=identity,
                        user=user,
                        kind='milestone_completed',
                        idempotency_key=f"milestone:{user.id}:{milestone.slug}",
                        title=f"Milestone completed: {milestone.title}",
                        message=f"Automatically verified via {evidence.repository_full_name or 'GitHub'}: {evidence.title}",
                        metadata={
                            'milestone_slug': milestone.slug,
                            'milestone_title': milestone.title,
                            'evidence_url': prog.evidence_url,
                            'evidence_contribution_id': str(evidence.id),
                            'repository': evidence.repository_full_name,
                        },
                    )

    # Pass 2: unlock eligible next milestones cleanly
    for milestone in milestones:
        prog = existing_map[milestone.id]
        if prog.status == 'completed':
            continue
        prereq_met = (milestone.prerequisite_id is None) or (milestone.prerequisite_id in completed_ids)
        target_status = 'pending' if prereq_met else 'locked'
        if prog.status != target_status or prog.pk is None:
            prog.status = target_status
            if target_status == 'pending' and not prog.unlocked_at:
                prog.unlocked_at = now
            prog.save()

    return newly_completed


@transaction.atomic
def complete_manual_milestone(user, slug: str) -> UserLearningProgress:
    """Allow manual completion ONLY for non-GitHub-verifiable educational milestones."""
    ensure_default_milestones()
    milestone = LearningMilestone.objects.filter(slug=slug, is_active=True).first()
    if not milestone:
        raise LookupError('Learning milestone not found.')
    if milestone.verification_mode != 'manual':
        raise PermissionError(
            'This milestone is automatically verified from your GitHub activity and cannot be marked manually.'
        )

    prog, _ = UserLearningProgress.objects.get_or_create(
        user=user,
        milestone=milestone,
        defaults={'status': 'pending', 'unlocked_at': timezone.now()},
    )
    if prog.status == 'locked' and milestone.prerequisite_id:
        prereq_done = UserLearningProgress.objects.filter(
            user=user, milestone_id=milestone.prerequisite_id, status='completed'
        ).exists()
        if not prereq_done:
            raise ValueError('Complete the prerequisite step first to unlock this milestone.')

    if prog.status != 'completed':
        prog.status = 'completed'
        prog.completed_via = 'manual'
        prog.completed_at = timezone.now()
        if not prog.unlocked_at:
            prog.unlocked_at = prog.completed_at
        prog.save()
        evaluate_learning_progress(user)
    return prog


def classify_guide_step(step: dict) -> tuple[str, str]:
    """Classify an issue-level LearnWithBugsGuide step into (verification_mode, condition_type)."""
    text = f"{step.get('title') or ''} {step.get('what_to_do') or step.get('do') or step.get('description') or ''}"
    if _MERGE_STEP_RE.search(text):
        return 'automatic', 'merged_pr'
    if _PR_STEP_RE.search(text):
        return 'automatic', 'pr_opened'
    if _PUSH_STEP_RE.search(text):
        return 'automatic', 'push'
    if _COMMIT_STEP_RE.search(text):
        return 'automatic', 'commit'
    if _REVIEW_STEP_RE.search(text):
        return 'automatic', 'review_submitted'
    return 'manual', 'manual_step'


def _match_issue_contribution(identity: GitHubIdentity, issue: RepoIssue, condition_type: str):
    """Find a real GitHub contribution on the issue's repository matching the step condition."""
    repo_full_name = issue.repository.full_name if issue.repository_id else ''
    if not repo_full_name:
        return None
    qs = Contribution.objects.filter(
        identity=identity,
        repository_full_name__iexact=repo_full_name,
        suspicious_flag=False,
    )
    issue_num = issue.github_issue_number

    if condition_type == 'commit':
        return qs.filter(contribution_type='commit', verification_status='verified').order_by('-occurred_at').first()
    if condition_type == 'push':
        for c in qs.filter(contribution_type='commit', verification_status='verified').order_by('-occurred_at'):
            meta = c.metadata or {}
            if meta.get('ref') or meta.get('pushed') or c.source == 'webhook':
                return c
        return None
    if condition_type == 'pr_opened':
        prs = qs.filter(
            contribution_type__in=['pr_opened', 'merged_pr', 'merged_docs_pr', 'significant_feature_pr'],
            verification_status__in=('verified', 'pending', 'under_review'),
        ).order_by('-occurred_at')
        for pr in prs:
            linked = (pr.metadata or {}).get('linked_issues') or []
            if str(issue_num) in [str(x) for x in linked] or f"#{issue_num}" in (pr.description or '') or f"#{issue_num}" in (pr.title or ''):
                return pr
        return prs.first()
    if condition_type == 'merged_pr':
        prs = qs.filter(
            contribution_type__in=['merged_pr', 'merged_docs_pr', 'significant_feature_pr'],
            is_merged=True,
            verification_status='verified',
        ).order_by('-occurred_at')
        for pr in prs:
            linked = (pr.metadata or {}).get('linked_issues') or []
            if str(issue_num) in [str(x) for x in linked] or f"#{issue_num}" in (pr.description or '') or f"#{issue_num}" in (pr.title or ''):
                return pr
        return None
    if condition_type == 'review_submitted':
        return qs.filter(
            contribution_type__in=['approved_review', 'substantial_review_feedback'],
            verification_status='verified',
        ).order_by('-occurred_at').first()
    return None


@transaction.atomic
def evaluate_issue_guide_steps(user, issue: RepoIssue, identity: GitHubIdentity | None = None) -> dict:
    """Evaluate and return hybrid progress for an issue's structured LearnWithBugsGuide."""
    guide = issue.guide_structured if isinstance(issue.guide_structured, dict) else {}
    raw_steps = guide.get('steps') or []
    if identity is None and user and user.is_authenticated:
        identity = GitHubIdentity.objects.filter(user=user).first()

    existing = {}
    if user and user.is_authenticated:
        existing = {
            p.step_index: p
            for p in GuideStepProgress.objects.filter(user=user, issue=issue).select_related('evidence_contribution')
        }

    steps_payload = []
    completed_count = 0
    auto_completed_count = 0
    now = timezone.now()

    for idx, step in enumerate(raw_steps):
        if not isinstance(step, dict):
            continue
        mode, cond = classify_guide_step(step)
        prog = existing.get(idx)
        title = str(step.get('title') or f"Step {idx + 1}")[:255]

        if user and user.is_authenticated and mode == 'automatic' and identity and not identity.is_bot:
            if not prog or not prog.is_completed:
                ev = _match_issue_contribution(identity, issue, cond)
                if ev:
                    prog, _ = GuideStepProgress.objects.update_or_create(
                        user=user,
                        issue=issue,
                        step_index=idx,
                        defaults={
                            'step_title': title,
                            'verification_mode': 'automatic',
                            'is_completed': True,
                            'completed_via': 'auto_github',
                            'evidence_contribution': ev,
                            'evidence_url': ev.github_url or f"https://github.com/{ev.repository_full_name}",
                            'evidence_summary': f"{ev.get_contribution_type_display()} · {ev.title}"[:300],
                            'completed_at': ev.occurred_at or now,
                        },
                    )
                    existing[idx] = prog

        is_done = bool(prog and prog.is_completed)
        if is_done:
            completed_count += 1
            if prog.completed_via == 'auto_github':
                auto_completed_count += 1

        steps_payload.append({
            'step_index': idx,
            'step_title': title,
            'verification_mode': mode,
            'condition_type': cond,
            'is_completed': is_done,
            'completed_via': prog.completed_via if prog else '',
            'evidence_url': prog.evidence_url if prog else '',
            'evidence_summary': prog.evidence_summary if prog else '',
            'completed_at': prog.completed_at.isoformat() if (prog and prog.completed_at) else None,
        })

    total = len(steps_payload)
    return {
        'issue_id': issue.id,
        'github_connected': bool(identity),
        'total_steps': total,
        'completed_count': completed_count,
        'auto_completed_count': auto_completed_count,
        'progress_pct': round((completed_count / total) * 100) if total else 0,
        'steps': steps_payload,
    }


def get_learning_journey_payload(user, *, evaluate: bool = True) -> dict:
    """Return the complete Learn with Guide journey state for an authenticated user."""
    identity = GitHubIdentity.objects.filter(user=user).first()
    if evaluate:
        evaluate_learning_progress(user, identity=identity, emit_notifications=True)

    milestones = ensure_default_milestones()
    progress_map = {
        p.milestone_id: p
        for p in UserLearningProgress.objects.filter(user=user).select_related('milestone', 'evidence_contribution')
    }

    items = []
    completed_count = 0
    auto_completed_count = 0
    next_milestone = None

    for m in milestones:
        prog = progress_map.get(m.id)
        status = prog.status if prog else ('pending' if m.prerequisite_id is None else 'locked')
        if status == 'completed':
            completed_count += 1
            if prog and prog.completed_via == 'auto_github':
                auto_completed_count += 1
        elif next_milestone is None and status == 'pending':
            next_milestone = {'slug': m.slug, 'title': m.title, 'verification_mode': m.verification_mode}

        items.append({
            'slug': m.slug,
            'title': m.title,
            'description': m.description,
            'guide_tip': m.guide_tip,
            'category': m.category,
            'verification_mode': m.verification_mode,
            'condition_type': m.condition_type,
            'order': m.order,
            'prerequisite_slug': m.prerequisite.slug if m.prerequisite_id and m.prerequisite else None,
            'xp_reward': m.xp_reward,
            'status': status,
            'completed_via': prog.completed_via if prog else '',
            'completed_at': prog.completed_at.isoformat() if (prog and prog.completed_at) else None,
            'unlocked_at': prog.unlocked_at.isoformat() if (prog and prog.unlocked_at) else None,
            'evidence': {
                'url': prog.evidence_url,
                'title': prog.evidence_title,
                'repository': prog.evidence_repo,
                'contribution_id': str(prog.evidence_contribution_id) if prog.evidence_contribution_id else None,
                'metadata': prog.evidence_metadata or {},
            } if (prog and prog.evidence_url) else None,
        })

    total = len(items)
    sync_state = GitHubSyncState.objects.filter(identity=identity).first() if identity else None
    streak_days = _compute_learning_streak_days(user, identity)

    return {
        'github_connected': bool(identity),
        'github_username': identity.username if identity else '',
        'sync_status': sync_state.status if sync_state else (identity.sync_status if identity else 'disconnected'),
        'last_synced_at': (
            sync_state.last_synced_at.isoformat()
            if (sync_state and sync_state.last_synced_at)
            else (identity.last_synced_at.isoformat() if (identity and identity.last_synced_at) else None)
        ),
        'summary': {
            'total_milestones': total,
            'completed_count': completed_count,
            'auto_completed_count': auto_completed_count,
            'pending_count': sum(1 for x in items if x['status'] == 'pending'),
            'locked_count': sum(1 for x in items if x['status'] == 'locked'),
            'progress_pct': round((completed_count / total) * 100) if total else 0,
            'streak_days': streak_days,
            'next_milestone': next_milestone,
        },
        'milestones': items,
    }
