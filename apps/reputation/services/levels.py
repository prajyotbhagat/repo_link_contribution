LEVEL_THRESHOLDS = [
    (1, 0, 99, 'Explorer'),
    (2, 100, 299, 'Contributor'),
    (3, 300, 699, 'Builder'),
    (4, 700, 1499, 'Specialist'),
    (5, 1500, 2999, 'Expert'),
    (6, 3000, 5999, 'Master'),
    (7, 6000, 9999, 'Elite'),
    (8, 10000, None, 'Legend'),
]


def compute_level(total_xp: int) -> dict:
    xp = max(0, int(total_xp or 0))
    for level, min_xp, max_xp, title in LEVEL_THRESHOLDS:
        if max_xp is None or xp <= max_xp:
            next_level_xp = None if max_xp is None else max_xp + 1
            progress_pct = 100.0
            if next_level_xp is not None:
                span = next_level_xp - min_xp
                progress_pct = round(min(100.0, max(0.0, ((xp - min_xp) / span) * 100.0)), 1)
            return {
                'level': level,
                'title': title,
                'min_xp': min_xp,
                'next_level_xp': next_level_xp,
                'xp_to_next': 0 if next_level_xp is None else max(0, next_level_xp - xp),
                'progress_pct': progress_pct,
            }
    return {
        'level': 1,
        'title': 'Explorer',
        'min_xp': 0,
        'next_level_xp': 100,
        'xp_to_next': 100,
        'progress_pct': 0.0,
    }
