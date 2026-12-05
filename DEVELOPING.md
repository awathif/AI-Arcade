# Developing AI Arcade

## Prerequisites

- Python 3.11+ (each Python service gets its own `.venv`).
- Node.js current LTS and npm.
- Docker Engine/Desktop with Compose v2.
- A cloud model API key only for real-model runs. `LLM_PROVIDER=fake` is the default and is free/deterministic.

## Set up and run

From the repository root:

```sh
cp .env.example .env
# Generate JWT_SECRET and INTERNAL_SECRET locally (each at least 32 random bytes).
./scripts/setup.sh
./scripts/start.sh
```

Windows PowerShell: `scripts/setup.ps1`, then `scripts/start.ps1`. On first run, Compose builds the app and starts PostgreSQL, Redis, Mailpit, gateway, three game services and Nuxt. Player page: `http://localhost:3100`; Mailpit: `http://localhost:8025`; local HTTPS via Caddy: `https://arcade.localhost`.

To stop: `docker compose down`. To delete local data intentionally: `docker compose down -v`.

For local Python development, activate only the venv for the service being changed:

```sh
# Windows PowerShell example
.\gateway\.venv\Scripts\Activate.ps1
python -m pytest gateway/tests -q
```

Gateway tests use a temporary SQLite file. Compose supplies PostgreSQL and Redis. The Redis-free limiter is only suitable for a single gateway process.

### Windows without Docker

If Docker image builds cannot reach PyPI or npm, use the Python environments and Nuxt build on Windows. From the repository root in PowerShell, run

~~~powershell
.\gateway\.venv\Scripts\python.exe -B scripts/start_local.py
~~~

Open http://127.0.0.1:3100 and keep PowerShell open. Ctrl+C stops the services. The launcher uses .env model settings and a separate SQLite database under .local. It uses in-memory limits and disables password reset mail. You may need to create a new local account. A different port can be selected with --port 3110. Use --fake to test without a key, --check to start, verify health and stop, or --rebuild-web to rebuild after frontend changes.

## Stage 1: Foundations

Use the repository root for these checks. Set `LLM_PROVIDER=fake` in the local
`.env` to keep the game services offline. Fill `JWT_SECRET` and `INTERNAL_SECRET`
with separate locally generated random values. Compose supplies `DATABASE_URL`
from its PostgreSQL configuration. For a standalone gateway, set `DATABASE_URL`
to a local SQLite URL or your database connection string before starting it.

```sh
python -c "from shared.fake_model import fake_reply; print(fake_reply('mystery'))"
python -m unittest shared.test_core -v
git status --short -- .env
```

The first command prints a practice reply, and the last command produces no
output in a Git checkout where the local `.env` is ignored. A gateway started
with an empty required setting exits and names that setting. You can test this
without changing `.env` by starting a fresh PowerShell session, setting
`$env:JWT_SECRET = ' '`, and running
`python -c "import gateway.config"` with a configured `DATABASE_URL`. Use a disposable local
database for any integration test that resets tables.

The recorder holds call metadata in the service process. Practice requests
record zero provider tokens. Live requests use provider-reported counts when
available, and missing counts are stored as null.

## Stage 3 Sessions and rate limits

Use one Redis instance for the gateway and game services. The gateway uses
sliding request windows and sends a Retry-After header with 429 responses.
It uses the socket peer for IP-based rules. The gateway container ignores
forwarded client addresses.

The default daily limits are 300 model actions and 50,000 provider-reported
tokens per player. Set DAILY_MODEL_ACTIONS and DAILY_MODEL_TOKENS in the
environment to change them. Token counts reset at midnight UTC. Practice calls
use zero provider tokens. Requests already in flight can finish, and a call is
charged for the UTC day on which it started.

The memory fallback is for standalone development in a single process. When
Redis is configured, requests that depend on unavailable rate or budget
storage fail with a temporary service error.

## Stage 7 Gateway

Run the gateway regressions from the repository root. They use a temporary SQLite database and need no model key.

```powershell
.\gateway\.venv\Scripts\python.exe -m pytest gateway/tests shared/test_core.py -q
docker compose config --quiet
```

The gateway allows specific methods and paths for each game. The game services use the shared internal-header check and validate game ownership. Nuxt exposes the allowed game, account, and leaderboard routes through the same origin. The gateway uses a 30-second leaderboard cache in standalone mode. With Redis configured, it reads the board from the database so account changes are visible across workers.

For the Caddy demo, start Docker Desktop and run these commands in a fresh PowerShell from the repository root. Keep the application's configured JWT and internal secrets in the local `.env`.

```powershell
$env:LLM_PROVIDER = 'fake'
$env:SECURE_COOKIES = 'true'
$env:SITE_URL = 'https://arcade.localhost'
docker compose up --build
```

Trust the local Caddy CA for your test browser and visit `https://arcade.localhost`. The loopback listener on port 80 redirects that hostname to HTTPS. Check `SECURITY.md` for transport evidence and pending checks.

## Test commands

```sh
./scripts/test.sh
python evals/run.py --model fake
```

Before a PR run each game suite in its own environment and the Nuxt production build (`cd nuxt && npm ci && npm run build`). After changing prompts or model/provider versions, run fake safety evals and the real-model scenarios (with provider token usage enabled), then regenerate the dated report.

## Folder map

```text
shared/                 config helpers, model-call recorder, redacted JSON logs
 gateway/               FastAPI accounts, JWT, Redis limits, proxy, result boards
 mystery/                LangChain/LangGraph detective service and case files
 kitchen/                CrewAI cooking agents and background jobs
 quiz/                   Google ADK workflow and five-round engine
 nuxt/                   Nuxt 4 app, pages, 3D scenes, server API proxy
evals/                   offline cases, graders, date-stamped results
reports/                 generated real cost/latency report (not checked in by default)
deploy/                  local Caddy HTTPS config
```

## Add or change a game

1. Write a failing test for one behavior before production code; verify the failure is the missing behavior.
2. Implement code-owned rules and game state in the game's own service. Keep provider keys in environment configuration only.
3. Add a path to the gateway's fixed allowlist and to the Nuxt server proxy allowlist; never add a public browser-to-service URL.
4. Send the gateway secret/player/request ID headers internally, check ownership on every state read or mutation, and return only public state.
5. Add at least 20 normal/edge/attack eval cases, a harness table row and one adversarial test. Check logs and all responses for secrets.
6. Add the picker/game page/composable and a game-specific leaderboard link; never let the page submit scores.
7. Run service tests, all evals, Nuxt type/build, and `docker compose config` before opening a PR.

## Collaboration rules

Fork and open a pull request, or request collaborator access. Use a feature branch; never push directly to `main`. Run tests and the eval harness before each PR. Never commit `.env`, credentials, local databases, service virtual environments, `node_modules`, log files or private test data. Review your commit history for secrets before pushing; if a key was exposed, revoke it rather than only deleting the file.

## Current limitations

GitHub Actions builds the Windows and Linux installers and attaches them to tagged releases. The repository includes a complete practice cost report and loopback capture evidence. A complete live-provider cost report, an OS-level Caddy packet capture, and a production trace store remain outstanding.
