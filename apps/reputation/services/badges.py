from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from apps.repositories.models import RepositoryClaim
from apps.reputation.models import Contribution, DeveloperBadge, UserLearningProgress
from apps.reputation.services.notifications import notify_user_once

DEFAULT_BADGE_THRESHOLDS = {
    'first_merged_pr': {'merged_prs': 1},
    'ten_merged_prs': {'merged_prs': 10},
    'fifty_verified_contributions': {'verified_contributions': 50},
    'documentation_champion': {'docs_prs': 3},
    'bug_hunter': {'bug_reports': 3},
    'open_source_maintainer': {'reviews': 10},
    'consistent_contributor': {'distinct_weeks_90d': 4},
    'multi_language_developer': {'distinct_languages': 3},
    'first_repository_creator': {'repos_created': 1},
    'first_commit_author': {'commits': 1},
    'first_code_reviewer': {'reviews': 1},
    'discussion_participant': {'discussions': 1},
    'learning_guide_achiever': {'milestones_completed': 5},
}


def get_badge_thresholds() -> dict:
    configured = getattr(settings, 'REPUTATION_BADGE_CONFIG', {}) or {}
    merged = {k: dict(v) for k, v in DEFAULT_BADGE_THRESHOLDS.items()}
    for slug, overrides in configured.items():
        if slug in merged and isinstance(overrides, dict):
            merged[slug].update(overrides)
    return merged


BADGE_CATALOG = [
    {
        'slug': 'first_merged_pr',
        'name': 'First Merged PR',
        'description': 'Had your first open-source pull request verified and merged.',
        'tier': 'bronze',
    },
    {
        'slug': 'ten_merged_prs',
        'name': '10 Merged PRs',
        'description': 'Merged 10 verified pull requests across open-source repositories.',
        'tier': 'silver',
    },
    {
        'slug': 'fifty_verified_contributions',
        'name': '50 Verified Contributions',
        'description': 'Reached 50 verified open-source contributions.',
        'tier': 'gold',
    },
    {
        'slug': 'documentation_champion',
        'name': 'Documentation Champion',
        'description': 'Merged 3 or more verified documentation pull requests.',
        'tier': 'silver',
    },
    {
        'slug': 'bug_hunter',
        'name': 'Bug Hunter',
        'description': 'Submitted 3 or more verified meaningful bug reports or issue resolutions.',
        'tier': 'silver',
    },
    {
        'slug': 'open_source_maintainer',
        'name': 'Open Source Maintainer',
        'description': 'Approved repository maintainer or completed 10+ verified code reviews.',
        'tier': 'gold',
    },
    {
        'slug': 'consistent_contributor',
        'name': 'Consistent Contributor',
        'description': 'Contributed verified work across 4 distinct weeks in the last 90 days.',
        'tier': 'silver',
    },
    {
        'slug': 'multi_language_developer',
        'name': 'Multi-Language Developer',
        'description': 'Earned verified reputation across 3 or more programming languages.',
        'tier': 'gold',
    },
    {
        'slug': 'first_repository_creator',
        'name': 'Repository Creator',
        'description': 'Created your first public GitHub repository.',
        'tier': 'bronze',
    },
    {
        'slug': 'first_commit_author',
        'name': 'First Commit',
        'description': 'Authored and pushed your first verified commit on GitHub.',
        'tier': 'bronze',
    },
    {
        'slug': 'first_code_reviewer',
        'name': 'Code Reviewer',
        'description': 'Submitted your first verified review on another developer’s PR.',
        'tier': 'bronze',
    },
    {
        'slug': 'discussion_participant',
        'name': 'Community Voice',
        'description': 'Participated in a verified GitHub Discussion.',
        'tier': 'bronze',
    },
    {
        'slug': 'learning_guide_achiever',
        'name': 'Guide Graduate',
        'description': 'Completed 5 or more milestones in Learn with Guide.',
        'tier': 'silver',
    },
]


def _compute_badge_checks(identity, reputation) -> dict:
    thresholds = get_badge_thresholds()
    verified_qs = Contribution.objects.filter(identity=identity, verification_status='verified')
    bug_reports = verified_qs.filter(
        contribution_type__in=['meaningful_bug_report', 'accepted_issue_resolution']
    ).count()

    cutoff_90d = timezone.now() - timedelta(days=90)
    recent_dates = verified_qs.filter(occurred_at__gte=cutoff_90d).values_list('occurred_at', flat=True)
    distinct_weeks = {(dt.isocalendar().year, dt.isocalendar().week) for dt in recent_dates if dt}

    is_approved_maintainer = False
    if identity.user_id:
        is_approved_maintainer = RepositoryClaim.objects.filter(
            user_id=identity.user_id, status='approved'
        ).exists()

    distinct_languages = len([k for k, v in (reputation.language_xp or {}).items() if k and v > 0])

    repos_created = verified_qs.filter(contribution_type='repo_created').count()
    commits_count = verified_qs.filter(contribution_type='commit').count()
    discussions_count = verified_qs.filter(contribution_type__in=['discussion', 'discussion_comment']).count()
    milestones_completed = (
        UserLearningProgress.objects.filter(user_id=identity.user_id, status='completed').count()
        if identity.user_id
        else 0
    )

    t_first = int(thresholds['first_merged_pr']['merged_prs'])
    t_ten = int(thresholds['ten_merged_prs']['merged_prs'])
    t_fifty = int(thresholds['fifty_verified_contributions']['verified_contributions'])
    t_docs = int(thresholds['documentation_champion']['docs_prs'])
    t_bugs = int(thresholds['bug_hunter']['bug_reports'])
    t_revs = int(thresholds['open_source_maintainer']['reviews'])
    t_weeks = int(thresholds['consistent_contributor']['distinct_weeks_90d'])
    t_langs = int(thresholds['multi_language_developer']['distinct_languages'])
    t_repo_c = int(thresholds['first_repository_creator']['repos_created'])
    t_commit = int(thresholds['first_commit_author']['commits'])
    t_rev1 = int(thresholds['first_code_reviewer']['reviews'])
    t_disc = int(thresholds['discussion_participant']['discussions'])
    t_mile = int(thresholds['learning_guide_achiever']['milestones_completed'])

    return {
        'first_merged_pr': (
            reputation.merged_prs_count >= t_first,
            {'merged_prs_count': reputation.merged_prs_count, 'target': t_first},
        ),
        'ten_merged_prs': (
            reputation.merged_prs_count >= t_ten,
            {'merged_prs_count': reputation.merged_prs_count, 'target': t_ten},
        ),
        'fifty_verified_contributions': (
            reputation.verified_contributions_count >= t_fifty,
            {'verified_contributions_count': reputation.verified_contributions_count, 'target': t_fifty},
        ),
        'documentation_champion': (
            reputation.docs_prs_count >= t_docs,
            {'docs_prs_count': reputation.docs_prs_count, 'target': t_docs},
        ),
        'bug_hunter': (
            bug_reports >= t_bugs,
            {'bug_contributions_count': bug_reports, 'target': t_bugs},
        ),
        'open_source_maintainer': (
            is_approved_maintainer or reputation.reviews_count >= t_revs,
            {'approved_claim': is_approved_maintainer, 'reviews_count': reputation.reviews_count, 'target': t_revs},
        ),
        'consistent_contributor': (
            len(distinct_weeks) >= t_weeks,
            {'distinct_weeks_90d': len(distinct_weeks), 'target': t_weeks},
        ),
        'multi_language_developer': (
            distinct_languages >= t_langs,
            {'distinct_languages': distinct_languages, 'target': t_langs},
        ),
        'first_repository_creator': (
            repos_created >= t_repo_c,
            {'repos_created': repos_created, 'target': t_repo_c},
        ),
        'first_commit_author': (
            commits_count >= t_commit,
            {'commits_count': commits_count, 'target': t_commit},
        ),
        'first_code_reviewer': (
            reputation.reviews_count >= t_rev1,
            {'reviews_count': reputation.reviews_count, 'target': t_rev1},
        ),
        'discussion_participant': (
            discussions_count >= t_disc,
            {'discussions_count': discussions_count, 'target': t_disc},
        ),
        'learning_guide_achiever': (
            milestones_completed >= t_mile,
            {'milestones_completed': milestones_completed, 'target': t_mile},
        ),
    }


def get_badge_catalog(identity, reputation) -> list[dict]:
    """Return full badge catalog with earned state and progress snapshot."""
    earned = {b.slug: b for b in DeveloperBadge.objects.filter(identity=identity)}
    checks = _compute_badge_checks(identity, reputation)
    catalog = []
    for meta in BADGE_CATALOG:
        slug = meta['slug']
        badge_obj = earned.get(slug)
        _, snapshot = checks[slug]
        catalog.append({
            'slug': slug,
            'name': meta['name'],
            'description': meta['description'],
            'tier': meta['tier'],
            'earned': badge_obj is not None,
            'awarded_at': badge_obj.awarded_at if badge_obj else None,
            'progress': snapshot,
        })
    return catalog


def evaluate_and_award_badges(identity, reputation) -> list[DeveloperBadge]:
    """Evaluate all configurable badge criteria and award any newly earned badges."""
    if identity.is_bot:
        return []

    checks = _compute_badge_checks(identity, reputation)
    existing_slugs = set(
        DeveloperBadge.objects.filter(identity=identity).values_list('slug', flat=True)
    )
    newly_awarded = []

    for meta in BADGE_CATALOG:
        slug = meta['slug']
        if slug in existing_slugs:
            continue
        passed, snapshot = checks[slug]
        if passed:
            badge, created = DeveloperBadge.objects.get_or_create(
                identity=identity,
                slug=slug,
                defaults={
                    'name': meta['name'],
                    'description': meta['description'],
                    'tier': meta['tier'],
                    'criteria_snapshot': snapshot,
                },
            )
            if created:
                newly_awarded.append(badge)
                notify_user_once(
                    identity=identity,
                    user=identity.user,
                    kind='badge_earned',
                    idempotency_key=f"badge:{identity.id}:{badge.slug}",
                    title=f"Badge earned: {badge.name}",
                    message=badge.description,
                    metadata={'slug': badge.slug, 'tier': badge.tier},
                )

    return newly_awarded
