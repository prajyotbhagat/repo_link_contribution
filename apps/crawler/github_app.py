"""GitHub App installation authentication.

Installation tokens are short lived (one hour).  They are deliberately kept in
process only; neither the app private key nor an access token is persisted.
"""
import logging
import os
import time

import jwt
import requests

logger = logging.getLogger(__name__)


class GitHubAppAuth:
    API_VERSION = "2026-03-10"

    def __init__(self, app_id=None, installation_id=None, private_key=None):
        self.app_id = app_id or os.getenv("GITHUB_APP_ID")
        self.installation_id = installation_id or os.getenv("GITHUB_APP_INSTALLATION_ID")
        self.private_key = (private_key or os.getenv("GITHUB_APP_PRIVATE_KEY", "")).replace("\\n", "\n")
        self._token = None
        self._expires_at = 0

    @property
    def configured(self):
        return bool(self.app_id and self.installation_id and self.private_key)

    def _app_jwt(self):
        now = int(time.time())
        return jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": str(self.app_id)},
            self.private_key,
            algorithm="RS256",
        )

    def installation_token(self):
        # Refresh five minutes early to avoid a token expiring mid-crawl.
        if self._token and time.time() < self._expires_at - 300:
            return self._token
        if not self.configured:
            return None
        response = requests.post(
            f"https://api.github.com/app/installations/{self.installation_id}/access_tokens",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._app_jwt()}",
                "X-GitHub-Api-Version": self.API_VERSION,
            },
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
        self._token = payload["token"]
        # Tokens last one hour. This fallback also makes mocked responses simple.
        self._expires_at = time.time() + 3600
        return self._token

    def headers(self):
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": self.API_VERSION,
            "User-Agent": "RepoRadar-GitHub-App",
        }
        token = self.installation_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers
