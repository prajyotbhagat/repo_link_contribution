import math
from datetime import timedelta
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from apps.reputation.models import (
    AuditLog,
    Contribution,
    ContributionScore,
    DeveloperReputation,
    GitHubIdentity,
    ReputationNotification,
)
from apps.reputation.services.badges import evaluate_and_award_badges
from apps.reputation.services.cache import invalidate_leaderboard_cache
from apps.reputation.services.levels import compute_level
from apps.reputation.services.notifications import notify_user_once


def get_scoring_config() -> dict:
    return getattr(settings, 'REPUTATION_SCORING_CONFIG', {})


def get_scoring_rule_version() -> str:
    return getattr(settings, 'REPUTATION_SCORING_RULE_VERSION', 'v1.0')


def calculate_repository_significance(repository=None, repo_meta: dict | None = None) -> float:
    """Compute normalized repository significance S in [0.0, 2.0].

    Considers stars, forks, repository activity, maintenance credibility,
    and contributor breadth rather than stars alone.
    """
    meta = repo_meta or {}
    stars = int(getattr(repository, 'stars', meta.get('stargazers_count', 0)) or 0)
    forks = int(getattr(repository, 'forks', meta.get('forks_count', 0)) or 0)
    activity_score = float(getattr(repository, 'activity_score', meta.get('activity_score', 50.0)) or 0.0)
    maintenance_score = float(getattr(repository, 'maintenance_score', meta.get('maintenance_score', 50.0)) or 0.0)
    contributors = int(getattr(repository, 'contributors_count', meta.get('contributors_count', 1)) or 1)

    star_norm = min(1.0, math.log10(stars + 1) / 5.0)       # 100k stars -> 1.0
    fork_norm = min(1.0, math.log10(forks + 1) / 4.0)       # 10k forks -> 1.0
    contrib_norm = min(1.0, math.log10(contributors + 1) / 2.7)
    activity_norm = min(1.0, max(0.0, activity_score / 100.0))
    maint_norm = min(1.0, max(0.0, maintenance_score / 100.0))

    raw = (
        0.30 * star_norm
        + 0.15 * fork_norm
        + 0.25 * activity_norm
        + 0.15 * maint_norm
        + 0.15 * contrib_norm
    ) * 2.0
    return round(min(2.0, max(0.0, raw)), 3)


def calculate_contribution_complexity(
    *,
    contribution_type: str,
    changed_files: int = 0,
    review_comments: int = 0,
    commits_count: int = 0,
    linked_issues_count: int = 0,
    has_tests: bool = False,
    body_length: int = 0,
) -> float:
    """Compute contribution complexity C in [0.0, 2.0] without relying solely on LOC."""
    score = 0.25

    if changed_files >= 10:
        score += 0.65
    elif changed_files >= 4:
        score += 0.45
    elif changed_files >= 2:
        score += 0.25

    if review_comments >= 5:
        score += 0.30
    elif review_comments >= 2:
        score += 0.15

    if commits_count >= 4:
        score += 0.20
    elif commits_count >= 2:
        score += 0.10

    if linked_issues_count >= 1:
        score += 0.20

    if has_tests:
        score += 0.25

    if body_length >= 300:
        score += 0.15

    if contribution_type == 'significant_feature_pr':
        score = max(score, 1.3)
    elif contribution_type == 'verified_release_contribution':
        score = max(score, 1.0)

    return round(min(2.0, max(0.0, score)), 3)


def compute_multiplier(significance: float, complexity: float) -> float:
    cfg = get_scoring_config().get('multiplier', {})
    base = float(cfg.get('base', 0.8))
    s_w = float(cfg.get('significance_weight', 0.1))
    c_w = float(cfg.get('complexity_weight', 0.1))
    s_clamped = min(2.0, max(0.0, float(significance)))
    c_clamped = min(2.0, max(0.0, float(complexity)))
    return round(base + (s_w * s_clamped) + (c_w * c_clamped), 4)


def rebuild_developer_reputation(identity: GitHubIdentity) -> DeveloperReputation:
    """Authoritatively rebuild DeveloperReputation from ContributionScore ledger + verified contributions."""
    now = timezone.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    cutoff_90d = now - timedelta(days=90)

    txs = ContributionScore.objects.filter(identity=identity).select_related('contribution')
    total_xp = 0
    monthly_xp = 0
    rolling_90d_xp = 0
    language_xp: dict[str, int] = {}
    topic_xp: dict[str, int] = {}

    for tx in txs:
        pts = int(tx.final_points or 0)
        total_xp += pts
        eff_dt = tx.contribution.occurred_at if tx.contribution_id else tx.created_at
        if eff_dt and eff_dt >= month_start:
            monthly_xp += pts
        if eff_dt and eff_dt >= cutoff_90d:
            rolling_90d_xp += pts

        if tx.contribution_id:
            lang = (tx.contribution.repository_language or '').strip()
            if lang:
                language_xp[lang] = language_xp.get(lang, 0) + pts
            for topic in tx.contribution.repository_topics or []:
                t = str(topic).strip()
                if t:
                    topic_xp[t] = topic_xp.get(t, 0) + pts

    total_xp = max(0, total_xp)
    monthly_xp = max(0, monthly_xp)
    rolling_90d_xp = max(0, rolling_90d_xp)
    language_xp = {k: max(0, v) for k, v in language_xp.items() if v > 0}
    topic_xp = {k: max(0, v) for k, v in topic_xp.items() if v > 0}

    verified = Contribution.objects.filter(identity=identity, verification_status='verified')
    verified_count = verified.count()
    merged_prs_count = verified.filter(
        contribution_type__in=['merged_pr', 'merged_docs_pr', 'significant_feature_pr']
    ).count()
    reviews_count = verified.filter(
        contribution_type__in=['approved_review', 'substantial_review_feedback']
    ).count()
    issues_count = verified.filter(
        contribution_type__in=['meaningful_bug_report', 'accepted_issue_resolution']
    ).count()
    docs_prs_count = verified.filter(contribution_type='merged_docs_pr').count()
    distinct_repos = verified.values('repository_full_name').distinct().count()
    last_verified = verified.order_by('-occurred_at').values_list('occurred_at', flat=True).first()

    level_info = compute_level(total_xp)
    rep, _ = DeveloperReputation.objects.get_or_create(identity=identity)
    prev_level = rep.level

    rep.total_xp = total_xp
    rep.monthly_xp = monthly_xp
    rep.rolling_90d_xp = rolling_90d_xp
    rep.level = level_info['level']
    rep.level_title = level_info['title']
    rep.verified_contributions_count = verified_count
    rep.merged_prs_count = merged_prs_count
    rep.reviews_count = reviews_count
    rep.issues_count = issues_count
    rep.docs_prs_count = docs_prs_count
    rep.distinct_repositories_count = distinct_repos
    rep.language_xp = language_xp
    rep.topic_xp = topic_xp
    rep.last_verified_contribution_at = last_verified
    rep.save()
    # Keep reverse OneToOne cache on the passed identity instance fresh
    identity.reputation = rep

    if rep.level > prev_level:
        notify_user_once(
            identity=identity,
            user=identity.user,
            kind='level_up',
            idempotency_key=f"level_up:{identity.id}:{rep.level}",
            title=f"Level up: Level {rep.level} {rep.level_title}",
            message=f"You reached {rep.total_xp} XP and unlocked {rep.level_title}.",
            metadata={'level': rep.level, 'title': rep.level_title, 'total_xp': rep.total_xp},
        )

    evaluate_and_award_badges(identity, rep)
    invalidate_leaderboard_cache()
    return rep


@transaction.atomic
def award_contribution_score(contribution: Contribution) -> ContributionScore | None:
    """Atomically score a verified contribution once per rule using ledger idempotency."""
    if contribution.verification_status != 'verified':
        return None
    if contribution.identity.is_bot or contribution.suspicious_flag:
        return None

    base_map = get_scoring_config().get('base_points', {})
    base_points = int(base_map.get(contribution.contribution_type, 0))
    if base_points <= 0:
        return None

    # Anti-abuse caps for high-frequency activity types (commits, repo creation, discussions)
    anti_abuse = get_scoring_config().get('anti_abuse', {})
    if contribution.contribution_type == 'commit':
        min_msg = int(anti_abuse.get('min_meaningful_commit_msg_chars', 8))
        msg_clean = (contribution.title or '').strip()
        if len(msg_clean) < min_msg or msg_clean.lower() in ('update', 'fix', 'wip', 'test', 'initial commit', 'commit', 'changes'):
            return None
        max_commits_per_day = int(anti_abuse.get('max_commits_scored_per_day', 5))
        day_start = (contribution.occurred_at or timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        scored_today = ContributionScore.objects.filter(
            identity=contribution.identity,
            contribution_type='commit',
            transaction_type='award',
            created_at__gte=day_start,
            created_at__lt=day_end,
        ).count()
        if scored_today >= max_commits_per_day:
            return None
        # Also respect max_commit_points_per_day ceiling
        max_pts = int(anti_abuse.get('max_commit_points_per_day', 10))
        pts_today = sum(
            ContributionScore.objects.filter(
                identity=contribution.identity,
                contribution_type='commit',
                transaction_type='award',
                created_at__gte=day_start,
                created_at__lt=day_end,
            ).values_list('final_points', flat=True)
        )
        if pts_today >= max_pts:
            return None

    idempotency_key = f"award:{contribution.id}:{contribution.contribution_type}"
    existing = ContributionScore.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing

    s_val = float(contribution.repository_significance)
    c_val = float(contribution.complexity_score)
    multiplier = compute_multiplier(s_val, c_val)
    final_points = max(1, round(base_points * multiplier))
    rule_version = get_scoring_rule_version()

    try:
        tx = ContributionScore.objects.create(
            identity=contribution.identity,
            contribution=contribution,
            repository=contribution.repository,
            contribution_type=contribution.contribution_type,
            transaction_type='award',
            idempotency_key=idempotency_key,
            base_points=base_points,
            impact_multiplier=multiplier,
            final_points=final_points,
            scoring_rule_version=rule_version,
            verification_status='verified',
            calculation_details={
                'significance_S': s_val,
                'complexity_C': c_val,
                'multiplier_M': multiplier,
                'base_points': base_points,
                'final_points': final_points,
                'rule_version': rule_version,
            },
            reason=f"Verified {contribution.contribution_type} on {contribution.repository_full_name}",
        )
    except IntegrityError:
        return ContributionScore.objects.filter(idempotency_key=idempotency_key).first()

    notify_user_once(
        identity=contribution.identity,
        user=contribution.identity.user,
        kind='points_awarded',
        idempotency_key=f"points_awarded:{tx.id}",
        title=f"+{final_points} XP earned",
        message=f"Verified {contribution.get_contribution_type_display()} on {contribution.repository_full_name}.",
        metadata={
            'contribution_id': str(contribution.id),
            'points': final_points,
            'repository': contribution.repository_full_name,
        },
    )

    rebuild_developer_reputation(contribution.identity)
    return tx


@transaction.atomic
def reverse_contribution_score(
    contribution: Contribution,
    *,
    reason: str,
    actor=None,
) -> list[ContributionScore]:
    """Reverse all unreversed award transactions for a contribution."""
    contribution.verification_status = 'reversed'
    contribution.is_reverted = True
    contribution.save(update_fields=['verification_status', 'is_reverted', 'updated_at'])

    awards = ContributionScore.objects.filter(
        contribution=contribution,
        transaction_type='award',
    )
    reversals = []
    for award in awards:
        rev_key = f"reversal:{award.id}"
        if ContributionScore.objects.filter(idempotency_key=rev_key).exists():
            continue
        rev = ContributionScore.objects.create(
            identity=contribution.identity,
            contribution=contribution,
            repository=contribution.repository,
            contribution_type=award.contribution_type,
            transaction_type='reversal',
            idempotency_key=rev_key,
            base_points=-award.base_points,
            impact_multiplier=award.impact_multiplier,
            final_points=-award.final_points,
            scoring_rule_version=get_scoring_rule_version(),
            verification_status='reversed',
            calculation_details={
                'reversed_transaction_id': str(award.id),
                'reason': reason,
            },
            reason=reason,
            performed_by=actor,
        )
        reversals.append(rev)

    if reversals:
        total_rev = sum(r.final_points for r in reversals)
        notify_user_once(
            identity=contribution.identity,
            user=contribution.identity.user,
            kind='score_reversed',
            idempotency_key=f"score_reversed:{contribution.id}:{total_rev}",
            title=f"{total_rev} XP reversed",
            message=f"Contribution on {contribution.repository_full_name} was reversed: {reason}",
            metadata={'contribution_id': str(contribution.id), 'delta': total_rev},
        )
        AuditLog.objects.create(
            actor=actor,
            action='reverse_contribution_score',
            target_type='Contribution',
            target_id=str(contribution.id),
            details={'reason': reason, 'reversed_points': total_rev},
        )
        rebuild_developer_reputation(contribution.identity)

    return reversals


@transaction.atomic
def admin_adjust_score(
    *,
    identity: GitHubIdentity,
    delta_points: int,
    reason: str,
    actor,
    contribution: Contribution | None = None,
) -> ContributionScore:
    """Record an auditable administrative XP adjustment in the ledger."""
    import uuid
    tx = ContributionScore.objects.create(
        identity=identity,
        contribution=contribution,
        repository=contribution.repository if contribution else None,
        contribution_type=contribution.contribution_type if contribution else 'admin_adjustment',
        transaction_type='adjustment',
        idempotency_key=f"admin:{uuid.uuid4()}",
        base_points=delta_points,
        impact_multiplier=1.0,
        final_points=delta_points,
        scoring_rule_version=get_scoring_rule_version(),
        verification_status='verified',
        calculation_details={'admin_adjustment': delta_points, 'reason': reason},
        reason=reason,
        performed_by=actor,
    )
    AuditLog.objects.create(
        actor=actor,
        action='admin_adjust_score',
        target_type='GitHubIdentity',
        target_id=str(identity.id),
        details={'delta_points': delta_points, 'reason': reason, 'tx_id': str(tx.id)},
    )
    rebuild_developer_reputation(identity)
    return tx
