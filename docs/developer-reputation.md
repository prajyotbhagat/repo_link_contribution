# Developer Reputation, Contribution Tracking & Ranking System

RepoRadar tracks open-source contributions automatically via signed GitHub App webhooks and scheduled GitHub GraphQL/REST synchronization. Developer identities are anchored strictly on immutable GitHub numeric user IDs (`GitHubIdentity.github_user_id`), and all XP changes flow through an append-only `ContributionScore` ledger.

## 1. Architecture Overview

- **Identity & Privacy (`apps/reputation/services/identity.py`, `github_oauth.py`, `crypto.py`)**:
  - `GitHubIdentity` anchors every developer on immutable `github_user_id`. Usernames/display names are mutable metadata only; accounts are never auto-merged by username or email.
  - Provisional contributor profiles (`user=None`) are created when webhooks or sync observe activity; connecting GitHub via OAuth (`read:user`) links the RepoRadar user to the existing `github_user_id` and preserves history.
  - OAuth access tokens are encrypted at rest with Fernet (`crypto.py`) and never serialized to API responses.
  - Private repositories (`isPrivate: true` in GraphQL or `private: true` in REST) are never imported or exposed.
- **Ingestion (`webhook_processor.py`, `github_sync.py`)**:
  - **GitHub App Webhooks (`POST /api/github/webhook/`)**: Verifies raw `X-Hub-Signature-256` with `GITHUB_WEBHOOK_SECRET`, enforces unique `X-GitHub-Delivery` via `WebhookEvent.delivery_id`, returns HTTP `202`, and dispatches async Celery processing.
  - **Complementary GraphQL + REST Sync (`github_sync.py`)**: Discovers public PRs, code reviews, and issues outside installed repositories with pagination, ETag conditional requests, cached public repo metadata, and rate-limit handling.
- **Verification & Anti-Abuse (`verification.py`)**:
  - Supports `pull_request`, `pull_request_review`, `pull_request_review_comment`, `issues`, `issue_comment`, `push`, `release`, `installation`, and `installation_repositories`.
  - Webhook-reported PR merges remain `under_review` until confirmed against the live GitHub API (`_fetch_pr_validation_context` / `reconcile_pending_contributions`).
  - Protects against bot accounts, self-reviews, trivial/empty PRs, daily review/issue burst farming, dismissed reviews, reopened/not-planned issues, reverted PRs, and duplicate PR/push commit counting.
- **Scoring & Ledger (`scoring.py`, `levels.py`, `badges.py`)**:
  - Formula: `Final Points = Base Points × (0.8 + 0.1 × S + 0.1 × C)` where `S ∈ [0, 2]` (repository significance) and `C ∈ [0, 2]` (contribution complexity).
  - `ContributionScore` rows are immutable once written (`save()` rejects updates to existing rows). `DeveloperReputation` totals are always rebuildable from the ledger.
  - Automatically computes 8 developer levels (`Explorer` 0–99 through `Legend` 10000+) and evaluates 8 configurable achievement badges.
- **Rankings & Caching (`ranking.py`, `cache.py`)**:
  - Global, Monthly, 90-Day, Language-specific, and Topic-specific leaderboards.
  - Tie-breakers: `score` → `verified_contributions_count` → `distinct_repositories_count` → `last_verified_contribution_at`.
  - Redis caches paginated leaderboard responses using versioned cache keys invalidated on score rebuilds (`invalidate_leaderboard_cache`).

## 2. Database Models (`apps/reputation/models.py`)

1. `GitHubIdentity` — Immutable `github_user_id`, optional `OneToOneField` to `User`, profile metadata, `is_bot`, encrypted OAuth token, sync state.
2. `GitHubInstallation` — GitHub App `installation_id`, account metadata, M2M `installed_repositories`, `is_active`.
3. `WebhookEvent` — Unique `delivery_id`, `event_type`, `action`, `signature_valid`, raw `payload`, `status`, `retry_count`.
4. `Contribution` — UUID PK, `external_key` unique constraint, `contribution_type`, `verification_status`, `complexity_score`, `repository_significance`, `suspicious_flag`.
5. `ContributionScore` — Append-only ledger (`award`, `reversal`, `adjustment`), `idempotency_key`, `base_points`, `impact_multiplier`, `final_points`, `scoring_rule_version`, `calculation_details`.
6. `DeveloperReputation` — Materialized aggregates (`total_xp`, `monthly_xp`, `rolling_90d_xp`, `level`, `language_xp`, `topic_xp`, counts).
7. `DeveloperBadge` — Unique `(identity, slug)` earned badge records with `criteria_snapshot`.
8. `LeaderboardSnapshot` — Daily/monthly rank snapshots (`scope`, `period_key`, `rank`, `score`) for rank-delta tracking.
9. `ReputationNotification` — In-app alerts for `contribution_verified`, `points_awarded`, `level_up`, `badge_earned`, `rank_change`, `score_reversed`.
10. `AuditLog` — Audit trail for OAuth connect/disconnect, admin score adjustments/reversals, and dead-lettered webhooks.

## 3. GitHub App & OAuth Configuration

### GitHub OAuth App
1. Create an OAuth App in GitHub Developer Settings.
2. Set Authorization callback URL to `https://your-api.example/api/github/callback/`.
3. Set `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, and `GITHUB_OAUTH_SUCCESS_URL` (e.g. `https://your-frontend.example/#/reputation?github=connected`).

### GitHub App & Webhooks
1. Create a GitHub App with `GITHUB_APP_SLUG` (e.g. `reporadar`), `GITHUB_APP_ID`, and `GITHUB_APP_PRIVATE_KEY`.
2. Subscribe to events: Pull requests, Pull request reviews, Pull request review comments, Issues, Issue comments, Push, Release, Installation, and Installation repositories.
3. Grant read-only permissions for Pull requests, Issues, Contents, and Metadata.
4. Set Webhook URL to `https://your-api.example/api/github/webhook/` and configure `GITHUB_WEBHOOK_SECRET`.

### Environment Variables
- `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, `GITHUB_OAUTH_SUCCESS_URL`
- `GITHUB_APP_ID`, `GITHUB_APP_INSTALLATION_ID`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_APP_SLUG`
- `GITHUB_WEBHOOK_SECRET`
- `REPUTATION_SCORING_RULE_VERSION` (default `v1.0`)
- `REPUTATION_LEADERBOARD_CACHE_TTL` (default `300`)
- `DATABASE_URL` (PostgreSQL in production), `REDIS_URL`

## 4. Celery Tasks & Beat Schedule

- `reputation.process_webhook_event` — Async webhook processing with exponential backoff (up to 5 retries) and dead-letter `AuditLog` capture.
- `reputation.sync_identity` — Per-developer GraphQL + REST public contribution sync & backfill.
- `reputation.sync_all_connected_identities` — Scheduled every 30 minutes.
- `reputation.reconcile_pending_contributions` — Scheduled hourly at `:45` to re-validate `under_review` webhook PRs via GitHub API.
- `reputation.refresh_all_reputations_and_snapshots` — Scheduled daily at `00:15` to refresh rolling 30d/90d windows and capture `LeaderboardSnapshot` rows.

## 5. REST API Reference

### GitHub Integration
- `POST /api/github/connect/` — Auth required. Returns `{authorize_url, state, scope}`, exchanges `{code, state}`, or revokes/disconnects with `{disconnect: true}`.
- `GET /api/github/callback/` — OAuth server-side redirect callback.
- `GET /api/github/profile/` — Auth required. Returns connection state and full developer reputation payload.
- `GET /api/github/app/` — Public GitHub App installation URL and active installation count.
- `POST /api/github/sync/` — Auth required. Queues async GraphQL/REST sync (`{backfill: bool}`).
- `POST /api/github/webhook/` — Signed GitHub webhook receiver (`X-Hub-Signature-256`, `X-GitHub-Event`, `X-GitHub-Delivery`).

### Developer Profiles & Notifications
- `GET /api/developers/me/reputation/` — Auth required.
- `GET /api/developers/me/notifications/` — Auth required. Returns `{unread_count, results}`.
- `POST /api/developers/me/notifications/mark-read/` — Auth required. Marks `{ids}` or all notifications read.
- `GET /api/developers/{username}/` — Public developer profile, ranks, level progress, language/topic XP, and badge catalog.
- `GET /api/developers/{username}/contributions/` — Filterable (`status`, `type`, `language`, `sort`) & paginated contribution history.
- `GET /api/developers/{username}/badges/` — Earned badges and full catalog progress.
- `GET /api/developers/{username}/activity/` — Recent verified contributions plus `points_by_day` and `count_by_day` series.

### Leaderboards & Moderation
- `GET /api/leaderboard/filters/` — Supported languages and active topics.
- `GET /api/leaderboard/global/` — Supports `?language=`, `?topic=`, `?search=`, `?sort=score|contributions|level`, `?page=`, `?page_size=`.
- `GET /api/leaderboard/monthly/` — Current calendar month rankings.
- `GET /api/leaderboard/90-days/` — Rolling 90-day rankings.
- `GET /api/leaderboard/languages/{language}/` — Technology-specific leaderboard.
- `GET /api/leaderboard/topics/{topic}/` — Topic-specific leaderboard.
- `POST /api/reputation/admin/contributions/{id}/review/` — Staff-only (`IsAdminUser`) `{action: approve|reverse|reject, reason}`.
