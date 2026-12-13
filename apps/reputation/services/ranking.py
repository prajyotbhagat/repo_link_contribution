from datetime import timedelta
from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone
from apps.reputation.models import (
    Contribution,
    DeveloperReputation,
    GitHubIdentity,
    LeaderboardSnapshot,
)
from apps.reputation.services.cache import (
    get_leaderboard_cache_version,
    safe_cache_get,
    safe_cache_set,
)


def _rank_tie_break_key(row: dict):
    return (
        -int(row['score']),
        -int(row['verified_contributions_count']),
        -int(row['distinct_repositories_count']),
        -(row['last_verified_ts'] or 0),
    )


def _snapshot_period_key(scope: str) -> str:
    now = timezone.now()
    if scope == 'monthly':
        return now.strftime('%Y-%m')
    return now.strftime('%Y-%m-%d')


def _previous_ranks_map(scope: str, period_key: str) -> dict[int, int]:
    latest = (
        LeaderboardSnapshot.objects.filter(scope=scope)
        .exclude(period_key=period_key)
        .order_by('-captured_at')
        .values_list('period_key', flat=True)
        .first()
    )
    if not latest:
        return {}
    return dict(
        LeaderboardSnapshot.objects.filter(scope=scope, period_key=latest).values_list('identity_id', 'rank')
    )


def _primary_technologies(language_xp: dict) -> list[str]:
    return [
        lang
        for lang, _xp in sorted((language_xp or {}).items(), key=lambda x: x[1], reverse=True)[:3]
    ]


def get_leaderboard(
    *,
    scope: str = 'global',
    language: str = '',
    topic: str = '',
    search: str = '',
    sort_by: str = 'score',
    page: int = 1,
    page_size: int = 25,
) -> dict:
    """Return cached, paginated, tie-broken leaderboard rankings from authoritative DB state."""
    page = max(1, int(page))
    page_size = min(100, max(1, int(page_size)))
    norm_scope = scope
    if language:
        norm_scope = f"language:{language}"
    elif topic:
        norm_scope = f"topic:{topic}"

    version = get_leaderboard_cache_version()
    cache_key = f"reputation:lb:v{version}:{norm_scope}:{search.lower()}:{sort_by}:{page}:{page_size}"
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached

    qs = DeveloperReputation.objects.select_related('identity').filter(identity__is_bot=False)
    if search:
        qs = qs.filter(
            Q(identity__username__icontains=search) | Q(identity__display_name__icontains=search)
        )

    period_key = _snapshot_period_key(norm_scope)
    prev_ranks = _previous_ranks_map(norm_scope, period_key)

    rows = []
    if language:
        # Authoritative language breakdown + contribution counts
        lang_lower = language.lower()
        for rep in qs:
            lang_map = {k.lower(): (k, v) for k, v in (rep.language_xp or {}).items()}
            if lang_lower not in lang_map:
                continue
            _, lang_score = lang_map[lang_lower]
            if lang_score <= 0:
                continue
            lang_contribs = Contribution.objects.filter(
                identity=rep.identity,
                verification_status='verified',
                repository_language__iexact=language,
            )
            verified_count = lang_contribs.count()
            distinct_repos = lang_contribs.values('repository_full_name').distinct().count()
            last_dt = lang_contribs.order_by('-occurred_at').values_list('occurred_at', flat=True).first()
            rows.append({
                'identity': rep.identity,
                'rep': rep,
                'score': int(lang_score),
                'verified_contributions_count': verified_count,
                'distinct_repositories_count': distinct_repos,
                'last_verified_ts': last_dt.timestamp() if last_dt else 0,
            })
    elif topic:
        topic_lower = topic.lower()
        for rep in qs:
            topic_map = {k.lower(): (k, v) for k, v in (rep.topic_xp or {}).items()}
            if topic_lower not in topic_map:
                continue
            _, topic_score = topic_map[topic_lower]
            if topic_score <= 0:
                continue
            rows.append({
                'identity': rep.identity,
                'rep': rep,
                'score': int(topic_score),
                'verified_contributions_count': rep.verified_contributions_count,
                'distinct_repositories_count': rep.distinct_repositories_count,
                'last_verified_ts': rep.last_verified_contribution_at.timestamp() if rep.last_verified_contribution_at else 0,
            })
    else:
        score_field = (
            'monthly_xp' if scope == 'monthly'
            else 'rolling_90d_xp' if scope in ('90d', '90-days')
            else 'total_xp'
        )
        ordered = qs.order_by(
            F(score_field).desc(),
            F('verified_contributions_count').desc(),
            F('distinct_repositories_count').desc(),
            F('last_verified_contribution_at').desc(nulls_last=True),
        )
        for rep in ordered:
            score_val = int(getattr(rep, score_field) or 0)
            if scope in ('monthly', '90d', '90-days') and score_val <= 0:
                continue
            rows.append({
                'identity': rep.identity,
                'rep': rep,
                'score': score_val,
                'verified_contributions_count': rep.verified_contributions_count,
                'distinct_repositories_count': rep.distinct_repositories_count,
                'last_verified_ts': rep.last_verified_contribution_at.timestamp() if rep.last_verified_contribution_at else 0,
            })

    if sort_by == 'contributions':
        rows.sort(key=lambda r: (-r['verified_contributions_count'], -r['score']))
    elif sort_by == 'level':
        rows.sort(key=lambda r: (-r['rep'].level, -r['score']))
    else:
        rows.sort(key=_rank_tie_break_key)

    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]

    results = []
    for idx, row in enumerate(page_rows, start=start + 1):
        ident = row['identity']
        rep = row['rep']
        prev = prev_ranks.get(ident.id)
        results.append({
            'rank': idx,
            'rank_delta': (prev - idx) if prev else None,
            'github_user_id': ident.github_user_id,
            'username': ident.username,
            'display_name': ident.display_name,
            'avatar_url': ident.avatar_url,
            'profile_url': ident.profile_url,
            'level': rep.level,
            'level_title': rep.level_title,
            'reputation_xp': row['score'],
            'total_xp': rep.total_xp,
            'verified_contributions_count': row['verified_contributions_count'],
            'distinct_repositories_count': row['distinct_repositories_count'],
            'primary_technologies': _primary_technologies(rep.language_xp),
            'is_registered': bool(ident.user_id),
        })

    payload = {
        'scope': norm_scope,
        'count': total,
        'page': page,
        'page_size': page_size,
        'total_pages': max(1, (total + page_size - 1) // page_size),
        'results': results,
    }
    ttl = getattr(settings, 'REPUTATION_LEADERBOARD_CACHE_TTL', 300)
    safe_cache_set(cache_key, payload, timeout=ttl)
    return payload


def get_developer_ranks(identity: GitHubIdentity) -> dict:
    """Compute global, monthly, and 90-day ranks for a single developer."""
    rep = getattr(identity, 'reputation', None)
    if not rep:
        return {'global_rank': None, 'monthly_rank': None, 'rolling_90d_rank': None}

    def _rank_for(scope_name: str, score_field: str) -> int | None:
        my_score = int(getattr(rep, score_field) or 0)
        if scope_name != 'global' and my_score <= 0:
            return None
        lb = get_leaderboard(scope=scope_name, page=1, page_size=100)
        for entry in lb['results']:
            if entry['github_user_id'] == identity.github_user_id:
                return entry['rank']
        return None

    return {
        'global_rank': _rank_for('global', 'total_xp'),
        'monthly_rank': _rank_for('monthly', 'monthly_xp'),
        'rolling_90d_rank': _rank_for('90d', 'rolling_90d_xp'),
    }


def capture_leaderboard_snapshots() -> int:
    """Persist daily snapshots for global, monthly, and 90-day leaderboards."""
    saved = 0
    for scope in ('global', 'monthly', '90d'):
        period_key = _snapshot_period_key(scope)
        lb = get_leaderboard(scope=scope, page=1, page_size=100)
        for entry in lb['results']:
            ident = GitHubIdentity.objects.filter(github_user_id=entry['github_user_id']).first()
            if not ident:
                continue
            LeaderboardSnapshot.objects.update_or_create(
                scope=lb['scope'],
                period_key=period_key,
                identity=ident,
                defaults={
                    'rank': entry['rank'],
                    'score': entry['reputation_xp'],
                    'verified_contributions_count': entry['verified_contributions_count'],
                },
            )
            saved += 1
    return saved
