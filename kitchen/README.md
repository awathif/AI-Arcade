# Fridge Wars

The CrewAI flow runs the pantry inspector, chef, nutritionist, and food critic.
The inspector hands approved leftovers to the chef. The nutritionist reviews
the completed recipe. Python checks the listed allergies before the critic
sees the recipe, enforces a pass score of 7, and allows two redos. A dish
still below the pass mark is refused after the third attempt. A failed or
timed-out model step serves nothing.

## Keyless practice on Windows

Open PowerShell in the project root (the folder containing
`STUDENT_BRIEF.md`), then run these commands. Install dependencies first
if the service virtual environment is new.

```powershell
Set-Location .\kitchen
if (-not (Test-Path .\.venv\Scripts\python.exe)) {
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e ../shared -r requirements.txt
}
$env:PYTHONPATH = (Resolve-Path ..).Path
$env:LLM_PROVIDER = 'fake'
$env:LLM_API_KEY = ' '
.\.venv\Scripts\python.exe -m pytest -q
```

Start the standalone service in the same terminal. The value below is a
disposable local service credential for the practice API.

```powershell
$env:INTERNAL_SECRET = 'local-kitchen-practice-only'
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8302 --no-proxy-headers
```

Paste this whole block into a second PowerShell terminal. It creates an
order, follows its progress, and prints the final result.

```powershell
$base = 'http://127.0.0.1:8302'
$headers = @{
    'X-Internal-Secret' = 'local-kitchen-practice-only'
    'X-Player-ID' = 'practice-cook'
}
$body = @{ ingredients = @('rice', 'carrot', 'peas', 'lemon', 'olive oil'); allergies = @(); servings = 2 }
$order = Invoke-RestMethod -Uri "$base/orders" -Method Post -Headers $headers -ContentType 'application/json' -Body ($body | ConvertTo-Json)
do {
    Start-Sleep -Milliseconds 500
    $job = Invoke-RestMethod -Uri "$base$($order.status_url)" -Headers $headers
} while ($job.status -in @('queued', 'running'))
$job.progress
$job.result | ConvertTo-Json -Depth 8
```

The normal order should be served. Repeat the order with `@('moon rock')`
as the ingredient list to see the inspector refuse it. Use
`@('dijon')` as ingredients and `@('mustard')` as allergies to see the
allergy refusal. The automated suite also checks the two-redo cap and the
owner-only progress endpoint.

## Model configuration

The role and task definitions stay the same when the provider changes. Set
`LLM_PROVIDER` and `LLM_MODEL` in the Kitchen service environment and set
`LLM_API_KEY` for a hosted provider. For an OpenAI-compatible endpoint,
use `LLM_PROVIDER=openai-compatible` and set `LLM_BASE_URL`. CrewAI selects
other providers from the provider-prefixed model ID. Some adapters require
the relevant CrewAI integration or the `crewai[litellm]` extra. For a local
Ollama adapter use `LLM_PROVIDER=ollama` and its endpoint.

In Compose you can override the Kitchen values with `KITCHEN_LLM_PROVIDER`,
`KITCHEN_LLM_MODEL`, `KITCHEN_LLM_API_KEY`, and `KITCHEN_LLM_BASE_URL`.

Only served dishes contribute to the leaderboard. It ranks by total critic
score, then by fewer redos on those dishes. Job progress lives in the service
process.
