# 📡 RepoRadar

**RepoRadar** is an AI-powered open-source repository analyzer and contributor assistant. Designed to bridge the gap between complex open-source codebases and contributors, it helps developers discover active repositories, get matched with suitable issues, understand bugs through structured AI learning guides, and track their open-source contributions.

---

## ✨ Core Features

1. **Intelligent Repository Discovery, Scoring & Semantic Search**
   - Automatically crawls GitHub across categories via a GitHub App installation token (`Metadata: read`, `Contents: read`, `Issues: read`).
   - Computes a weighted **Final AI Score** (`AnalyticsService`) from four core metrics:
     - *Activity Score* (40%): Recency of commits and open issue activity.
     - *Documentation Score* (26.7%): NLP analysis of repository README quality.
     - *Popularity Score* (20%): Logarithmic calculation of stars and forks.
     - *Maintenance Score* (13.3%): Ratio of open issues to stars.
   - Also computes a *Beginner Score* from "Good First Issues" count and supports semantic repository search (`gemini-embedding-001` cosine similarity) with SQL keyword search fallback.
2. **Personalized Issue Matching ("For You")**
   - Matches open issues to a user's `UserProfile` (`skills`, `interests_text`, and skill `level`) using profile/issue embeddings, lexical skill overlap, difficulty fit, repository maintenance score, and recency.
   - Incorporates explicit user feedback (`not_relevant`) to down-rank semantically similar issues.
3. **AI Issue Summaries (Gemini)**
   - Distills long GitHub issue threads into concise plain-text summaries (defaulting to `gemini-3.5-flash-lite`) cached for 30 days.
4. **🎓 "Learn with Bugs" Guides (Groq)**
   - **Structured Web Guides**: Generates interactive JSON learning guides (`GET /api/issues/{id}/structured-guide/`) featuring plain-English bug explanations, core engineering concepts with analogies, search hints, step-by-step hints/code snippets, verification steps, common pitfalls, and PR checklists, rendered with syntax highlighting and Mermaid diagrams.
   - **Markdown Guides**: Generates step-by-step Markdown tutorials for open issues and resolved-issue walkthroughs (including merged code context) used in email notifications and legacy views.
5. **Interactive AI Mentor Chat**
   - Per-issue beginner mentor chat drawer (`POST /api/chat/start/`, `POST /api/chat/{session_id}/message/`) powered by Groq with a configurable per-user daily budget (`AI_CHAT_REQUESTS_PER_DAY`, default `20`).
6. **Saved Issues & Contribution Tracker**
   - Bookmark issues, manage issue statuses (`saved`, `in_progress`, etc.), log contribution progress and notes, and submit guide helpfulness feedback.
7. **Maintainer Portal**
   - Allows maintainers to claim repositories, view repository engagement stats (watchers, saved issues, contributions, guide feedback), and customize issue learning guides.
8. **Automated HTML Email Notifications**
   - Users can star/watch repositories to receive formatted HTML email notifications containing AI summaries and learning guides when new issues arrive.
9. **Continuous Background Synchronization**
   - Uses **Celery**, **Celery Beat**, and **Redis** to crawl repositories daily (`crawler.run_all_categories` at `13:15` `Asia/Kolkata`), sync connected GitHub developer activity every 30 minutes (`reputation.sync_all_connected_identities`), reconcile unverified webhook PRs hourly (`reputation.reconcile_pending_contributions`), and refresh rolling reputation windows and leaderboard snapshots daily (`reputation.refresh_all_reputations_and_snapshots`).
11. **🐱 Radar — Interactive AI Octocat Companion**
   - Floating, draggable GitHub Octocat virtual pet (`apps/companion` + `RadarWidget`) with 12 animated expressions extracted from the Octocat sprite sheet (`idle`, `happy`, `excited`, `thinking`, `curious`, `sleeping`, `eating`, `walking`, `running`, `celebrating`, `sad`, `love`).
   - Reacts in real time via a centralized event bus (`radarEvents.js`) when users visit, sign in, search repositories, explore good first issues, open/save repositories, or start/complete contributions, and naps during inactivity.
   - Grounded, context-aware AI coding assistant powered by Groq + live `Repository`/`Issue` database queries (`/api/companion/chat/`) with persistent memory, personalization toggle, history clearing, pet XP/levels, and achievement badges.
   - Connect a GitHub account through OAuth (`read:user`), anchored to GitHub's immutable numeric user ID rather than a mutable username, with Fernet-encrypted token storage and one-click disconnect/revocation.
   - Accepts signed GitHub App webhooks (`pull_request`, `pull_request_review`, `pull_request_review_comment`, `issues`, `issue_comment`, `push`, `release`, `installation`, `installation_repositories`), stores unique delivery IDs, validates merged PR state through GitHub before awarding points, and processes deliveries asynchronously with retries and dead-letter audit logging.
   - Supplements installed repositories with paginated GitHub GraphQL and REST public contribution sync (strictly skipping private repositories).
   - Tracks verified pull requests, code reviews, issues, documentation work, and releases through a configurable scoring engine (`Base Points × (0.8 + 0.1×S + 0.1×C)`) with anti-abuse protections (bot filtering, self-review blocking, revert detection, daily burst limits).
   - Maintains an immutable-style `ContributionScore` ledger for awards, reversals, and audited administrative adjustments; totals, 8 developer levels (`Explorer` through `Legend`), 8 configurable achievement badges, and Redis-cached leaderboards are rebuildable from it.
   - Provides a Developer Reputation Dashboard (`/reputation`), interactive Global/Monthly/90-Day/Language/Topic Leaderboards (`/leaderboard`) with rank-movement deltas, Public Developer Portfolios (`/developers/{username}`), 8-week activity heatmaps, filterable contribution histories, and in-app reputation notifications.

---

## 🏗️ Architecture & Tech Stack

### Frontend
- **React 19** with **Vite 8** and **React Router 7** (`HashRouter`).
- **React Markdown** + **remark-gfm**, **react-syntax-highlighter**, and **Mermaid** for rendering guides and diagrams.
- Custom frosted/liquid-glass UI (`AppNav`, `AuthPanel`, `ChatDrawer`, `IssueDrawer`, `LearnWithBugsGuide`, `MatchCard`, `GlassSelect`).

### Backend
- **Django 6.0** (`6.0.5`) + **Django REST Framework**.
- **PostgreSQL** (`postgres:15-alpine` in Docker Compose; SQLite fallback for local development when `DATABASE_URL` is unset).
- **JWT Authentication** (`djangorestframework-simplejwt`) with rotating and blacklisted refresh tokens.

### AI & Asynchronous Processing
- **Celery 5.6** + **django-celery-beat** + **Redis 7** (`django-redis` cache + Celery broker/result backend).
- **Google Gen AI SDK (`google-genai`)**: Semantic embeddings (`gemini-embedding-001`) and issue summaries (`gemini-3.5-flash-lite`).
- **Groq SDK**: Educational Markdown guides, structured JSON guides, and mentor chat (`openai/gpt-oss-120b` by default).

### Infrastructure & CI/CD
- **Docker & Docker Compose**: Multi-container setup (`db`, `redis`, `web` with Gunicorn, `worker`, `beat`, `caddy`).
- **Caddy 2**: Reverse proxy with automatic HTTPS and static file serving (`Caddyfile`).
- **AWS Amplify**: Frontend build and CDN hosting (`amplify.yml`).
- **Terraform & GitHub Actions**: AWS EC2, security group, and Elastic IP provisioning (`terraform/`), CI checks (`.github/workflows/ci.yml`), and automated EC2 backend deployment (`.github/workflows/deploy-backend.yml`).

---

## 📂 Project Structure

```text
RepoRadar/
├── apps/
│   ├── analytics/          # AI scoring, NLP README quality, Gemini/Groq summarizer & guides, Celery tasks
│   ├── crawler/            # GitHub App auth, GitHub crawler service, Celery tasks, trigger endpoint
│   ├── reputation/         # GitHub identities/installations, webhook pipeline, ledger, rankings, APIs, tasks
│   └── repositories/       # Models, matching engine, rate limits, notifications, DRF views & serializers
├── config/                 # Django settings (settings.py, settings_prod.py), Celery app, URLs, WSGI/ASGI
├── docs/                   # Developer reputation, GitHub API compliance, and email deliverability guides
├── frontend/               # React + Vite SPA
│   ├── src/
│   │   ├── api.js          # Fetch client with automatic JWT token refresh
│   │   ├── components/     # AppShell, AuthPanel, ChatDrawer, IssueDrawer, LearnWithBugsGuide, MatchCard, etc.
│   │   ├── contexts/       # AuthContext and state helpers
│   │   └── pages/          # Dashboard, Discover, ForYou, Reputation, RepoDetail, Maintainer, SettingsPage, etc.
│   ├── tests/              # Frontend automated tests (`node --test`)
│   ├── vite.config.js
│   └── package.json
├── templates/              # Django templates (index.html, repo_detail.html, privacy.html, terms.html)
├── terraform/              # AWS EC2, Elastic IP, and security group modules
├── .github/workflows/      # CI checks, pylint, and EC2 backend deploy workflow
├── Caddyfile               # Caddy reverse proxy configuration
├── amplify.yml             # AWS Amplify frontend build specification
├── docker-compose.yml      # Multi-container orchestration (db, redis, web, worker, beat, caddy)
├── Dockerfile              # Backend Python 3.12 container definition
├── gunicorn.conf.py        # Gunicorn configuration
├── requirements.txt        # Python dependencies
└── trigger_crawler.py      # Manual CLI script to run the GitHub crawler
```

---

## ⚙️ Environment Variables

Copy `.env.example` to `.env` in the root directory and configure the required values:

| Variable | Description | Default / Required |
|----------|-------------|--------------------|
| `DJANGO_SECRET_KEY` | Secret key for Django cryptographic signing | Required |
| `DATABASE_URL` | PostgreSQL connection string | Optional locally (defaults to SQLite; set in Docker Compose) |
| `REDIS_URL` | Redis broker and cache URL | `redis://localhost:6379/0` (Required for Celery & caching) |
| `GITHUB_APP_ID` | GitHub App ID | Required for authenticated GitHub crawls |
| `GITHUB_APP_INSTALLATION_ID` | Installation ID for the target org/account | Required for authenticated GitHub crawls |
| `GITHUB_APP_PRIVATE_KEY` | GitHub App PEM private key (supports literal `\n`) | Required for authenticated GitHub crawls |
| `GITHUB_APP_SLUG` | Public GitHub App slug for installation URLs | `reporadar` |
| `GITHUB_WEBHOOK_SECRET` | Secret used to verify GitHub `X-Hub-Signature-256` webhook signatures | Required for developer reputation webhooks |
| `GITHUB_OAUTH_CLIENT_ID` | GitHub OAuth App client ID | Required to connect developer accounts |
| `GITHUB_OAUTH_CLIENT_SECRET` | GitHub OAuth App client secret | Required to connect developer accounts |
| `GITHUB_OAUTH_REDIRECT_URI` | Backend callback URI, e.g. `https://api.example.com/api/github/callback/` | Required for OAuth |
| `GITHUB_OAUTH_SUCCESS_URL` | Frontend URL used after successful server-side OAuth exchange | `/#/reputation?github=connected` |
| `REPUTATION_SCORING_RULE_VERSION` | Version written into new score ledger entries | `v1.0` |
| `REPUTATION_LEADERBOARD_CACHE_TTL` | Leaderboard cache TTL in seconds | `300` |
| `GEMINI_API_KEY` | Google Gemini API key for summaries and embeddings | Required for Gemini features |
| `GEMINI_MODEL` | Gemini model ID for issue summaries | `gemini-3.5-flash-lite` |
| `GEMINI_EMBEDDING_MODEL` | Gemini model ID for vector embeddings | `gemini-embedding-001` |
| `GROQ_API_KEY` | Groq API key for learning guides and mentor chat | Required for Groq features |
| `GROQ_MODEL` | Groq model ID | `openai/gpt-oss-120b` |
| `AI_CHAT_REQUESTS_PER_DAY` | Per-user daily AI mentor chat request budget | `20` |
| `AI_CACHE_TIMEOUT` | AI response cache TTL in seconds | `2592000` (30 days) |
| `EMAIL_HOST` | SMTP host (e.g., `smtp.resend.com`) | `localhost` (`smtp.resend.com` in prod) |
| `EMAIL_PORT` | SMTP port | `587` |
| `EMAIL_HOST_USER` | SMTP username | Required for production mail |
| `EMAIL_HOST_PASSWORD` | SMTP password / API key | Required for production mail |
| `DEFAULT_FROM_EMAIL` | Sender address for notification emails | `noreply@reporadar.local` |
| `SENTRY_DSN` | Sentry error-monitoring DSN | Optional |
| `SENTRY_TRACES_SAMPLE_RATE` | Sentry performance trace sample rate | `0.05` |
| `CRAWLER_SECRET_TOKEN` | Shared token for `GET /api/crawler/trigger/?token=...` | Optional (required to use trigger endpoint) |
| `VITE_API_URL` | Backend API base URL injected into the frontend build | Required for production frontend (`amplify.yml`) |

Use [`.env.example`](.env.example) as the configuration template. GitHub App installation tokens are minted at runtime and expire after one hour; no personal access token is read or stored. Create the GitHub App with least-privilege **Metadata: read**, **Contents: read**, and **Issues: read** permissions, and install it only on repositories RepoRadar should crawl.

---

## 🛡️ Operations & Compliance

- Summaries and learning guides are generated once per unique request and cached in Redis for 30 days (`AI_CACHE_TIMEOUT`); AI model IDs and temperatures are environment-configurable.
- Error events are sent to Sentry only when `SENTRY_DSN` is configured (`send_default_pii=False`); logs are written to stdout.
- Review [GitHub API compliance](docs/github-api-compliance.md), the public [privacy policy](templates/privacy.html) (`/privacy/`), and [terms](templates/terms.html) (`/terms/`) before launch.
- Configure SPF, DKIM, and DMARC before enabling production mail; see the [deliverability checklist](docs/email-deliverability.md).
- See [Developer Reputation](docs/developer-reputation.md) for GitHub App event subscriptions, OAuth callback setup, reputation architecture, and deployment notes.

---

## 🚀 Local Development & Testing

### Option A: Local Python + Vite (Recommended for active UI/API development)

1. **Backend setup:**
   ```bash
   python -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   python manage.py migrate
   python manage.py runserver
   ```
   *(Optional)* Run Celery worker and beat in separate terminals (requires Redis):
   ```bash
   celery -A config worker --loglevel=info --pool=solo
   celery -A config beat --loglevel=info
   ```

2. **Frontend setup** (Vite proxies `/api` requests to `http://localhost:8000`):
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Access the application at **`http://localhost:5173`**.

### Option B: Full Stack with Docker Compose

`docker-compose.yml` runs `db` (PostgreSQL 15), `redis` (Redis 7), `web` (Gunicorn with `config.settings_prod`), `worker`, `beat`, and `caddy` (ports `80` and `443`).

```bash
docker compose up --build -d
docker compose exec web python manage.py migrate
```

### Running Tests & Checks

- **Backend checks & tests:**
  ```bash
  python manage.py check
  python manage.py test
  ```
- **Frontend tests, lint & production build:**
  ```bash
  cd frontend
  npm test
  npm run lint
  npm run build
  ```

---

## 📡 Key API Endpoints

### Health & Legal
- `GET /healthz/` — Service health check
- `GET /privacy/` & `GET /terms/` — Privacy policy and terms pages

### Authentication
- `POST /api/auth/register/` — Register a new user
- `POST /api/auth/login/` — Authenticate and receive JWT access/refresh pair
- `POST /api/auth/token/refresh/` — Refresh JWT access token
- `POST /api/auth/logout/` — Blacklist refresh token and sign out
- `GET /api/auth/me/` — Retrieve current authenticated user status

### Repositories
- `GET /api/repos/` — List repositories
- `GET /api/repos/top/` — Top repositories ordered by `final_score`
- `GET /api/repos/recommendations/` — Semantic/keyword search & language filter (`?query=&language=&limit=`)
- `GET /api/repos/{id}/` — Repository details, scores, and issues
- `GET /api/repos/{id}/recent_issues/` — Open issues created in the last 5 days
- `POST /api/repos/{id}/star/` & `POST /api/repos/{id}/unstar/` — Toggle email watch notifications
- `POST /api/repos/{id}/save_issue/` & `POST /api/repos/{id}/unsave_issue/` — Save or unsave a repository issue

### Profile, Matching & Contribution Tracking
- `GET/PUT/PATCH /api/profile/` — Manage contributor skills, interests, and experience level (re-embeds profile asynchronously)
- `GET /api/matches/` (alias: `/api/matches/issues/`) — Personalized open issue matches
- `GET/POST /api/saved-issues/` & `PATCH/DELETE /api/saved-issues/{saved_id}/` — Manage saved issues and status
- `GET/POST /api/contributions/` & `PATCH /api/contributions/{contribution_id}/` — Track active contributions and notes

### AI Guides, Feedback & Mentor Chat
- `GET /api/issues/{issue_id}/structured-guide/` — Generate/fetch structured "Learn with Bugs" guide JSON
- `POST /api/issues/{issue_id}/feedback/` — Submit boolean helpfulness feedback for a guide
- `POST /api/issues/{issue_id}/feedback-kind/` — Submit issue match feedback (e.g. `not_relevant`)
- `POST /api/chat/start/` — Start an AI mentor chat session for an issue
- `POST /api/chat/{session_id}/message/` — Send a message in an active mentor chat session

### Maintainer Portal
- `POST /api/maintainer/claim/` — Submit a repository maintainer claim
- `GET /api/maintainer/repositories/` — List claimed repositories and their issues
- `GET /api/maintainer/repositories/{repo_id}/stats/` — View watcher, saved issue, contribution, and guide feedback stats
- `PATCH /api/maintainer/issues/{issue_id}/guide/` — Override/update the learning guide for an issue

### Developer Reputation & GitHub Integration
- `POST /api/github/connect/` — Start OAuth authorization, exchange an OAuth code, or disconnect/revoke with `{"disconnect": true}`
- `GET /api/github/callback/` — GitHub OAuth callback; exchanges code server-side and redirects to the frontend
- `GET /api/github/profile/` — Connected GitHub identity and reputation state for the authenticated user
- `GET /api/github/app/` — Public GitHub App installation URL and active installation count
- `POST /api/github/sync/` — Queue public contribution synchronization (`{"backfill": true|false}`) for the authenticated user
- `POST /api/github/webhook/` — GitHub App webhook receiver; validates raw HMAC signature and returns `202` promptly
- `GET /api/developers/me/reputation/` — Authenticated developer reputation dashboard data
- `GET /api/developers/me/notifications/` & `POST /api/developers/me/notifications/mark-read/` — Reputation notifications feed and read-state management
- `GET /api/developers/{username}/` — Public developer profile, level progress, ranks, and badge catalog
- `GET /api/developers/{username}/contributions/`, `/badges/`, `/activity/` — Filterable/paginated public contributions, badge progress, and daily activity series
- `GET /api/leaderboard/filters/` — Supported languages and active topics for leaderboard filtering
- `GET /api/leaderboard/global/`, `/monthly/`, `/90-days/` — Lifetime and time-window leaderboards (supports `?search=`, `?sort=score|contributions|level`, `?language=`, `?topic=`)
- `GET /api/leaderboard/languages/{language}/`, `/topics/{topic}/` — Technology/topic leaderboards
- `POST /api/reputation/admin/contributions/{contribution_id}/review/` — Staff-only (`IsAdminUser`) moderation endpoint (`approve`, `reverse`, `reject`) with audit logging

#### GitHub App setup for reputation

Create a separate or expanded RepoRadar GitHub App and subscribe it to: **Pull requests**, **Pull request reviews**, **Pull request review comments**, **Issues**, **Issue comments**, **Push**, **Release**, **Installation**, and **Installation repositories**. Set the webhook URL to `https://<api-host>/api/github/webhook/`, configure `GITHUB_WEBHOOK_SECRET`, and grant only read permissions required to validate installed repositories. Configure the OAuth App callback as `https://<api-host>/api/github/callback/`.

Webhook deliveries are deduplicated by `X-GitHub-Delivery`. A delivery alone never proves a merged contribution: RepoRadar validates PR state using the installed GitHub App before verified reputation is awarded. Public OAuth synchronization supplements installed repositories, but never attempts to read private activity without permission.

### Background Tasks & Crawler
- `GET /api/crawler/trigger/?token=<CRAWLER_SECRET_TOKEN>` — Queue `run_all_categories_task` asynchronously
- Manual local crawl:
  ```bash
  python trigger_crawler.py
  # or inside Docker:
  docker compose exec web python trigger_crawler.py
  ```

---

## 📜 License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
