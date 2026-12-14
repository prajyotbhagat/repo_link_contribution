from datetime import timedelta
from django.conf import settings
from django.db.models import Count, F, Max, Q
from django.utils import timezone
from apps.repositories.models import Repository
from apps.reputation.models import (
    Contribution,
    DeveloperReputation,
    GitHubIdentity,
    LeaderboardSnapshot,
    ReputationNotification,
)
from apps.reputation.services.cache import (
    get_leaderboard_cache_version,
    safe_cache_get,
    safe_cache_set,
)

CORE_LANGUAGES = [
    'Python',
    'JavaScript',
    'TypeScript',
    'Java',
    'C++',
    'Go',
    'Rust',
]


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
        # Authoritative language breakdown + single-query contribution aggregation
        lang_lower = language.lower()
        rep_list = list(qs)
        identity_ids = [r.identity_id for r in rep_list]
        agg_rows = (
            Contribution.objects.filter(
                identity_id__in=identity_ids,
                verification_status='verified',
                repository_language__iexact=language,
            )
            .values('identity_id')
            .annotate(
                vc=Count('id'),
                dr=Count('repository_full_name', distinct=True),
                last_dt=Max('occurred_at'),
            )
        )
        agg_map = {r['identity_id']: r for r in agg_rows}

        for rep in rep_list:
            lang_map = {k.lower(): (k, v) for k, v in (rep.language_xp or {}).items()}
            if lang_lower not in lang_map:
                continue
            _, lang_score = lang_map[lang_lower]
            if lang_score <= 0:
                continue
            stats = agg_map.get(rep.identity_id) or {}
            last_dt = stats.get('last_dt')
            rows.append({
                'identity': rep.identity,
                'rep': rep,
                'score': int(lang_score),
                'verified_contributions_count': int(stats.get('vc') or 0),
                'distinct_repositories_count': int(stats.get('dr') or 0),
                'last_verified_ts': last_dt.timestamp() if last_dt else 0,
            })
    elif topic:
        topic_lower = topic.lower()
        rep_list = list(qs)
        matching_reps = []
        for rep in rep_list:
            topic_map = {k.lower(): (k, v) for k, v in (rep.topic_xp or {}).items()}
            if topic_lower in topic_map and topic_map[topic_lower][1] > 0:
                matching_reps.append((rep, int(topic_map[topic_lower][1])))

        # Compute topic-specific contribution stats in a single pass for matched identities
        matched_ids = [r.identity_id for r, _ in matching_reps]
        topic_stats = {}
        if matched_ids:
            for c in Contribution.objects.filter(
                identity_id__in=matched_ids,
                verification_status='verified',
            ).only('identity_id', 'repository_topics', 'repository_full_name', 'occurred_at'):
                topics_lower = {str(t).strip().lower() for t in (c.repository_topics or [])}
                if topic_lower not in topics_lower:
                    continue
                entry = topic_stats.setdefault(c.identity_id, {'vc': 0, 'repos': set(), 'last_dt': None})
                entry['vc'] += 1
                entry['repos'].add(c.repository_full_name)
                if entry['last_dt'] is None or (c.occurred_at and c.occurred_at > entry['last_dt']):
                    entry['last_dt'] = c.occurred_at

        for rep, topic_score in matching_reps:
            stats = topic_stats.get(rep.identity_id)
            last_dt = stats['last_dt'] if stats else rep.last_verified_contribution_at
            rows.append({
                'identity': rep.identity,
                'rep': rep,
                'score': topic_score,
                'verified_contributions_count': stats['vc'] if stats else rep.verified_contributions_count,
                'distinct_repositories_count': len(stats['repos']) if stats else rep.distinct_repositories_count,
                'last_verified_ts': last_dt.timestamp() if last_dt else 0,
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


def _exact_rank_for(rep: DeveloperReputation, score_field: str, *, exclude_zero: bool = False) -> int | None:
    if rep.identity.is_bot:
        return None
    my_score = int(getattr(rep, score_field) or 0)
    if exclude_zero and my_score <= 0:
        return None

    base_qs = DeveloperReputation.objects.filter(identity__is_bot=False)
    if exclude_zero:
        base_qs = base_qs.filter(**{f'{score_field}__gt': 0})

    my_vc = int(rep.verified_contributions_count or 0)
    my_dr = int(rep.distinct_repositories_count or 0)
    my_last = rep.last_verified_contribution_at

    tie_last_q = (
        Q(last_verified_contribution_at__gt=my_last)
        if my_last is not None
        else Q(last_verified_contribution_at__isnull=False)
    )

    ahead = base_qs.filter(
        Q(**{f'{score_field}__gt': my_score})
        | Q(**{score_field: my_score, 'verified_contributions_count__gt': my_vc})
        | Q(**{
            score_field: my_score,
            'verified_contributions_count': my_vc,
            'distinct_repositories_count__gt': my_dr,
        })
        | (
            Q(**{
                score_field: my_score,
                'verified_contributions_count': my_vc,
                'distinct_repositories_count': my_dr,
            })
            & tie_last_q
        )
    ).count()
    return ahead + 1


def get_developer_ranks(identity: GitHubIdentity) -> dict:
    """Compute exact global, monthly, and 90-day ranks for a single developer."""
    rep = DeveloperReputation.objects.select_related('identity').filter(identity=identity).first()
    if not rep or identity.is_bot:
        return {'global_rank': None, 'monthly_rank': None, 'rolling_90d_rank': None}

    return {
        'global_rank': _exact_rank_for(rep, 'total_xp', exclude_zero=False),
        'monthly_rank': _exact_rank_for(rep, 'monthly_xp', exclude_zero=True),
        'rolling_90d_rank': _exact_rank_for(rep, 'rolling_90d_xp', exclude_zero=True),
    }


def get_leaderboard_filters() -> dict:
    """Return supported languages and active topics for leaderboard filtering."""
    cache_key = f"reputation:lb:v{get_leaderboard_cache_version()}:filters"
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached

    languages_seen = {lang.lower(): lang for lang in CORE_LANGUAGES}
    topic_counts: dict[str, int] = {}

    for rep in DeveloperReputation.objects.filter(identity__is_bot=False).only('language_xp', 'topic_xp'):
        for lang, xp in (rep.language_xp or {}).items():
            if lang and int(xp or 0) > 0 and lang.lower() not in languages_seen:
                languages_seen[lang.lower()] = lang
        for topic, xp in (rep.topic_xp or {}).items():
            if topic and int(xp or 0) > 0:
                topic_counts[topic] = topic_counts.get(topic, 0) + 1

    # Also include top indexed repository topics if few developer topic records exist yet
    if len(topic_counts) < 12:
        for repo_topics in Repository.objects.values_list('topics', flat=True)[:200]:
            for t in (repo_topics or [])[:5]:
                if t:
                    topic_counts[t] = topic_counts.get(t, 0) + 1

    ordered_languages = list(CORE_LANGUAGES) + sorted(
        [v for k, v in languages_seen.items() if v not in CORE_LANGUAGES]
    )
    ordered_topics = [
        t for t, _ in sorted(topic_counts.items(), key=lambda x: (-x[1], x[0]))[:24]
    ]
    payload = {'languages': ordered_languages, 'topics': ordered_topics}
    safe_cache_set(cache_key, payload, timeout=getattr(settings, 'REPUTATION_LEADERBOARD_CACHE_TTL', 300))
    return payload


def capture_leaderboard_snapshots() -> int:
    """Persist daily snapshots for global, monthly, and 90-day leaderboards and emit rank-change alerts."""
    saved = 0
    for scope in ('global', 'monthly', '90d'):
        period_key = _snapshot_period_key(scope)
        prev_ranks = _previous_ranks_map(scope, period_key)
        page = 1
        while True:
            lb = get_leaderboard(scope=scope, page=page, page_size=100)
            entries = lb['results']
            if not entries:
                break
            gh_ids = [e['github_user_id'] for e in entries]
            ident_map = {
                ident.github_user_id: ident
                for ident in GitHubIdentity.objects.filter(github_user_id__in=gh_ids)
            }
            for entry in entries:
                ident = ident_map.get(entry['github_user_id'])
                if not ident:
                    continue
                _, created = LeaderboardSnapshot.objects.update_or_create(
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
                prev_rank = prev_ranks.get(ident.id)
                if (
                    created
                    and ident.user_id
                    and prev_rank is not None
                    and prev_rank != entry['rank']
                    and scope in ('global', 'monthly')
                ):
                    delta = prev_rank - entry['rank']
                    direction = f"up {delta}" if delta > 0 else f"down {abs(delta)}"
                    ReputationNotification.objects.create(
                        user=ident.user,
                        identity=ident,
                        kind='rank_change',
                        title=f"{scope.title()} rank #{entry['rank']} ({direction})",
                        message=f"Your {scope} leaderboard rank moved from #{prev_rank} to #{entry['rank']}.",
                        metadata={
                            'scope': scope,
                            'previous_rank': prev_rank,
                            'new_rank': entry['rank'],
                            'delta': delta,
                        },
                    )
            if page >= lb['total_pages']:
                break
            page += 1
    return saved
