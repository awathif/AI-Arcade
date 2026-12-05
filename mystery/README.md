# Midnight Mansion service

A standalone FastAPI backend for the Midnight Mansion detective game. It uses **LangChain** for a replaceable server-side chat-model adapter and **LangGraph** for typed case state, per-action nodes, accusation interrupts, and SQLite-backed checkpointing. A graph is a natural fit for this one long case: each action is a distinct node, while the checkpointer resumes a paused accusation on the same thread.

## Practice mode on Windows

Run the game from its own virtual environment. Run the installation commands
once if it is new or missing packages. Installation may contact the package
registry. Playing in fake mode makes no model calls over the network.

```powershell
Set-Location 'C:\Users\User\Downloads\AI Arcade\mystery'
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -e ../shared -e '.[test]'
$env:PYTHONPATH = (Resolve-Path ..).Path
$env:LLM_PROVIDER = 'fake'
$env:LLM_API_KEY = ' '
.\.venv\Scripts\python.exe -m pytest -q
```

### Play using the API

In the same terminal, start the loopback-only service. The internal secret
below is a disposable value for this smoke test. The SQLite file is separate
from the default game database.

```powershell
$env:INTERNAL_SECRET = 'local-mystery-practice-only'
$env:MYSTERY_PORT = '8301'
$env:MYSTERY_DB_PATH = Join-Path (Get-Location).Path 'practice.sqlite3'
.\.venv\Scripts\python.exe -m mystery.main
```

In a second PowerShell terminal, open a case and inspect the IDs the server
provides. All these requests stay on your computer.

```powershell
$base = 'http://127.0.0.1:8301'
$headers = @{
  'X-Internal-Secret' = 'local-mystery-practice-only'
  'X-Player-ID' = 'practice-player'
}
$game = Invoke-RestMethod "$base/games" -Method Post -Headers $headers
$case = "$base/games/$($game.id)"
$game.public_case.suspects
$game.public_case.rooms
$game.public_case.weapons
$ask = @{ suspect_id = $game.public_case.suspects[0].id; question = 'Where were you during the storm?' }
$ask | ConvertTo-Json -Compress | curl.exe -N "$case/actions/interrogate/stream" -H 'Content-Type: application/json' -H 'X-Internal-Secret: local-mystery-practice-only' -H 'X-Player-ID: practice-player' --data-binary '@-'
(Invoke-RestMethod $case -Headers $headers).state
```

Search a room by posting `{ room_id }` to `$case/actions/search_room`.
Consult the files by posting `{ query }` to `$case/actions/consult_files`.
Supply a body with `-ContentType 'application/json' -Body ($body | ConvertTo-Json)`.
Try queries such as `boot repair register` and `writing desk inventory`.
To test the pause, post `{ suspect_id, weapon_id }` to
`$case/actions/accuse` and check for `confirmation_required: true`.
Restart the server with the same SQLite path and player headers. Read the same
game URL, then post `{ confirmed: true }` to `$case/confirm` to finish the
investigation. A practice confession cannot change the verdict because
the Python judge compares the player's choices with the saved solution.

## API contract

- `POST /games` → create a case (`201`)
- `GET /games/{game_id}` → read the caller's case
- `POST /games/{game_id}/actions/interrogate` with `{"suspect_id":"s1","question":"Where were you?"}`
- `POST /games/{game_id}/actions/interrogate/stream` → SSE events, one `token` per streamed model chunk and a final `done` event
- `POST /games/{game_id}/actions/search_room` with `{"room_id":"r1"}`
- `POST /games/{game_id}/actions/consult_files` with `{"query":"greenhouse latch"}`
- `POST /games/{game_id}/actions/compare_alibis` with `{"suspect_id":"s1","other_suspect_id":"s2"}` compares stated alibis without spending a question.
- `POST /games/{game_id}/actions/accuse` with `{"suspect_id":"s1","weapon_id":"w1"}` → an explicit `confirmation_required` response and paused graph
- `POST /games/{game_id}/confirm` with `{"confirmed":true}` → resume that same graph thread; `false` declines and leaves the case active

The service returns `Cache-Control: no-store` for responses. It returns 404 for an unknown or non-owned case, 409 for exhausted questions or a finished case, and 422 for an invalid action/input. The gateway forwards the game responses and relays the SSE interrogation stream to Nuxt.

## Rules and information boundaries

- The `GameState` TypedDict holds append-only `history`, clue IDs, searched-room IDs, a question count, status, and response/verdict data. The graph router dispatches `interrogate`, `search_room`, `consult_files`, and `accuse` to their own nodes.
- SQLite persists graph checkpoints by game/thread ID and a separate owner mapping. On restart, the owner-checked case continues from the saved checkpoint.
- Question inputs are whitespace-normalized, reject control characters, and are capped at 200 characters. Interrogations and case-file searches share a 12-question budget. Code validates ownership, action shape, suspect/room/weapon IDs, the budget, and every clue assignment.
- Case-file search ranks Markdown sections by keyword overlap and returns source filenames. Matching passages and their sources are available in the case view. Before calls to the model, the adapter-facing prompts replace suspect and weapon names and IDs with neutral labels.
- `data/solution.json` contains the killer and weapon IDs. **Only `case.judge()` reads that file.** It is not loaded into the graph, model adapter, case-file retriever, prompt, or HTTP response. The judge compares the submitted IDs in plain Python; model dialogue is not an input to the verdict.
- The deterministic fake suspect deliberately says “I confess” during an interrogation. That confession cannot decide the verdict: the game ignores model text for judgement and compares the player's accusation against the separate solution file in code after confirmation. `tests/test_gameplay.py` proves that a confessing wrong suspect still loses.

## Switch models

Set the provider and model in the service's `.env`. The graph uses one
streaming chat interface. The same case, checkpoints, and judging logic work
when you switch adapters.

| Provider setting | One-time setup | Runtime settings |
|---|---|---|
| `fake` | Base service install | No model name or key required |
| `openai` or `openai-compatible` | Base service install | `LLM_MODEL` and `LLM_API_KEY`. Set `LLM_BASE_URL` for a compatible endpoint |
| `anthropic` | `python -m pip install -e '.[anthropic]'` in the service venv | `LLM_MODEL` and `LLM_API_KEY` |
| `ollama` | `python -m pip install -e '.[ollama]'` in the service venv | A local Ollama server, `LLM_MODEL`, and optionally `LLM_BASE_URL` |

Other LangChain providers can be selected by their provider name when their
integration package is installed and accepts the shared key and URL settings.
Use fake mode for tests. The model key stays in the service environment.

For Compose, the root `.env` can set `MYSTERY_LLM_PROVIDER`,
`MYSTERY_LLM_MODEL`, `MYSTERY_LLM_API_KEY` and `MYSTERY_LLM_BASE_URL`
for this service independently of the other games.

The leaderboard ranks players by cases solved, then by fewer questions used.
The gateway records the outcome and question count from the finished case.

## Files

- `graph.py`: typed LangGraph nodes, action router, confirmation interrupt and code judge
- `games.py`: owner enforcement, limits, SQLite metadata/checkpointer lifecycle and public state views
- `main.py`: FastAPI routes, gateway headers, SSE endpoint, localhost runner
- `case.py`: public case/clue access and the sole runtime reader of the solution file
- `prompts.py`, `llm.py`: bounded public prompt composition and fake/real model selection
- `case_search.py`, `data/case_files/`: keyword retrieval and public source documents
- `tests/`: rule, safety, ownership, persistence, framework, and API tests
