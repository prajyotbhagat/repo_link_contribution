import logging
from urllib.parse import urlencode
import requests
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from apps.reputation.models import AuditLog, GitHubIdentity
from apps.reputation.services.crypto import decrypt_token, encrypt_token
from apps.reputation.services.identity import resolve_or_create_github_identity

logger = logging.getLogger(__name__)

GITHUB_OAUTH_AUTHORIZE_URL = 'https://github.com/login/oauth/authorize'
GITHUB_OAUTH_TOKEN_URL = 'https://github.com/login/oauth/access_token'
GITHUB_API_USER_URL = 'https://api.github.com/user'


def is_oauth_configured() -> bool:
    return bool(settings.GITHUB_OAUTH_CLIENT_ID and settings.GITHUB_OAUTH_CLIENT_SECRET)


def build_oauth_authorize_url(*, user_id: int, redirect_uri: str = '') -> tuple[str, str]:
    """Generate a signed OAuth state token and GitHub authorize URL (read:user minimum scope)."""
    state = signing.dumps({'uid': user_id}, salt='github-oauth-state')
    params = {
        'client_id': settings.GITHUB_OAUTH_CLIENT_ID,
        'scope': 'read:user',
        'state': state,
    }
    effective_redirect = (redirect_uri or settings.GITHUB_OAUTH_REDIRECT_URI or '').strip()
    if effective_redirect:
        params['redirect_uri'] = effective_redirect
    return f"{GITHUB_OAUTH_AUTHORIZE_URL}?{urlencode(params)}", state


def verify_oauth_state(state: str, max_age: int = 900) -> int | None:
    try:
        payload = signing.loads(state, salt='github-oauth-state', max_age=max_age)
        return int(payload['uid'])
    except Exception:
        return None


def exchange_code_for_token(code: str, redirect_uri: str = '') -> dict:
    payload = {
        'client_id': settings.GITHUB_OAUTH_CLIENT_ID,
        'client_secret': settings.GITHUB_OAUTH_CLIENT_SECRET,
        'code': code,
    }
    effective_redirect = (redirect_uri or settings.GITHUB_OAUTH_REDIRECT_URI or '').strip()
    if effective_redirect:
        payload['redirect_uri'] = effective_redirect

    resp = requests.post(
        GITHUB_OAUTH_TOKEN_URL,
        headers={'Accept': 'application/json'},
        data=payload,
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if 'error' in data or not data.get('access_token'):
        raise ValueError(data.get('error_description') or data.get('error') or 'GitHub OAuth token exchange failed.')
    return data


def fetch_github_user_profile(access_token: str) -> dict:
    resp = requests.get(
        GITHUB_API_USER_URL,
        headers={
            'Accept': 'application/vnd.github+json',
            'Authorization': f'Bearer {access_token}',
            'User-Agent': 'RepoRadar-OAuth',
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


@transaction.atomic
def connect_github_account(*, user, code: str, redirect_uri: str = '') -> GitHubIdentity:
    """Exchange OAuth code, fetch immutable GitHub ID, and link to user safely."""
    token_data = exchange_code_for_token(code, redirect_uri=redirect_uri)
    access_token = token_data['access_token']
    scopes = token_data.get('scope', 'read:user')
    gh_user = fetch_github_user_profile(access_token)

    github_user_id = gh_user.get('id')
    if not github_user_id:
        raise ValueError('GitHub user response did not include an immutable numeric id.')

    # Prevent stealing a GitHub identity already bound to a different RepoRadar account
    existing = GitHubIdentity.objects.filter(github_user_id=github_user_id).first()
    if existing and existing.user_id and existing.user_id != user.id:
        raise PermissionError('This GitHub account is already connected to another RepoRadar user.')

    # If user previously connected a different GitHub ID, unlink old one cleanly before linking new
    previous = GitHubIdentity.objects.filter(user=user).exclude(github_user_id=github_user_id).first()
    if previous:
        previous.user = None
        previous.oauth_access_token_encrypted = ''
        previous.oauth_scopes = ''
        previous.save(update_fields=['user', 'oauth_access_token_encrypted', 'oauth_scopes', 'updated_at'])

    identity = resolve_or_create_github_identity(
        github_user_id=github_user_id,
        username=gh_user.get('login', ''),
        display_name=gh_user.get('name') or '',
        avatar_url=gh_user.get('avatar_url') or '',
        profile_url=gh_user.get('html_url') or '',
        bio=gh_user.get('bio') or '',
        company=gh_user.get('company') or '',
        location=gh_user.get('location') or '',
        blog=gh_user.get('blog') or '',
        public_repos=int(gh_user.get('public_repos') or 0),
        followers=int(gh_user.get('followers') or 0),
        account_type=gh_user.get('type') or 'User',
    )
    identity.user = user
    identity.oauth_access_token_encrypted = encrypt_token(access_token)
    identity.oauth_scopes = scopes
    identity.connected_at = timezone.now()
    identity.is_verified = True
    identity.save()

    AuditLog.objects.create(
        actor=user,
        action='github_oauth_connected',
        target_type='GitHubIdentity',
        target_id=str(identity.id),
        details={'github_user_id': identity.github_user_id, 'username': identity.username},
    )
    return identity


# Kept as a compatibility alias for deployments that imported the original
# proposed service name while the public service name is connect_github_account.
complete_oauth_connection = connect_github_account


@transaction.atomic
def disconnect_github_account(*, user) -> bool:
    identity = GitHubIdentity.objects.filter(user=user).first()
    if not identity:
        return False

    raw_token = decrypt_token(identity.oauth_access_token_encrypted)
    if raw_token and is_oauth_configured():
        try:
            requests.delete(
                f"https://api.github.com/applications/{settings.GITHUB_OAUTH_CLIENT_ID}/token",
                auth=(settings.GITHUB_OAUTH_CLIENT_ID, settings.GITHUB_OAUTH_CLIENT_SECRET),
                headers={'Accept': 'application/vnd.github+json'},
                json={'access_token': raw_token},
                timeout=10,
            )
        except Exception:
            logger.warning('Best-effort GitHub token revocation failed for user %s', user.id, exc_info=True)

    identity.oauth_access_token_encrypted = ''
    identity.oauth_scopes = ''
    identity.user = None
    identity.save(update_fields=['oauth_access_token_encrypted', 'oauth_scopes', 'user', 'updated_at'])

    AuditLog.objects.create(
        actor=user,
        action='github_oauth_disconnected',
        target_type='GitHubIdentity',
        target_id=str(identity.id),
        details={'github_user_id': identity.github_user_id},
    )
    return True
