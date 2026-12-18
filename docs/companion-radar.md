# Radar — Interactive AI Octocat Companion

**Radar** is RepoRadar's interactive black Octocat virtual pet and context-aware AI coding companion.

## 1. Visual Assets & Sprite Extraction

Transparent sprites are extracted from `GitHub Octocat Pet Sprite Sheet.png` into `frontend/public/radar/`:
- Static expressions: `idle.png`, `happy.png`, `excited.png`, `thinking.png`, `curious.png`, `sleeping.png`, `eating.png`, `celebrating.png`, `sad.png`, `love.png`, `hero.png`, `pet-house.png`.
- Multi-frame sprite strips: `idle-strip.png` (6-frame blink), `walk-strip.png` (7-frame walk), `run-strip.png` (7-frame run).
- Props: `prop-heart.png`, `prop-bowl.png`, `prop-ball.png`, `prop-yarn.png`, `prop-thought.png`, `prop-speech.png`, `prop-zzz.png`.

## 2. Frontend Event Bus & Floating Widget

- **Event System (`frontend/src/utils/radarEvents.js`)**: Centralized pub/sub bus (`emitRadarEvent`, `subscribeRadarEvents`) with 1.2s deduplication. Emits reactions on `visit`, `login`, `search`, `search_gfi`, `repo_open`, `repo_save`, `issue_save`, `contribution_start`, `contribution_complete`, `feed`, and `play`.
- **Sprite Animator (`frontend/src/components/radar/RadarSprite.jsx`)**: Renders all 12 expressions/states with CSS `steps()` frame animations and lazy image loading.
- **Floating Pet Widget (`frontend/src/components/radar/RadarWidget.jsx`)**: Mounted globally in `App.jsx`. Supports dragging across the viewport, speech bubbles, collapse/hide-to-pet-house, inactivity sleep detection (`75s`), grounded clickable repository suggestions, quick actions, chat history clearing, and personalization controls.

## 3. Backend Companion API (`apps/companion`)

- **Models**: `CompanionProfile`, `CompanionMessage`, `CompanionActivityEvent`.
- **Endpoints**:
  - `GET /api/companion/chat/` — Fetch recent conversation history (authenticated users).
  - `POST /api/companion/chat/` — Context-aware Groq AI chat grounded on real `Repository` and `Issue` database records, rate-limited by `AI_CHAT_REQUESTS_PER_DAY` (HTTP `429` when exceeded). Falls back deterministically if `GROQ_API_KEY` is unavailable.
  - `DELETE /api/companion/chat/` — Clear persisted conversation history.
  - `POST /api/companion/event/` — Record deduplicated user activity events and evaluate achievements (`First Repository Discovered`, `First Repository Saved`, `First Issue Found`, `First Pull Request`, `Open Source Explorer`, `Contribution Streak`).
  - `GET / PATCH /api/companion/profile/` — Read/update XP, level, happiness, energy, preferred languages, interests, widget preferences, `personalization_enabled`, or `{reset_memory: true}`.

## 4. Configuration

Uses existing RepoRadar environment variables:
- `GROQ_API_KEY`, `GROQ_MODEL` (default `openai/gpt-oss-120b`)
- `AI_CHAT_REQUESTS_PER_DAY` (default `20`)
- `REDIS_URL` (used by `consume_daily_ai_request` rate-limit counter)
