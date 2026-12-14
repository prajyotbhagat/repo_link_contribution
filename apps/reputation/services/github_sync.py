import logging
import time
import requests
from django.utils import timezone
from apps.repositories.models import Repository
from apps.reputation.models import GitHubIdentity
from apps.reputation.services.cache import safe_cache_get, safe_cache_set
from apps.reputation.services.crypto import decrypt_token
from apps.reputation.services.verification import (
    process_issue_event,
    process_pull_request_event,
    process_pull_request_review_event,
)

logger = logging.getLogger(__name__)

GITHUB_GRAPHQL_URL = 'https://api.github.com/graphql'
GITHUB_REST_SEARCH_ISSUES = 'https://api.github.com/search/issues'
GITHUB_REST_REPO_URL = 'https://api.github.com/repos'


GRAPHQL_CONTRIB_QUERY = """
query($login: String!, $prAfter: String) {
  user(login: $login) {
    contributionsCollection {
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      pullRequestContributions(first: 25, after: $prAfter) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          pullRequest {
            number
            title
            body
            url
            state
            merged
            mergedAt
            createdAt
            closedAt
            changedFiles
            additions
            deletions
            author { login }
            labels(first: 10) {
              nodes { name }
            }
            repository {
              databaseId
              nameWithOwner
              isPrivate
              stargazerCount
              forkCount
              primaryLanguage { name }
              repositoryTopics(first: 10) {
                nodes {
                  topic { name }
                }
              }
            }
          }
        }
      }
      pullRequestReviewContributions(first: 25) {
        nodes {
          pullRequestReview {
            databaseId
            state
            body
            url
            submittedAt
            pullRequest {
              number
              title
              url
              author { login }
              repository {
                databaseId
                nameWithOwner
                isPrivate
                stargazerCount
                forkCount
                primaryLanguage { name }
                repositoryTopics(first: 10) {
                  nodes {
                    topic { name }
                  }
                }
              }
            }
          }
        }
      }
      issueContributions(first: 25) {
        nodes {
          issue {
            number
            title
            body
            url
            state
            stateReason
            createdAt
            labels(first: 10) {
              nodes { name }
            }
            repository {
              databaseId
              nameWithOwner
              isPrivate
              stargazerCount
              forkCount
              primaryLanguage { name }
              repositoryTopics(first: 10) {
                nodes {
                  topic { name }
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def _github_headers(token: str, etag: str = '') -> dict:
    headers = {
        'Accept': 'application/vnd.github+json',
        'Authorization': f'Bearer {token}',
        'User-Agent': 'RepoRadar-Sync',
    }
    if etag:
        headers['If-None-Match'] = etag
    return headers


def _handle_rate_limit(resp: requests.Response) -> bool:
    """Return True if rate limited and caller should stop pagination."""
    remaining = resp.headers.get('X-RateLimit-Remaining')
    if resp.status_code in (403, 429) or remaining == '0':
        retry_after = int(resp.headers.get('Retry-After', '5') or 5)
        logger.warning(
            'GitHub API rate limit reached during sync (status=%s, remaining=%s); pausing %ss',
            resp.status_code, remaining, min(retry_after, 5),
        )
        time.sleep(min(retry_after, 5))
        return True
    return False


def _extract_repo_topics(repo_node: dict) -> list[str]:
    nodes = (repo_node.get('repositoryTopics') or {}).get('nodes') or []
    return [
        n['topic']['name']
        for n in nodes
        if isinstance(n, dict) and isinstance(n.get('topic'), dict) and n['topic'].get('name')
    ]


def _graphql_repo_payload(repo_node: dict) -> dict:
    return {
        'id': repo_node.get('databaseId') or repo_node.get('nameWithOwner'),
        'full_name': repo_node.get('nameWithOwner'),
        'language': (repo_node.get('primaryLanguage') or {}).get('name', ''),
        'topics': _extract_repo_topics(repo_node),
        'stargazers_count': repo_node.get('stargazerCount', 0),
        'forks_count': repo_node.get('forkCount', 0),
    }


def _get_cached_repo_meta(full_name: str, token: str) -> dict:
    """Return cached public repository metadata for accurate language/topic/significance scoring."""
    local_repo = Repository.objects.filter(full_name__iexact=full_name).first()
    if local_repo:
        return {
            'id': local_repo.github_id,
            'full_name': local_repo.full_name,
            'language': local_repo.language or '',
            'topics': local_repo.topics or [],
            'stargazers_count': local_repo.stars,
            'forks_count': local_repo.forks,
        }

    cache_key = f"reputation:repo_meta:{full_name.lower()}"
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached

    fallback = {'id': full_name, 'full_name': full_name}
    try:
        resp = requests.get(
            f"{GITHUB_REST_REPO_URL}/{full_name}",
            headers=_github_headers(token),
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get('private'):
                return {}
            meta = {
                'id': data.get('id') or full_name,
                'full_name': data.get('full_name') or full_name,
                'language': data.get('language') or '',
                'topics': data.get('topics') or [],
                'stargazers_count': data.get('stargazers_count', 0),
                'forks_count': data.get('forks_count', 0),
            }
            safe_cache_set(cache_key, meta, timeout=3600)
            return meta
        if resp.status_code in (403, 429):
            _handle_rate_limit(resp)
    except Exception:
        logger.debug('Skipped repo metadata fetch for %s', full_name, exc_info=True)
    return fallback


def sync_identity_contributions(identity: GitHubIdentity, *, backfill: bool = False) -> dict:
    """Synchronize public contributions outside installed repositories using GraphQL + REST."""
    token = decrypt_token(identity.oauth_access_token_encrypted)
    if not token:
        identity.sync_status = 'no_token'
        identity.save(update_fields=['sync_status'])
        return {'status': 'skipped', 'reason': 'no_oauth_token'}

    identity.sync_status = 'syncing'
    identity.save(update_fields=['sync_status'])

    synced_prs = 0
    synced_reviews = 0
    synced_issues = 0
    graphql_summary = {}

    try:
        # 1. GitHub GraphQL contribution collection (paginated on backfill; strictly public repos only)
        pr_cursor = None
        max_gql_pages = 3 if backfill else 1
        for gql_page in range(max_gql_pages):
            gql_resp = requests.post(
                GITHUB_GRAPHQL_URL,
                headers=_github_headers(token),
                json={
                    'query': GRAPHQL_CONTRIB_QUERY,
                    'variables': {'login': identity.username, 'prAfter': pr_cursor},
                },
                timeout=20,
            )
            if gql_resp.status_code != 200:
                _handle_rate_limit(gql_resp)
                break

            gql_data = (gql_resp.json().get('data') or {}).get('user') or {}
            collection = gql_data.get('contributionsCollection') or {}
            if gql_page == 0:
                graphql_summary = {
                    'total_prs': collection.get('totalPullRequestContributions', 0),
                    'total_reviews': collection.get('totalPullRequestReviewContributions', 0),
                    'total_issues': collection.get('totalIssueContributions', 0),
                }

                # Process reviews from page 0
                review_nodes = (collection.get('pullRequestReviewContributions') or {}).get('nodes') or []
                for r_node in review_nodes:
                    rev = (r_node or {}).get('pullRequestReview') or {}
                    pr_node = rev.get('pullRequest') or {}
                    repo_node = pr_node.get('repository') or {}
                    if not repo_node.get('nameWithOwner') or repo_node.get('isPrivate'):
                        continue
                    pr_author_login = (pr_node.get('author') or {}).get('login', '')
                    is_self = bool(pr_author_login and pr_author_login.lower() == identity.username.lower())
                    synthetic_pr = {
                        'number': pr_node.get('number'),
                        'title': pr_node.get('title', ''),
                        'html_url': pr_node.get('url', ''),
                        'user': {'id': 0 if not is_self else identity.github_user_id, 'login': pr_author_login},
                    }
                    synthetic_review = {
                        'id': rev.get('databaseId'),
                        'state': rev.get('state', 'COMMENTED'),
                        'body': rev.get('body') or '',
                        'html_url': rev.get('url', ''),
                        'submitted_at': rev.get('submittedAt'),
                        'user': {
                            'id': identity.github_user_id,
                            'login': identity.username,
                            'type': identity.account_type,
                        },
                    }
                    if synthetic_review['id']:
                        process_pull_request_review_event(
                            action='submitted',
                            review=synthetic_review,
                            pr=synthetic_pr,
                            repo_payload=_graphql_repo_payload(repo_node),
                            source='graphql_sync',
                        )
                        synced_reviews += 1

                # Process public issues from page 0
                issue_nodes = (collection.get('issueContributions') or {}).get('nodes') or []
                for i_node in issue_nodes:
                    iss = (i_node or {}).get('issue') or {}
                    repo_node = iss.get('repository') or {}
                    if not repo_node.get('nameWithOwner') or repo_node.get('isPrivate'):
                        continue
                    labels = [{'name': l.get('name', '')} for l in ((iss.get('labels') or {}).get('nodes') or []) if l]
                    state_lower = (iss.get('state') or 'OPEN').lower()
                    process_issue_event(
                        action='closed' if state_lower == 'closed' else 'opened',
                        issue={
                            'number': iss.get('number'),
                            'title': iss.get('title', ''),
                            'body': iss.get('body') or '',
                            'html_url': iss.get('url', ''),
                            'state': state_lower,
                            'state_reason': (iss.get('stateReason') or '').lower() or None,
                            'created_at': iss.get('createdAt'),
                            'labels': labels,
                            'user': {
                                'id': identity.github_user_id,
                                'login': identity.username,
                                'type': identity.account_type,
                            },
                        },
                        repo_payload=_graphql_repo_payload(repo_node),
                        source='graphql_sync',
                    )
                    synced_issues += 1

            pr_conn = collection.get('pullRequestContributions') or {}
            nodes = pr_conn.get('nodes') or []
            for node in nodes:
                pr_node = (node or {}).get('pullRequest') or {}
                repo_node = pr_node.get('repository') or {}
                if not repo_node.get('nameWithOwner') or repo_node.get('isPrivate'):
                    continue
                labels = [{'name': l.get('name', '')} for l in ((pr_node.get('labels') or {}).get('nodes') or []) if l]
                synthetic_pr = {
                    'number': pr_node.get('number'),
                    'title': pr_node.get('title'),
                    'body': pr_node.get('body') or '',
                    'html_url': pr_node.get('url', ''),
                    'state': 'closed' if pr_node.get('merged') else (pr_node.get('state') or 'open').lower(),
                    'merged': bool(pr_node.get('merged')),
                    'merged_at': pr_node.get('mergedAt'),
                    'created_at': pr_node.get('createdAt'),
                    'closed_at': pr_node.get('closedAt'),
                    'changed_files': pr_node.get('changedFiles', 0),
                    'additions': pr_node.get('additions', 0),
                    'deletions': pr_node.get('deletions', 0),
                    'labels': labels,
                    'user': {
                        'id': identity.github_user_id,
                        'login': identity.username,
                        'type': identity.account_type,
                    },
                }
                action = 'closed' if synthetic_pr['merged'] else 'opened'
                process_pull_request_event(
                    action=action,
                    pr=synthetic_pr,
                    repo_payload=_graphql_repo_payload(repo_node),
                    source='graphql_sync',
                )
                synced_prs += 1

            page_info = pr_conn.get('pageInfo') or {}
            if not page_info.get('hasNextPage') or not page_info.get('endCursor'):
                break
            pr_cursor = page_info['endCursor']

        # 2. REST paginated public PR & issue search (supports conditional ETag)
        max_pages = 3 if backfill else 1
        etag_used = '' if backfill else identity.sync_etag
        for page in range(1, max_pages + 1):
            resp = requests.get(
                GITHUB_REST_SEARCH_ISSUES,
                headers=_github_headers(token, etag=etag_used if page == 1 else ''),
                params={
                    'q': f'author:{identity.username} is:public',
                    'sort': 'updated',
                    'order': 'desc',
                    'per_page': 30,
                    'page': page,
                },
                timeout=20,
            )
            if resp.status_code == 304:
                break
            if resp.status_code != 200:
                _handle_rate_limit(resp)
                break
            if page == 1 and resp.headers.get('ETag'):
                identity.sync_etag = resp.headers['ETag']

            items = resp.json().get('items') or []
            if not items:
                break

            for item in items:
                repo_url = item.get('repository_url', '')
                full_name = repo_url.split('/repos/')[-1] if '/repos/' in repo_url else ''
                if not full_name:
                    continue
                synthetic_repo = _get_cached_repo_meta(full_name, token)
                if not synthetic_repo:
                    # Private repository skipped
                    continue

                if 'pull_request' in item:
                    pr_info = item.get('pull_request') or {}
                    merged = bool(pr_info.get('merged_at'))
                    synthetic_pr = {
                        'number': item.get('number'),
                        'title': item.get('title'),
                        'body': item.get('body') or '',
                        'html_url': item.get('html_url', ''),
                        'state': item.get('state', 'open'),
                        'merged': merged,
                        'merged_at': pr_info.get('merged_at'),
                        'created_at': item.get('created_at'),
                        'closed_at': item.get('closed_at'),
                        'labels': item.get('labels', []),
                        'user': {
                            'id': identity.github_user_id,
                            'login': identity.username,
                            'type': identity.account_type,
                        },
                    }
                    process_pull_request_event(
                        action='closed' if item.get('state') == 'closed' else 'opened',
                        pr=synthetic_pr,
                        repo_payload=synthetic_repo,
                        source='oauth_sync',
                    )
                    synced_prs += 1
                else:
                    process_issue_event(
                        action='closed' if item.get('state') == 'closed' else 'opened',
                        issue={
                            **item,
                            'user': {
                                'id': identity.github_user_id,
                                'login': identity.username,
                                'type': identity.account_type,
                            },
                        },
                        repo_payload=synthetic_repo,
                        source='oauth_sync',
                    )
                    synced_issues += 1

        identity.last_synced_at = timezone.now()
        identity.sync_status = 'ok'
        identity.save(update_fields=['last_synced_at', 'sync_etag', 'sync_status'])
        return {
            'status': 'ok',
            'synced_prs': synced_prs,
            'synced_reviews': synced_reviews,
            'synced_issues': synced_issues,
            'graphql': graphql_summary,
        }
    except Exception as exc:
        logger.exception('GitHub sync failed for %s', identity.username)
        identity.sync_status = 'error'
        identity.save(update_fields=['sync_status'])
        return {'status': 'error', 'detail': str(exc)}
