# AI Arcade

A Nuxt 4 arcade shell for **Midnight Mansion**, **Fridge Wars**, and **Quiz Showdown**. One account unlocks the picker and all three game screens. The game services are Python and each uses its assigned agent framework; a FastAPI gateway owns accounts, rate limits and server-recorded boards.

## Install and play

Download the Windows x64 installer or the Ubuntu 24.04 amd64 package from [GitHub Releases](https://github.com/awathif/AI-Arcade/releases). Open AI Arcade from the Start menu or Applications. The first-run page asks for your model key and has a **Test key** button. Your key and game data are saved under your own OS account. See the [player guide](player/README.md) for setup and release instructions.

## Player preview (developer build)

The Compose preview uses Docker. Windows can also start from the existing Python environments and Nuxt build with the [native launcher](DEVELOPING.md#windows-without-docker). It uses the deterministic practice model by default, so no model key is needed to check account screens and service plumbing.

1. Install Docker Desktop (Windows) or Docker Engine + Compose (Linux).
2. From this folder run `docker compose up --build`.
3. Open `http://localhost:3100` (Nuxt player page). For the local HTTPS demo, visit `https://arcade.localhost` and trust Caddy's local CA first.
4. Create an account with a valid email, a 3–20 character username, and a unique 10–256 character password. Passwords are Argon2id hashes. During development, Mailpit is at `http://localhost:8025`; reset mail is delivered there.
5. Choose a game. Use each game's own screen and leaderboard. Sign out from the header.
6. Stop with `docker compose down`; add `-v` only if you want to delete local database and Caddy data.

Forgot-password email is local-only through Mailpit unless you configure a real SMTP relay.

## Games and their rules

- **Midnight Mansion — LangChain + LangGraph.** Long-running checkpointed case, separate action nodes, case-file retrieval, streamed suspect replies, and a confirmation pause before judging an accusation. The killer and weapon are held separately and code owns the verdict.
- **Fridge Wars — CrewAI.** Pantry inspector → chef → nutritionist → code allergy check → recipe-only critic. One background job per player, pass mark in code, at most two redos, and unsafe dishes are refused.
- **Quiz Showdown — Google ADK.** Five fixed rounds, a private question-writer session, a key-free parallel panel (fact checker/host/rookie/professor/joker), server timer and code-only scoring.

Frameworks produce language or candidate answers; plain Python makes decisions that affect fairness or safety.

## Developer setup

Requirements: Python 3.11+, Node.js current LTS, Docker Compose. A practice-model environment runs without a cloud credential. Real-model use is configured only in `.env` (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, optional `LLM_BASE_URL`); never paste the key into the page or commit it.

```sh
cp .env.example .env
# fill .env with locally generated JWT_SECRET and INTERNAL_SECRET (32+ random bytes)
./scripts/setup.sh
./scripts/start.sh
```

On Windows PowerShell use `scripts/setup.ps1` and `scripts/start.ps1`. The scripts install Nuxt dependencies and create separate `gateway/.venv`, `mystery/.venv`, `kitchen/.venv`, and `quiz/.venv` environments. The Compose build runs PostgreSQL, Redis, Mailpit, the gateway, the three services and Nuxt.

Run tests and offline evals:

```sh
./scripts/test.sh
python evals/run.py --model fake
```

Each game folder documents its service tests and individual framework reason. `adk web` is documented under `quiz/` for developer inspection.

## Account and privacy behavior

Register, sign in, sign out, forgot/reset password, change password, change username, account deletion, token refresh and sign out everywhere are gateway endpoints. Email existence is hidden by login/forgot responses. The browser receives only public player data. The gateway uses Redis-backed request limits when configured and a documented single-process in-memory fallback in local tests.

Each game screen shows its top three players and links to a full top-ten board. Signed-in players can also see their own rank outside the top ten.

| Game | Points and effort stored | Ranking and rationale |
| --- | --- | --- |
| Midnight Mansion | One point per solved case, with questions used as effort | Cases solved first and fewer questions next, so a correct verdict matters most and efficient investigations break ties. |
| Fridge Wars | Critic score and number of redos | Total score for served dishes first and fewer redos next, so strong recipes and efficient service both matter. |
| Quiz Showdown | Total points and number of rounds completed | Total points first and most games finished next, rewarding correct answers and then completed shows. |

The gateway records completed results from the game services and deduplicates by game ID. Deleting an account removes its board entries.

## Cost and evaluation

The completed practice benchmark averaged **USD 0.00 per game** across 20 runs per title. The live sample covers Mystery and Kitchen. Quiz remains incomplete because the model adapter did not return token usage. [Practice cost report](reports/cost_report_2026-12-04_practice.md) ? [Partial live report](reports/cost_report_2026-12-06_partial_003137_267711.md)

`report.py` runs the fixed cost and latency scenarios against fresh local services. It uses 20 measured runs per game by default, plus warm-ups and the shorter-history Mystery comparison. Use `--live` to read the model settings and prices from `.env` and confirm the spending limit before making paid calls. See [the report guide](reports/README.md) for the exact commands and output files.

`evals/run.py --model fake` prints one PASS or FAIL line for each of the 60 API cases. Each invocation writes a uniquely named JSON file in `evals/results/`. See [the evaluation guide](evals/README.md) for thresholds, repetitions, and live mode.

## Security / known delivery status

See `SECURITY.md` for the local HTTPS capture screenshots and the checks still needed for the Caddy demo. The final dependency audit and real-model run remain submission work. The [player release workflow](.github/workflows/player-release.yml) builds the installers. No real `.env`, API key, test account, or database is part of this repository.

More details: [`DEVELOPING.md`](DEVELOPING.md), [`ARCHITECTURE.md`](ARCHITECTURE.md), [`HARNESS.md`](harness/HARNESS.md), [`PRODUCTION.md`](PRODUCTION.md), and [`STUDENT_BRIEF.md`](STUDENT_BRIEF.md).
