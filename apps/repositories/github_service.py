"""Centralized Live GitHub Repository Search Service.

Fetches fresh repository metadata, languages, commits, contributors, and
recent activity directly from the GitHub REST API with Redis caching,
strict input validation, timeouts, and graceful error handling.
"""
from __future__ import annotations

import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.cache import cache

from apps.crawler.github_app import GitHubAppAuth
from apps.reputation.services.cache import safe_cache_get, safe_cache_set

logger = logging.getLogger(__name__)

GITHUB_API_BASE = 'https://api.github.com'
GITHUB_API_VERSION = '2022-11-28'

OWNER_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$')
REPO_RE = re.compile(r'^[A-Za-z0-9._-]{1,100}$')
LINK_LAST_PAGE_RE = re.compile(r'[?&]page=(\d+)[^>]*>;\s*rel="last"')
LINK_NEXT_RE = re.compile(r'rel="next"')

DEFAULT_COMMITS_PER_PAGE = 10
DEFAULT_CONTRIBUTORS_PER_PAGE = 12
MAX_PER_PAGE = 30


# ─── Typed Service Exceptions ────────────────────────────────────────────────

class GitHubServiceError(Exception):
    status_code = 502
    code = 'github_error'

    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None, extra: dict | None = None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.extra = extra or {}

    def to_payload(self) -> dict:
        payload = {
            'error': self.code,
            'detail': self.message,
        }
        payload.update(self.extra)
        return payload


class InvalidRepositoryNameError(GitHubServiceError):
    status_code = 400
    code = 'invalid_repository_name'


class RepositoryNotFoundError(GitHubServiceError):
    status_code = 404
    code = 'repository_not_found'


class PrivateRepositoryError(GitHubServiceError):
    status_code = 403
    code = 'repository_forbidden'


class GitHubRateLimitError(GitHubServiceError):
    status_code = 429
    code = 'rate_limit_exceeded'


class GitHubTimeoutError(GitHubServiceError):
    status_code = 504
    code = 'github_timeout'


class GitHubUnavailableError(GitHubServiceError):
    status_code = 502
    code = 'github_unavailable'


# ─── Validation & Helpers ────────────────────────────────────────────────────

def normalize_repository_name(raw_name: str | None) -> tuple[str, str]:
    """Validate and normalize a GitHub repository identifier into (owner, repo).

    Accepts `owner/repo`, `owner/repo.git`, or full `https://github.com/owner/repo` URLs.
    """
    value = (raw_name or '').strip()
    if not value:
        raise InvalidRepositoryNameError(
            'Please enter a repository name in the format "owner/repository" (for example, facebook/react).'
        )

    # Reject control characters or embedded whitespace immediately.
    if any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise InvalidRepositoryNameError(
            'Repository names cannot contain spaces or control characters. Use "owner/repository".'
        )

    # Allow pasting full GitHub repository URLs safely.
    if '://' in value or value.lower().startswith('github.com/'):
        candidate = value if '://' in value else f'https://{value}'
        parsed = urlparse(candidate)
        if parsed.netloc.lower() not in ('github.com', 'www.github.com'):
            raise InvalidRepositoryNameError(
                'Only GitHub repository URLs or "owner/repository" names are supported.'
            )
        value = parsed.path

    value = value.strip('/')
    parts = [p for p in value.split('/') if p]
    if len(parts) < 2:
        raise InvalidRepositoryNameError(
            f'Invalid repository format "{raw_name.strip()[:80]}". Use "owner/repository" (for example, vercel/next.js).'
        )
    if len(parts) > 2:
        raise InvalidRepositoryNameError(
            'Please specify only "owner/repository" without extra path segments.'
        )

    owner, repo = parts[0], parts[1]
    if repo.endswith('.git'):
        repo = repo[:-4]

    if not OWNER_RE.match(owner):
        raise InvalidRepositoryNameError(
            f'Invalid GitHub owner name "{owner[:40]}". Owners may only contain letters, numbers, and hyphens.'
        )
    if not repo or not REPO_RE.match(repo) or '..' in repo or repo in ('.', '..'):
        raise InvalidRepositoryNameError(
            f'Invalid GitHub repository name "{repo[:60]}".'
        )

    return owner, repo


def parse_bounded_int(raw_value, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(raw_value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def parse_bool_flag(raw_value) -> bool:
    return str(raw_value or '').strip().lower() in ('1', 'true', 'yes')


def enforce_client_rate_limit(client_key: str, *, scope: str = 'search', limit: int | None = None) -> None:
    """Best-effort per-client burst protection backed by the configured cache."""
    max_requests = limit if limit is not None else getattr(settings, 'GITHUB_LIVE_SEARCH_RATE_LIMIT_PER_MIN', 30)
    bucket = int(time.time() // 60)
    key = f'repo_live:rl:{scope}:{client_key}:{bucket}'
    try:
        current = cache.get(key)
        if current is None:
            cache.set(key, 1, timeout=70)
            return
        if int(current) >= max_requests:
            raise GitHubRateLimitError(
                'Too many live search requests from your session. Please wait a moment and try again.',
                extra={'retry_after': 60 - (int(time.time()) % 60)},
            )
        try:
            cache.incr(key)
        except Exception:
            cache.set(key, int(current) + 1, timeout=70)
    except GitHubRateLimitError:
        raise
    except Exception:
        # Never block search solely because Redis is unreachable.
        logger.debug('Rate limiter cache unavailable for %s', scope, exc_info=True)


def _extract_rate_limit_meta(headers) -> dict:
    remaining_raw = headers.get('X-RateLimit-Remaining')
    reset_raw = headers.get('X-RateLimit-Reset')
    meta = {}
    if remaining_raw is not None:
        try:
            meta['rate_limit_remaining'] = int(remaining_raw)
        except (TypeError, ValueError):
            pass
    if reset_raw is not None:
        try:
            reset_ts = int(reset_raw)
            meta['rate_limit_reset'] = datetime.fromtimestamp(reset_ts, tz=timezone.utc).isoformat()
            meta['_reset_ts'] = reset_ts
        except (TypeError, ValueError):
            pass
    return meta


def _parse_last_page(link_header: str | None) -> int | None:
    if not link_header:
        return None
    match = LINK_LAST_PAGE_RE.search(link_header)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def _has_next_page(link_header: str | None) -> bool:
    return bool(link_header and LINK_NEXT_RE.search(link_header))


# ─── Service Implementation ──────────────────────────────────────────────────

class LiveGitHubRepositoryService:
    """Fetches and normalizes live repository information from GitHub REST API."""

    def __init__(self, app_auth: GitHubAppAuth | None = None):
        self.app_auth = app_auth or GitHubAppAuth()
        self.connect_timeout = float(getattr(settings, 'GITHUB_API_TIMEOUT_CONNECT', 4))
        self.read_timeout = float(getattr(settings, 'GITHUB_API_TIMEOUT_READ', 8))
        self.cache_ttl = int(getattr(settings, 'GITHUB_LIVE_SEARCH_CACHE_TTL', 180))
        self.suggest_cache_ttl = int(getattr(settings, 'GITHUB_LIVE_SUGGEST_CACHE_TTL', 60))

    def _build_headers(self, *, authenticated: bool = True) -> dict[str, str]:
        """Build GitHub REST headers using server-side credentials when configured.

        Never leaks tokens to callers or logs.
        """
        headers = {
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': GITHUB_API_VERSION,
            'User-Agent': 'RepoRadar-LiveSearch',
        }
        if not authenticated:
            return headers
        pat = getattr(settings, 'GITHUB_TOKEN', '') or os.getenv('GITHUB_TOKEN', '')
        if pat:
            headers['Authorization'] = f'Bearer {pat.strip()}'
            return headers
        if self.app_auth.configured:
            try:
                token = self.app_auth.installation_token()
                if token:
                    headers['Authorization'] = f'Bearer {token}'
            except Exception:
                logger.warning('GitHub App token generation failed; falling back to unauthenticated request')
        return headers

    def _request_with_auth_fallback(
        self,
        path: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
    ) -> tuple[requests.Response, dict]:
        """Execute a GitHub GET request; if configured credentials return 401, retry unauthenticated once."""
        req_headers = headers if headers is not None else self._build_headers(authenticated=True)
        response = self._request(path, params=params, headers=req_headers)
        if response.status_code == 401 and 'Authorization' in req_headers:
            logger.warning(
                'Configured GitHub credentials were rejected (401); retrying %s without auth for public access',
                path,
            )
            public_headers = self._build_headers(authenticated=False)
            response = self._request(path, params=params, headers=public_headers)
            return response, public_headers
        return response, req_headers

    def _request(self, path: str, *, params: dict | None = None, headers: dict | None = None) -> requests.Response:
        url = f'{GITHUB_API_BASE}{path}'
        req_headers = headers or self._build_headers()
        try:
            response = requests.get(
                url,
                headers=req_headers,
                params=params,
                timeout=(self.connect_timeout, self.read_timeout),
            )
        except requests.Timeout as exc:
            raise GitHubTimeoutError(
                'GitHub took too long to respond. Please try again in a moment.'
            ) from exc
        except requests.RequestException as exc:
            logger.warning('GitHub API network error on %s: %s', path, type(exc).__name__)
            raise GitHubUnavailableError(
                'Unable to reach GitHub right now. Please check connectivity and try again.'
            ) from exc
        return response

    def _raise_for_status(self, response: requests.Response, full_name: str) -> None:
        status = response.status_code
        if 200 <= status < 300:
            return

        rate_meta = _extract_rate_limit_meta(response.headers)
        retry_after_raw = response.headers.get('Retry-After')
        retry_after = None
        if retry_after_raw:
            try:
                retry_after = max(1, int(retry_after_raw))
            except ValueError:
                retry_after = None
        elif rate_meta.get('_reset_ts'):
            retry_after = max(1, rate_meta['_reset_ts'] - int(time.time()))

        body_message = ''
        try:
            body_message = str(response.json().get('message', '') or '')
        except Exception:
            body_message = ''

        if status == 404:
            raise RepositoryNotFoundError(
                f'Repository "{full_name}" was not found on GitHub, or it may be private without authorization.'
            )

        if status == 429 or (
            status == 403
            and (
                rate_meta.get('rate_limit_remaining') == 0
                or 'rate limit' in body_message.lower()
            )
        ):
            extra = {}
            if retry_after:
                extra['retry_after'] = retry_after
            if rate_meta.get('rate_limit_reset'):
                extra['rate_limit_reset'] = rate_meta['rate_limit_reset']
            wait_hint = f' Please retry in about {retry_after}s.' if retry_after and retry_after <= 3600 else ''
            raise GitHubRateLimitError(
                f'GitHub API rate limit reached.{wait_hint} Cached results remain available.',
                extra=extra,
            )

        if status in (401, 403):
            raise PrivateRepositoryError(
                f'Access to "{full_name}" is restricted. Private repositories require GitHub authorization.'
            )

        if status >= 500:
            raise GitHubUnavailableError(
                'GitHub is temporarily unavailable (upstream server error). Please try again shortly.'
            )

        raise GitHubUnavailableError(
            f'GitHub returned an unexpected status ({status}) while fetching "{full_name}".'
        )

    def _fetch_languages(self, full_name: str, headers: dict) -> list[dict]:
        try:
            resp = self._request(f'/repos/{full_name}/languages', headers=headers)
            if resp.status_code != 200:
                return []
            raw = resp.json()
            if not isinstance(raw, dict) or not raw:
                return []
            total = sum(v for v in raw.values() if isinstance(v, (int, float)) and v > 0)
            if total <= 0:
                return []
            items = [
                {
                    'name': lang,
                    'bytes': int(count),
                    'percentage': round((count / total) * 100, 1),
                }
                for lang, count in sorted(raw.items(), key=lambda pair: pair[1], reverse=True)
                if isinstance(count, (int, float)) and count > 0
            ]
            return items[:12]
        except GitHubServiceError:
            return []

    def _fetch_commits_page(
        self,
        full_name: str,
        headers: dict,
        *,
        page: int = 1,
        per_page: int = DEFAULT_COMMITS_PER_PAGE,
    ) -> dict:
        try:
            resp = self._request(
                f'/repos/{full_name}/commits',
                params={'page': page, 'per_page': per_page},
                headers=headers,
            )
            if resp.status_code != 200:
                return {'items': [], 'page': page, 'per_page': per_page, 'has_more': False}
            raw_list = resp.json()
            if not isinstance(raw_list, list):
                return {'items': [], 'page': page, 'per_page': per_page, 'has_more': False}
            items = [self._normalize_commit(c) for c in raw_list if isinstance(c, dict)]
            has_more = _has_next_page(resp.headers.get('Link')) or len(items) == per_page
            return {
                'items': items,
                'page': page,
                'per_page': per_page,
                'has_more': has_more,
            }
        except GitHubServiceError:
            return {'items': [], 'page': page, 'per_page': per_page, 'has_more': False}

    def _fetch_contributors_page(
        self,
        full_name: str,
        headers: dict,
        *,
        page: int = 1,
        per_page: int = DEFAULT_CONTRIBUTORS_PER_PAGE,
    ) -> dict:
        try:
            resp = self._request(
                f'/repos/{full_name}/contributors',
                params={'page': page, 'per_page': per_page},
                headers=headers,
            )
            if resp.status_code != 200:
                return {'items': [], 'page': page, 'per_page': per_page, 'has_more': False, 'total_count': None}
            raw_list = resp.json()
            if not isinstance(raw_list, list):
                return {'items': [], 'page': page, 'per_page': per_page, 'has_more': False, 'total_count': None}
            items = [self._normalize_contributor(c) for c in raw_list if isinstance(c, dict)]
            link_header = resp.headers.get('Link')
            last_page = _parse_last_page(link_header)
            total_count = None
            if last_page is not None:
                total_count = last_page * per_page if per_page > 1 else last_page
            elif not _has_next_page(link_header) and page == 1:
                total_count = len(items)
            return {
                'items': items,
                'page': page,
                'per_page': per_page,
                'has_more': _has_next_page(link_header),
                'total_count': total_count,
            }
        except GitHubServiceError:
            return {'items': [], 'page': page, 'per_page': per_page, 'has_more': False, 'total_count': None}

    def _fetch_recent_events(self, full_name: str, headers: dict, remaining_quota: int | None) -> list[dict]:
        # Only call /events when we have comfortable quota headroom to avoid rate-limit burn.
        if remaining_quota is not None and remaining_quota < 12:
            return []
        try:
            resp = self._request(
                f'/repos/{full_name}/events',
                params={'per_page': 10},
                headers=headers,
            )
            if resp.status_code != 200:
                return []
            raw_list = resp.json()
            if not isinstance(raw_list, list):
                return []
            events = []
            for ev in raw_list[:8]:
                if not isinstance(ev, dict):
                    continue
                ev_type = ev.get('type') or 'Activity'
                actor = ev.get('actor') or {}
                payload = ev.get('payload') or {}
                summary = self._summarize_event(ev_type, payload)
                events.append({
                    'id': str(ev.get('id') or ''),
                    'type': ev_type,
                    'summary': summary,
                    'actor': {
                        'login': actor.get('login') or 'unknown',
                        'avatar_url': actor.get('avatar_url') or '',
                    },
                    'created_at': ev.get('created_at'),
                })
            return events
        except GitHubServiceError:
            return []

    @staticmethod
    def _summarize_event(ev_type: str, payload: dict) -> str:
        if ev_type == 'PushEvent':
            count = payload.get('size') or len(payload.get('commits') or [])
            ref = str(payload.get('ref') or '').removeprefix('refs/heads/')
            if count:
                return f'Pushed {count} commit{"s" if count != 1 else ""}' + (f' to {ref}' if ref else '')
            return f'Pushed updates' + (f' to {ref}' if ref else '')
        if ev_type == 'PullRequestEvent':
            action = payload.get('action') or 'updated'
            pr = payload.get('pull_request') or {}
            num = pr.get('number')
            return f'{action.capitalize()} pull request' + (f' #{num}' if num else '')
        if ev_type == 'IssuesEvent':
            action = payload.get('action') or 'updated'
            issue = payload.get('issue') or {}
            num = issue.get('number')
            return f'{action.capitalize()} issue' + (f' #{num}' if num else '')
        if ev_type == 'ReleaseEvent':
            rel = payload.get('release') or {}
            tag = rel.get('tag_name') or ''
            return f'Published release {tag}'.strip()
        if ev_type == 'WatchEvent':
            return 'Starred the repository'
        if ev_type == 'ForkEvent':
            return 'Forked the repository'
        if ev_type == 'IssueCommentEvent':
            return 'Commented on an issue'
        if ev_type == 'PullRequestReviewEvent':
            return 'Reviewed a pull request'
        return ev_type.replace('Event', '')

    @staticmethod
    def _normalize_commit(raw: dict) -> dict:
        commit_obj = raw.get('commit') or {}
        author_meta = commit_obj.get('author') or {}
        gh_author = raw.get('author') or {}
        message = (commit_obj.get('message') or '').strip()
        headline = message.splitlines()[0] if message else 'Commit'
        sha = str(raw.get('sha') or '')
        return {
            'sha': sha,
            'short_sha': sha[:7],
            'message': headline[:200],
            'html_url': raw.get('html_url') or '',
            'date': author_meta.get('date'),
            'author': {
                'name': author_meta.get('name') or gh_author.get('login') or 'Unknown',
                'login': gh_author.get('login') or '',
                'avatar_url': gh_author.get('avatar_url') or '',
                'html_url': gh_author.get('html_url') or '',
            },
        }

    @staticmethod
    def _normalize_contributor(raw: dict) -> dict:
        return {
            'id': raw.get('id'),
            'login': raw.get('login') or 'contributor',
            'avatar_url': raw.get('avatar_url') or '',
            'html_url': raw.get('html_url') or '',
            'contributions': int(raw.get('contributions') or 0),
            'type': raw.get('type') or 'User',
        }

    def fetch_repository(
        self,
        raw_name: str,
        *,
        refresh: bool = False,
        commits_page: int = 1,
        commits_per_page: int = DEFAULT_COMMITS_PER_PAGE,
        contributors_page: int = 1,
        contributors_per_page: int = DEFAULT_CONTRIBUTORS_PER_PAGE,
    ) -> dict:
        owner, repo = normalize_repository_name(raw_name)
        canonical = f'{owner}/{repo}'
        cache_key = (
            f'repo_live:v1:{canonical.lower()}'
            f':cp{commits_page}:cs{commits_per_page}'
            f':kp{contributors_page}:ks{contributors_per_page}'
        )

        if not refresh:
            cached = safe_cache_get(cache_key)
            if isinstance(cached, dict):
                result = {
                    **cached,
                    'meta': {
                        **(cached.get('meta') or {}),
                        'cached': True,
                    },
                }
                return result

        headers = self._build_headers()
        primary_resp, headers = self._request_with_auth_fallback(f'/repos/{canonical}', headers=headers)
        self._raise_for_status(primary_resp, canonical)

        repo_data = primary_resp.json()
        if not isinstance(repo_data, dict):
            raise GitHubUnavailableError('GitHub returned an invalid repository payload.')

        rate_meta = _extract_rate_limit_meta(primary_resp.headers)
        remaining_quota = rate_meta.get('rate_limit_remaining')
        actual_full_name = repo_data.get('full_name') or canonical

        # Fetch supplementary sections in parallel only after the primary repo exists.
        with ThreadPoolExecutor(max_workers=4) as executor:
            lang_future = executor.submit(self._fetch_languages, actual_full_name, headers)
            commits_future = executor.submit(
                self._fetch_commits_page,
                actual_full_name,
                headers,
                page=commits_page,
                per_page=commits_per_page,
            )
            contrib_future = executor.submit(
                self._fetch_contributors_page,
                actual_full_name,
                headers,
                page=contributors_page,
                per_page=contributors_per_page,
            )
            events_future = executor.submit(
                self._fetch_recent_events,
                actual_full_name,
                headers,
                remaining_quota,
            )

            languages = lang_future.result()
            commits = commits_future.result()
            contributors = contrib_future.result()
            events = events_future.result()

        owner_raw = repo_data.get('owner') or {}
        license_raw = repo_data.get('license')
        license_info = None
        if isinstance(license_raw, dict) and (license_raw.get('name') or license_raw.get('spdx_id')):
            license_info = {
                'key': license_raw.get('key') or '',
                'name': license_raw.get('name') or license_raw.get('spdx_id') or 'Custom',
                'spdx_id': license_raw.get('spdx_id') or '',
            }

        # Fallback activity entries from recent commits if GitHub /events is empty or skipped.
        recent_activity = events
        if not recent_activity and commits.get('items'):
            recent_activity = [
                {
                    'id': f"commit-{c['short_sha']}",
                    'type': 'Commit',
                    'summary': c['message'],
                    'actor': {
                        'login': c['author']['login'] or c['author']['name'],
                        'avatar_url': c['author']['avatar_url'],
                    },
                    'created_at': c['date'],
                    'html_url': c['html_url'],
                }
                for c in commits['items'][:6]
            ]

        fetched_at = datetime.now(timezone.utc).isoformat()
        payload = {
            'id': repo_data.get('id'),
            'name': repo_data.get('name') or repo,
            'full_name': actual_full_name,
            'description': repo_data.get('description') or '',
            'html_url': repo_data.get('html_url') or f'https://github.com/{actual_full_name}',
            'homepage': repo_data.get('homepage') or '',
            'visibility': repo_data.get('visibility') or ('private' if repo_data.get('private') else 'public'),
            'private': bool(repo_data.get('private')),
            'archived': bool(repo_data.get('archived')),
            'fork': bool(repo_data.get('fork')),
            'owner': {
                'login': owner_raw.get('login') or owner,
                'avatar_url': owner_raw.get('avatar_url') or '',
                'html_url': owner_raw.get('html_url') or f'https://github.com/{owner}',
                'type': owner_raw.get('type') or 'User',
            },
            'language': repo_data.get('language') or (languages[0]['name'] if languages else None),
            'languages': languages,
            'license': license_info,
            'topics': list(repo_data.get('topics') or []),
            'stargazers_count': int(repo_data.get('stargazers_count') or 0),
            'forks_count': int(repo_data.get('forks_count') or 0),
            'watchers_count': int(repo_data.get('subscribers_count') or repo_data.get('watchers_count') or 0),
            'subscribers_count': int(repo_data.get('subscribers_count') or 0),
            'open_issues_count': int(repo_data.get('open_issues_count') or 0),
            'size_kb': int(repo_data.get('size') or 0),
            'contributors_count': contributors.get('total_count'),
            'default_branch': repo_data.get('default_branch') or 'main',
            'created_at': repo_data.get('created_at'),
            'updated_at': repo_data.get('updated_at'),
            'pushed_at': repo_data.get('pushed_at'),
            'commits': commits,
            'contributors': contributors,
            'recent_activity': recent_activity,
            'meta': {
                'cached': False,
                'fetched_at': fetched_at,
                'cache_ttl_seconds': self.cache_ttl,
                'rate_limit_remaining': remaining_quota,
                'rate_limit_reset': rate_meta.get('rate_limit_reset'),
            },
        }

        safe_cache_set(cache_key, payload, timeout=self.cache_ttl)
        return payload

    def fetch_commits(self, raw_name: str, *, page: int = 1, per_page: int = DEFAULT_COMMITS_PER_PAGE) -> dict:
        owner, repo = normalize_repository_name(raw_name)
        canonical = f'{owner}/{repo}'
        cache_key = f'repo_live:commits:{canonical.lower()}:p{page}:s{per_page}'
        cached = safe_cache_get(cache_key)
        if isinstance(cached, dict):
            return {**cached, 'cached': True}

        headers = self._build_headers()
        resp, _ = self._request_with_auth_fallback(
            f'/repos/{canonical}/commits',
            params={'page': page, 'per_page': per_page},
            headers=headers,
        )
        self._raise_for_status(resp, canonical)
        raw_list = resp.json() if isinstance(resp.json(), list) else []
        items = [self._normalize_commit(c) for c in raw_list if isinstance(c, dict)]
        payload = {
            'full_name': canonical,
            'items': items,
            'page': page,
            'per_page': per_page,
            'has_more': _has_next_page(resp.headers.get('Link')) or len(items) == per_page,
            'cached': False,
        }
        safe_cache_set(cache_key, payload, timeout=self.cache_ttl)
        return payload

    def fetch_contributors(self, raw_name: str, *, page: int = 1, per_page: int = DEFAULT_CONTRIBUTORS_PER_PAGE) -> dict:
        owner, repo = normalize_repository_name(raw_name)
        canonical = f'{owner}/{repo}'
        cache_key = f'repo_live:contribs:{canonical.lower()}:p{page}:s{per_page}'
        cached = safe_cache_get(cache_key)
        if isinstance(cached, dict):
            return {**cached, 'cached': True}

        headers = self._build_headers()
        resp, _ = self._request_with_auth_fallback(
            f'/repos/{canonical}/contributors',
            params={'page': page, 'per_page': per_page},
            headers=headers,
        )
        self._raise_for_status(resp, canonical)
        raw_list = resp.json() if isinstance(resp.json(), list) else []
        items = [self._normalize_contributor(c) for c in raw_list if isinstance(c, dict)]
        link_header = resp.headers.get('Link')
        last_page = _parse_last_page(link_header)
        payload = {
            'full_name': canonical,
            'items': items,
            'page': page,
            'per_page': per_page,
            'has_more': _has_next_page(link_header),
            'total_count': (last_page * per_page if per_page > 1 else last_page) if last_page else (len(items) if page == 1 and not _has_next_page(link_header) else None),
            'cached': False,
        }
        safe_cache_set(cache_key, payload, timeout=self.cache_ttl)
        return payload

    def suggest_repositories(self, raw_query: str, *, limit: int = 6) -> list[dict]:
        """Return lightweight autocomplete suggestions from GitHub Search API (cached)."""
        q = (raw_query or '').strip()
        if len(q) < 2 or len(q) > 100:
            return []
        cache_key = f'repo_live:suggest:{q.lower()}:{limit}'
        cached = safe_cache_get(cache_key)
        if isinstance(cached, list):
            return cached

        headers = self._build_headers()
        try:
            resp, _ = self._request_with_auth_fallback(
                '/search/repositories',
                params={'q': q, 'sort': 'stars', 'order': 'desc', 'per_page': min(limit, 8)},
                headers=headers,
            )
            if resp.status_code != 200:
                return []
            items = resp.json().get('items') or []
            suggestions = [
                {
                    'full_name': item.get('full_name'),
                    'description': (item.get('description') or '')[:140],
                    'language': item.get('language'),
                    'stargazers_count': int(item.get('stargazers_count') or 0),
                    'avatar_url': (item.get('owner') or {}).get('avatar_url') or '',
                    'source': 'github',
                }
                for item in items
                if item.get('full_name')
            ]
            safe_cache_set(cache_key, suggestions, timeout=self.suggest_cache_ttl)
            return suggestions
        except GitHubServiceError:
            return []
