import logging
import time
import requests
from django.utils import timezone
from apps.reputation.models import GitHubIdentity
from apps.reputation.services.crypto import decrypt_token
from apps.reputation.services.verification import (
    process_issue_event,
    process_pull_request_event,
)

logger = logging.getLogger(__name__)

GITHUB_GRAPHQL_URL = 'https://api.github.com/graphql'
GITHUB_REST_SEARCH_ISSUES = 'https://api.github.com/search/issues'


GRAPHQL_CONTRIB_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      pullRequestContributions(first: 25) {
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
            repository {
              databaseId
              nameWithOwner
              stargazerCount
              forkCount
              primaryLanguage { name }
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


def _handle_rate_limit(resp: requests.Response):
    remaining = resp.headers.get('X-RateLimit-Remaining')
    if resp.status_code in (403, 429) or remaining == '0':
        retry_after = int(resp.headers.get('Retry-After', '5'))
        logger.warning('GitHub API rate limit reached during sync; sleeping %ss', min(retry_after, 10))
        time.sleep(min(retry_after, 10))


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
    synced_issues = 0
    graphql_summary = {}

    try:
        # 1. GitHub GraphQL contribution collection (covers public repos across GitHub)
        gql_resp = requests.post(
            GITHUB_GRAPHQL_URL,
            headers=_github_headers(token),
            json={'query': GRAPHQL_CONTRIB_QUERY, 'variables': {'login': identity.username}},
            timeout=20,
        )
        if gql_resp.status_code == 200:
            gql_data = gql_resp.json().get('data', {}).get('user', {}) or {}
            collection = gql_data.get('contributionsCollection') or {}
            graphql_summary = {
                'total_prs': collection.get('totalPullRequestContributions', 0),
                'total_reviews': collection.get('totalPullRequestReviewContributions', 0),
                'total_issues': collection.get('totalIssueContributions', 0),
            }
            nodes = (collection.get('pullRequestContributions') or {}).get('nodes') or []
            for node in nodes:
                pr_node = node.get('pullRequest') or {}
                repo_node = pr_node.get('repository') or {}
                if not repo_node.get('nameWithOwner'):
                    continue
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
                    'user': {
                        'id': identity.github_user_id,
                        'login': identity.username,
                        'type': identity.account_type,
                    },
                }
                synthetic_repo = {
                    'id': repo_node.get('databaseId') or repo_node.get('nameWithOwner'),
                    'full_name': repo_node.get('nameWithOwner'),
                    'language': (repo_node.get('primaryLanguage') or {}).get('name', ''),
                    'stargazers_count': repo_node.get('stargazerCount', 0),
                    'forks_count': repo_node.get('forkCount', 0),
                }
                action = 'closed' if synthetic_pr['merged'] else 'opened'
                process_pull_request_event(
                    action=action,
                    pr=synthetic_pr,
                    repo_payload=synthetic_repo,
                    source='graphql_sync',
                )
                synced_prs += 1
        else:
            _handle_rate_limit(gql_resp)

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
                synthetic_repo = {'id': full_name, 'full_name': full_name}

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
            'synced_issues': synced_issues,
            'graphql': graphql_summary,
        }
    except Exception as exc:
        logger.exception('GitHub sync failed for %s', identity.username)
        identity.sync_status = 'error'
        identity.save(update_fields=['sync_status'])
        return {'status': 'error', 'detail': str(exc)}
