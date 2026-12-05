# Quiz Showdown

Play five rounds against a fact checker, host, rookie, professor, and joker. You have 30 seconds plus 2 seconds of grace to submit one answer. The server shuffles the options, keeps the answer key private, and awards 10 points per correct answer. The arcade leaderboard counts completed games and ranks by total points, then games completed.

## Test the standalone game in PowerShell

Open a terminal in the arcade folder that contains `STUDENT_BRIEF.md`. For a fresh install, create the Quiz virtual environment and install its dependencies once.

```powershell
Set-Location .\quiz
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `quiz\.venv` already exists, skip the install and start in the `quiz` directory. In the first terminal, start Quiz in practice mode. If a Quiz server is already running on port 8303, stop it with Ctrl+C before starting it again. Environment variables set in a terminal apply to the server launched from that terminal. The sample secret is for a standalone loopback test.

```powershell
$env:PYTHONPATH = (Resolve-Path ..).Path
$env:LLM_PROVIDER = 'fake'
$env:LLM_API_KEY = ''
$env:INTERNAL_SECRET = 'local-quiz-practice-only'
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8303 --no-proxy-headers
```

In the second terminal, paste this entire block at once. The answer timer starts when the server creates the round. In practice mode, the first question asks which planet is best known for its bright rings. The block finds Saturn among the shuffled options and stops with the actual question and choices if Saturn is missing.

```powershell
$base = 'http://127.0.0.1:8303'
$headers = @{
    'X-Internal-Secret' = 'local-quiz-practice-only'
    'X-Player-Id' = 'quiz-practice-player'
}
& {
    $game = Invoke-RestMethod "$base/games" -Method Post -Headers $headers -ContentType 'application/json' -Body (@{ topic = 'science' } | ConvertTo-Json) -ErrorAction Stop
    $url = "$base/games/$($game.id)"
    $round = $game.round.number
    $options = [string[]]@($game.round.options)
    $choice = [Array]::IndexOf($options, 'Saturn')
    if ($choice -lt 0) {
        throw "Expected Saturn in round 1. Got '$($game.round.question)' with options [$($options -join ', ')]. Check that the Quiz server at $base was started with LLM_PROVIDER=fake."
    }
    Invoke-RestMethod "$url/answer" -Method Post -Headers $headers -ContentType 'application/json' -Body (@{ round_number = $round; choice = $choice } | ConvertTo-Json) -ErrorAction Stop | Out-Null
    $game = Invoke-RestMethod "$url/finish-round" -Method Post -Headers $headers -ContentType 'application/json' -Body (@{ round_number = $round } | ConvertTo-Json) -ErrorAction Stop
    $game | Format-List id, status, player_score, rounds_completed
    $game.round | Format-List number, question, options, remaining_ms
}
```

Expect 10 points and one completed round. For the remaining questions, choose an index from 0 to 3 and repeat the answer and finish requests with the current round number. You can also skip a question by finishing it without an answer. Use `Invoke-RestMethod "$base/games/<id>" -Headers $headers` with the printed game ID to refresh the public view and see `round.remaining_ms`. The fixture bank contains five fixed questions regardless of the submitted topic. Active games reset on restart, so run one Uvicorn worker. Standalone play skips the arcade gateway and its leaderboard.

## Model configuration

Set `LLM_PROVIDER`, `LLM_MODEL`, and provider credentials in the Quiz service environment. `LLM_BASE_URL` is optional and sets the provider endpoint. Docker Compose accepts the Quiz-specific overrides `QUIZ_LLM_PROVIDER`, `QUIZ_LLM_MODEL`, `QUIZ_LLM_API_KEY`, and `QUIZ_LLM_BASE_URL`.

| Provider | Configuration |
| --- | --- |
| `fake` | Default. Uses the offline fixture bank without a key. |
| `google` | Uses the ADK Gemini adapter and `LLM_API_KEY` or `GOOGLE_API_KEY`. The default model is `gemini-2.5-flash`. |
| `openai` or `openai-compatible` | Set the model name and `LLM_API_KEY`. Set `LLM_BASE_URL` for an OpenAI-compatible endpoint. Requires LiteLLM. |
| `ollama` | Set the model name and the local Ollama URL. Requires LiteLLM. |
| Other LiteLLM provider | Set its provider prefix, model name, and `LLM_API_KEY`. Requires a model that supports structured output. |

For a LiteLLM provider, install the version range supported by the pinned ADK dependency inside the Quiz environment.

```powershell
.\.venv\Scripts\python.exe -m pip install 'litellm>=1.83.7,<=1.83.14'
```

Each live round uses a fresh ADK session for the question writer and a separate session for the `ParallelAgent` panel. Panel prompts contain only the public question and shuffled options. Python validates the model responses and calculates points. The writer gets two attempts for a question. The panel retries invalid or missing picks once. An unresolved pick earns that agent zero points.

## Inspect the panel in ADK Web

From the `quiz` directory in PowerShell, start ADK Web on a separate local port. Select `quiz_agents` and send a message to run the keyless public-question panel example.

```powershell
$env:PYTHONPATH = (Resolve-Path ..).Path
$env:LLM_PROVIDER = 'fake'
.\.venv\Scripts\python.exe -c "from google.adk.cli import main; main()" web --host 127.0.0.1 --port 8304
```

Run the backend tests from the same directory with `.\.venv\Scripts\python.exe -m pytest -q`.
