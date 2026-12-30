"""
Django settings for config project.
"""

from pathlib import Path
import os
from dotenv import load_dotenv
from celery.schedules import crontab
from datetime import timedelta
import logging.config

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# ──────────────────────────────────────────────────────────────────────────────
# Security
# ──────────────────────────────────────────────────────────────────────────────

SECRET_KEY = os.getenv(
    'DJANGO_SECRET_KEY',
    'django-insecure-7@@yr%n#jylnk%kv_&38rpm_c$d4xnf-_8za4#x)zeh9z(*k&!'
)

DEBUG = True

ALLOWED_HOSTS = [
    "*",
]

# ──────────────────────────────────────────────────────────────────────────────
# Applications
# ──────────────────────────────────────────────────────────────────────────────

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party
    'corsheaders',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'django_celery_beat',

    # Local apps
    'apps.repositories',
    'apps.crawler',
    'apps.reputation',
    'apps.companion',
]

# ──────────────────────────────────────────────────────────────────────────────
# Middleware
# ──────────────────────────────────────────────────────────────────────────────

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

WSGI_APPLICATION = 'config.wsgi.application'

# ──────────────────────────────────────────────────────────────────────────────
# Templates
# ──────────────────────────────────────────────────────────────────────────────

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# ──────────────────────────────────────────────────────────────────────────────
# Database
# ──────────────────────────────────────────────────────────────────────────────

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

_db_url = os.getenv('DATABASE_URL')

if _db_url:
    import dj_database_url

    DATABASES['default'] = dj_database_url.config(
        default=_db_url,
        conn_max_age=600
    )

# ──────────────────────────────────────────────────────────────────────────────
# Password Validation
# ──────────────────────────────────────────────────────────────────────────────

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# ──────────────────────────────────────────────────────────────────────────────
# Internationalization
# ──────────────────────────────────────────────────────────────────────────────

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True

# ──────────────────────────────────────────────────────────────────────────────
# Static Files
# ──────────────────────────────────────────────────────────────────────────────

STATIC_URL = 'static/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ──────────────────────────────────────────────────────────────────────────────
# Email
# ──────────────────────────────────────────────────────────────────────────────

EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend'
)

EMAIL_HOST = os.getenv('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'true').lower() == 'true'
EMAIL_USE_SSL = os.getenv('EMAIL_USE_SSL', 'false').lower() == 'true'

DEFAULT_FROM_EMAIL = os.getenv(
    'DEFAULT_FROM_EMAIL',
    'noreply@reporadar.local'
)

# ──────────────────────────────────────────────────────────────────────────────
# Celery
# ──────────────────────────────────────────────────────────────────────────────

CELERY_BROKER_URL = os.getenv(
    'REDIS_URL',
    'redis://localhost:6379/0'
)

CELERY_RESULT_BACKEND = os.getenv(
    'REDIS_URL',
    'redis://localhost:6379/0'
)

CELERY_ACCEPT_CONTENT = ['application/json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'Asia/Kolkata'
CELERY_WORKER_POOL = 'solo'

CELERY_BEAT_SCHEDULE = {
    'crawl-all-categories-daily': {
        'task': 'crawler.run_all_categories',
        'schedule': crontab(hour=13, minute=15),
        'kwargs': {'per_category': 50},
    },
    'reputation-sync-connected-developers': {
        'task': 'reputation.sync_all_connected_identities',
        'schedule': crontab(minute='*/30'),
    },
    'reputation-reconcile-pending': {
        'task': 'reputation.reconcile_pending_contributions',
        'schedule': crontab(minute=45),
    },
    'reputation-refresh-time-windows-daily': {
        'task': 'reputation.refresh_all_reputations_and_snapshots',
        'schedule': crontab(hour=0, minute=15),
    },
    'reputation-process-outbox': {
        'task': 'reputation.process_outbox_events',
        'schedule': crontab(minute='*'),
    },
    'reputation-retry-failed-syncs': {
        'task': 'reputation.retry_due_failed_syncs',
        'schedule': crontab(minute='*/10'),
    },
}

# ──────────────────────────────────────────────────────────────────────────────
# CORS
# ──────────────────────────────────────────────────────────────────────────────

CORS_ALLOW_ALL_ORIGINS = True

CORS_ALLOWED_ORIGINS = [
    'http://localhost:5173',
    'http://127.0.0.1:5173',
    'https://main.d39hn19u7d9xkw.amplifyapp.com',
]

CORS_ALLOW_CREDENTIALS = True

CSRF_TRUSTED_ORIGINS = [
    'https://18-208-184-180.sslip.io',
    'https://main.d39hn19u7d9xkw.amplifyapp.com',
]

# ──────────────────────────────────────────────────────────────────────────────
# JWT
# ──────────────────────────────────────────────────────────────────────────────

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# ──────────────────────────────────────────────────────────────────────────────
# DRF
# ──────────────────────────────────────────────────────────────────────────────

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ),
}

# ──────────────────────────────────────────────────────────────────────────────
# Cache
# ──────────────────────────────────────────────────────────────────────────────

_REDIS_URL = os.getenv(
    'REDIS_URL',
    'redis://localhost:6379/1'
)

CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': _REDIS_URL,
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
        },
        'TIMEOUT': 60 * 15,
    }
}

# AI provider/model IDs are configuration, allowing controlled upgrades without
# a code deploy. Values reflect the providers' current SDKs as of 2026-12.
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite')
GEMINI_EMBEDDING_MODEL = os.getenv('GEMINI_EMBEDDING_MODEL', 'gemini-embedding-001')
GROQ_MODEL = os.getenv('GROQ_MODEL', 'openai/gpt-oss-120b')
# Keep generation settings explicit: they are part of the effective request and
# must therefore participate in AI response cache keys.
GEMINI_SUMMARY_TEMPERATURE = float(os.getenv('GEMINI_SUMMARY_TEMPERATURE', '0.2'))
GROQ_LEARNING_GUIDE_TEMPERATURE = float(os.getenv('GROQ_LEARNING_GUIDE_TEMPERATURE', '0.2'))
GROQ_STRUCTURED_GUIDE_TEMPERATURE = float(os.getenv('GROQ_STRUCTURED_GUIDE_TEMPERATURE', '0'))
AI_CACHE_TIMEOUT = int(os.getenv('AI_CACHE_TIMEOUT', str(60 * 60 * 24 * 30)))
AI_CHAT_REQUESTS_PER_DAY = int(os.getenv('AI_CHAT_REQUESTS_PER_DAY', '20'))

LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'formatters': {'verbose': {'format': '[{levelname}] {asctime} {name} — {message}', 'style': '{'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'verbose'}},
    'root': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')},
}

SENTRY_DSN = os.getenv('SENTRY_DSN', '')
if SENTRY_DSN:
    import sentry_sdk
    sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=float(os.getenv('SENTRY_TRACES_SAMPLE_RATE', '0.05')), send_default_pii=False)

# ──────────────────────────────────────────────────────────────────────────────
# GitHub OAuth, Webhooks & Developer Reputation Engine
# ──────────────────────────────────────────────────────────────────────────────

GITHUB_OAUTH_CLIENT_ID = os.getenv('GITHUB_OAUTH_CLIENT_ID', '')
GITHUB_OAUTH_CLIENT_SECRET = os.getenv('GITHUB_OAUTH_CLIENT_SECRET', '')
GITHUB_OAUTH_REDIRECT_URI = os.getenv('GITHUB_OAUTH_REDIRECT_URI', '')
GITHUB_OAUTH_SUCCESS_URL = os.getenv('GITHUB_OAUTH_SUCCESS_URL', '/#/reputation?github=connected')
GITHUB_WEBHOOK_SECRET = os.getenv('GITHUB_WEBHOOK_SECRET', '')
GITHUB_APP_SLUG = os.getenv('GITHUB_APP_SLUG', 'reporadar')

REPUTATION_SCORING_RULE_VERSION = os.getenv('REPUTATION_SCORING_RULE_VERSION', 'v1.1')
REPUTATION_SCORING_CONFIG = {
    'base_points': {
        'merged_pr': 30,
        'accepted_issue_resolution': 12,
        'approved_review': 10,
        'substantial_review_feedback': 5,
        'merged_docs_pr': 15,
        'meaningful_bug_report': 5,
        'significant_feature_pr': 40,
        'verified_release_contribution': 15,
        'repo_created': 10,
        'commit': 2,
        'discussion': 5,
        'discussion_comment': 3,
    },
    'multiplier': {
        'base': 0.8,
        'significance_weight': 0.1,
        'complexity_weight': 0.1,
    },
    'anti_abuse': {
        'max_comments_per_repo_per_day': 3,
        'max_issues_per_repo_per_day': 5,
        'max_commit_points_per_day': 10,
        'max_commits_scored_per_day': 5,
        'max_repos_created_per_day': 3,
        'max_discussions_per_repo_per_day': 3,
        'min_substantive_review_chars': 40,
        'min_meaningful_bug_chars': 50,
        'min_meaningful_commit_msg_chars': 8,
        'min_discussion_chars': 40,
    },
}
REPUTATION_LEADERBOARD_CACHE_TTL = int(os.getenv('REPUTATION_LEADERBOARD_CACHE_TTL', '300'))

# ──────────────────────────────────────────────────────────────────────────────
# Live GitHub Repository Search
# ──────────────────────────────────────────────────────────────────────────────

GITHUB_TOKEN = os.getenv('GITHUB_TOKEN', '')
GITHUB_LIVE_SEARCH_CACHE_TTL = int(os.getenv('GITHUB_LIVE_SEARCH_CACHE_TTL', '180'))
GITHUB_LIVE_SUGGEST_CACHE_TTL = int(os.getenv('GITHUB_LIVE_SUGGEST_CACHE_TTL', '60'))
GITHUB_API_TIMEOUT_CONNECT = float(os.getenv('GITHUB_API_TIMEOUT_CONNECT', '4'))
GITHUB_API_TIMEOUT_READ = float(os.getenv('GITHUB_API_TIMEOUT_READ', '8'))
GITHUB_LIVE_SEARCH_RATE_LIMIT_PER_MIN = int(os.getenv('GITHUB_LIVE_SEARCH_RATE_LIMIT_PER_MIN', '30'))
