from datetime import timedelta
from django.utils import timezone
from apps.repositories.models import RepositoryClaim
from apps.reputation.models import Contribution, DeveloperBadge, ReputationNotification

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
]


def evaluate_and_award_badges(identity, reputation) -> list[DeveloperBadge]:
    """Evaluate all configurable badge criteria and award any newly earned badges."""
    if identity.is_bot:
        return []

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

    checks = {
        'first_merged_pr': (
            reputation.merged_prs_count >= 1,
            {'merged_prs_count': reputation.merged_prs_count},
        ),
        'ten_merged_prs': (
            reputation.merged_prs_count >= 10,
            {'merged_prs_count': reputation.merged_prs_count},
        ),
        'fifty_verified_contributions': (
            reputation.verified_contributions_count >= 50,
            {'verified_contributions_count': reputation.verified_contributions_count},
        ),
        'documentation_champion': (
            reputation.docs_prs_count >= 3,
            {'docs_prs_count': reputation.docs_prs_count},
        ),
        'bug_hunter': (
            bug_reports >= 3,
            {'bug_contributions_count': bug_reports},
        ),
        'open_source_maintainer': (
            is_approved_maintainer or reputation.reviews_count >= 10,
            {'approved_claim': is_approved_maintainer, 'reviews_count': reputation.reviews_count},
        ),
        'consistent_contributor': (
            len(distinct_weeks) >= 4,
            {'distinct_weeks_90d': len(distinct_weeks)},
        ),
        'multi_language_developer': (
            distinct_languages >= 3,
            {'distinct_languages': distinct_languages},
        ),
    }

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
                ReputationNotification.objects.create(
                    user=identity.user,
                    identity=identity,
                    kind='badge_earned',
                    title=f"Badge earned: {badge.name}",
                    message=badge.description,
                    metadata={'slug': badge.slug, 'tier': badge.tier},
                )

    return newly_awarded
