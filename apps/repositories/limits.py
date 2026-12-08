"""Small, cache-backed guardrail for paid AI chat requests."""
import logging
from datetime import date

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def consume_daily_ai_request(user_id):
    """Return whether this user is still within their daily AI request budget."""
    limit = settings.AI_CHAT_REQUESTS_PER_DAY
    key = f"ai-chat-requests:{date.today().isoformat()}:{user_id}"
    try:
        if cache.add(key, 1, timeout=60 * 60 * 26):
            return True
        return cache.incr(key) <= limit
    except Exception:
        # Do not take the service down if Redis is unavailable; alert through logs/Sentry.
        logger.exception("Unable to enforce AI request limit")
        return True
