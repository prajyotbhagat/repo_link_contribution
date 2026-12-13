import logging
from django.core.cache import cache

logger = logging.getLogger(__name__)

LB_VERSION_KEY = 'reputation:leaderboard:version'


def get_leaderboard_cache_version() -> int:
    try:
        val = cache.get(LB_VERSION_KEY)
        if val is None:
            cache.set(LB_VERSION_KEY, 1, timeout=None)
            return 1
        return int(val)
    except Exception:
        logger.debug('Cache unavailable reading leaderboard version', exc_info=True)
        return 1


def invalidate_leaderboard_cache() -> int:
    try:
        if cache.get(LB_VERSION_KEY) is None:
            cache.set(LB_VERSION_KEY, 2, timeout=None)
            return 2
        return cache.incr(LB_VERSION_KEY)
    except Exception:
        try:
            current = int(cache.get(LB_VERSION_KEY) or 1) + 1
            cache.set(LB_VERSION_KEY, current, timeout=None)
            return current
        except Exception:
            logger.debug('Cache unavailable invalidating leaderboard', exc_info=True)
            return 1


def safe_cache_get(key, default=None):
    try:
        val = cache.get(key)
        return default if val is None else val
    except Exception:
        return default


def safe_cache_set(key, value, timeout=300):
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        logger.debug('Cache set skipped for %s', key, exc_info=True)
