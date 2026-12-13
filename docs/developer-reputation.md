# Developer Reputation

Reputation is based on immutable GitHub numeric IDs, verified contributions, and append-only score ledger transactions. Usernames are display attributes only.

## Configuration

Set `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, `GITHUB_OAUTH_SUCCESS_URL`, `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`, `REDIS_URL`, and `DATABASE_URL` in the API and worker environments. Set the OAuth callback URL to `https://your-api.example/api/github/callback/`; it exchanges the code server-side, then redirects to the frontend success URL. OAuth requests only `read:user`; tokens are encrypted server-side and never returned to the client.

Create a GitHub App subscribed to Pull requests, Pull request reviews/comments, Issues/comments, Push, Installation, and Installation repositories. Configure `https://your-api.example/api/github/webhook/` and the same webhook secret. Grant only the read permissions needed to validate installed repositories.

Run PostgreSQL in production, then `python manage.py migrate`, `celery -A config worker -l info`, and `celery -A config beat -l info`. Webhooks validate raw `X-Hub-Signature-256`, persist unique delivery IDs, return 202, and process asynchronously. A merge from a webhook is not scored unless GitHub's installation API confirms it.

## API

Integration endpoints: `POST /api/github/connect/`, `GET /api/github/profile/`, `POST /api/github/sync/`, and `POST /api/github/webhook/`. Profiles: `/api/developers/me/reputation/` and `/api/developers/{username}/` with `/contributions/`, `/badges/`, and `/activity/`. Rankings: `/api/leaderboard/global/`, `/monthly/`, `/90-days/`, `/languages/{language}/`, and `/topics/{topic}/`.

Private GitHub activity is never inferred from public OAuth data. Public GraphQL/REST sync supplements installed-repository delivery processing; GitHub API limits and privacy constraints apply.
