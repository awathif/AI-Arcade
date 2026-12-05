# Architecture

## System map

```text
Browser
  │ same-origin HttpOnly cookie; page never calls a game service directly
  ▼
Nuxt 4 (picker, auth screens, three game screens, same-origin /api proxy)
  │ cookie + allowlisted method/path; no model key in client config
  ▼
FastAPI gateway (JWT/account validation, Argon2, limits, result recording)
  ├── PostgreSQL (accounts, revocations, reset-token hashes, results)
  ├── Redis (shared request counters in developer Compose)
  ├── Mailpit SMTP (local forgot-password email)
  ├── LangChain + LangGraph service :8301 (Midnight Mansion)
  ├── CrewAI service :8302 (Fridge Wars)
  └── Google ADK service :8303 (Quiz Showdown)
         └── configured cloud model API, via server-only .env

Caddy 2.11.9+ (optional local TLS): arcade.localhost → Nuxt
```

## One click, request and response

1. The browser submits a same-origin request to Nuxt `/api/...`. The browser sends the HttpOnly cookie automatically. Nuxt's catch-all route only forwards documented auth, leaderboard and game paths; it forwards the session cookie. The gateway creates a request ID and Nuxt relays it in the response.
2. The FastAPI gateway reads and verifies the HS256 JWT, expiry, `jti` revocation and token version, loads the player, then applies Redis limits. A signed-out player receives 401 before game code runs.
3. For a game action the gateway forwards to the service's internal URL with `X-Internal-Secret`, the internal owner ID in `X-Player-Id`, the public ID in `X-Player-Game-ID`, and `X-Request-ID`. The game service rejects calls without the shared secret. Game processes are not published on the host ports in Compose.
4. The service validates the input, applies code-owned rules, calls its game framework/provider if needed, then returns only player-safe game state. Killer/weapon, quiz answer keys, credentials and token hashes are never in browser responses.
5. When a service returns a finished result, the gateway records it with an idempotent game reference. The browser has no score-submission route. Leaderboard queries aggregate only that game's results and omit email.
6. Nuxt returns the public data to the browser with `Cache-Control: no-store`. The HttpOnly cookie is not readable by client JavaScript.

## Failure path

- Missing/invalid session: gateway returns 401; Nuxt global route middleware sends the visitor to `/login`.
- Rate limit: gateway returns 429 and `Retry-After`; the UI displays a seconds-to-retry message.
- Game unavailable or slow: gateway returns a safe 503/504 message; it does not return an exception stack.
- Model error: each game must leave durable state unchanged or mark its background job failed; the user may retry without a served dish or changed score.

## Endpoints

| Area | Endpoint | Purpose |
|---|---|---|
| Health | `GET /api/health` | Gateway health and service map |
| Accounts | `POST /api/auth/register`, `/login`, `/logout`, `/logout-everywhere`, `/forgot`, `/reset`, `/refresh`, `/change-password`, `/change-username`; `DELETE /api/auth/account` | Account and session lifecycle |
| Profile | `GET /api/me` | Current public player profile |
| Games | `/api/games/mystery/...`, `/api/games/kitchen/...`, `/api/games/quiz/...` | Allowlisted, authenticated game calls |
| Boards | `GET /api/leaderboard/{mystery|kitchen|quiz}` | Separate top-ten board and requesting player's rank |
| Internal | `POST /internal/results/{game}` | Game-service-only idempotent result recording |

The canonical request shapes are in `arcade.json`. Game service endpoint shapes are listed in each service README and tested at the service boundary.

## Framework choices

- **Midnight Mansion / LangGraph**: a persistent case is naturally represented as typed state plus action nodes and routing; LangGraph's checkpoint/interrupt model supports pause-before-accusation and resume.
- **Fridge Wars / CrewAI**: named jobs (pantry inspector, chef, nutritionist, critic) and a retrying sequential workflow map to agent/task/flow concepts; allergy checks and serve/refuse routing remain ordinary Python.
- **Quiz Showdown / Google ADK**: question-writing and parallel contestant/panel agents use a workflow fan-out/join; a separate writer session and server-only key keep scoring independent from agent output.

## Local data and secrets

The developer Compose deployment uses PostgreSQL and Redis. Each game has its own Python dependency file and virtual environment or container. `.env` is ignored; `.env.example` contains setting names only. Do not use `.env` in a browser bundle or commit an actual key.
