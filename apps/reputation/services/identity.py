from apps.reputation.models import DeveloperReputation, GitHubIdentity

KNOWN_BOT_LOGINS = {
    'dependabot',
    'dependabot[bot]',
    'renovate',
    'renovate[bot]',
    'github-actions',
    'github-actions[bot]',
    'codecov',
    'codecov[bot]',
    'mergify[bot]',
    'snyk-bot',
}


def detect_bot_account(username: str = '', account_type: str = 'User') -> bool:
    login = (username or '').strip().lower()
    if account_type == 'Bot':
        return True
    if login.endswith('[bot]') or login in KNOWN_BOT_LOGINS:
        return True
    return False


def resolve_or_create_github_identity(
    *,
    github_user_id: int,
    username: str,
    display_name: str = '',
    avatar_url: str = '',
    profile_url: str = '',
    bio: str = '',
    company: str = '',
    location: str = '',
    blog: str = '',
    public_repos: int = 0,
    followers: int = 0,
    account_type: str = 'User',
) -> GitHubIdentity:
    """Resolve developer identity strictly by immutable GitHub numeric ID."""
    is_bot = detect_bot_account(username=username, account_type=account_type)
    defaults = {
        'username': username,
        'account_type': account_type or 'User',
        'is_bot': is_bot,
    }
    if display_name:
        defaults['display_name'] = display_name[:255]
    if avatar_url:
        defaults['avatar_url'] = avatar_url
    if profile_url:
        defaults['profile_url'] = profile_url
    elif username:
        defaults['profile_url'] = f'https://github.com/{username}'
    if bio:
        defaults['bio'] = bio
    if company:
        defaults['company'] = company[:255]
    if location:
        defaults['location'] = location[:255]
    if blog:
        defaults['blog'] = blog
    if public_repos:
        defaults['public_repos'] = public_repos
    if followers:
        defaults['followers'] = followers

    identity, _ = GitHubIdentity.objects.update_or_create(
        github_user_id=int(github_user_id),
        defaults=defaults,
    )
    DeveloperReputation.objects.get_or_create(identity=identity)
    return identity
