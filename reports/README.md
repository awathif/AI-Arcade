# Stage 9 cost and latency reporting

Run from the arcade folder. The runner starts each game in its own prepared virtual environment on a temporary loopback port and cleans up after it. The browser, gateway, Redis, and Docker are optional for this benchmark. It uses a temporary Mystery database and leaves existing games and accounts alone.

## Run the keyless check

```powershell
Set-Location 'C:\Users\User\Downloads\AI Arcade\AI Arcade'
.\gateway\.venv\Scripts\python.exe -B report.py --runs 20 --yes
```

Use `--runs 2` for a quick check. Practice output uses a `_practice` suffix, has zero model charges, and measures local practice latency. The report sets practice mode explicitly even if live providers are configured.

## Generate the live report

Ensure the service environments are installed. For Quiz with OpenAI or a non-Google provider, install the LiteLLM version supported by the pinned ADK version. This install does not call a model.

```powershell
.\quiz\.venv\Scripts\python.exe -m pip install 'litellm>=1.83.7,<=1.83.14'
```

In the arcade root `.env`, set your provider, explicit model name, and provider key as required by each game. Set `PRICE_INPUT_PER_M` and `PRICE_OUTPUT_PER_M` to the model's USD rates per million tokens. Set both prices explicitly, including zero for a free tier. For different models across games, set the corresponding `MYSTERY_PRICE_*`, `KITCHEN_PRICE_*`, and `QUIZ_PRICE_*` pairs. The existing per-game `*_LLM_PROVIDER`, `*_LLM_MODEL`, `*_LLM_API_KEY`, and `*_LLM_BASE_URL` overrides take precedence over global defaults.

```powershell
.\gateway\.venv\Scripts\python.exe -B report.py --live --runs 20 --max-spend 5.00
```

The runner prints each model, expected call count, and spend limit, then asks `Continue? (y/n)`. Use `--runs 2` first if you want to check provider compatibility at smaller scale. If you omit `--max-spend`, the runner reads `REPORT_SPENDING_LIMIT_USD` from `.env`, with a 5 USD default. The limit uses observed model usage including warm-ups and the comparison. Once the limit is reached, it blocks new model calls. In-flight parallel calls may finish and exceed the limit. Missing usage stops the live run and is left unavailable in the report. A failed Kitchen order that has already settled with complete accounting is kept as a failed sample and the remaining scenarios can continue.

## Recover after interruption

Every benchmark prints its checkpoint path before it starts. The runner updates that file after each completed or failed sample. To export the saved measurements without calling any models, pass that path to `--recover`.

```powershell
.\gateway\.venv\Scripts\python.exe -B report.py --recover .\reports\checkpoints\benchmark_<id>.json
```

A partial report has a unique `_partial_` suffix and returns exit code 1. Short test runs also have unique names, so they preserve the standard 20-run artifacts.

## Generated files

- `cost_report_<date>.md` contains the human-readable tables, scale estimates, and Mystery comparison.
- `cost_report_<date>.csv` contains the spreadsheet summary. Matching `_calls.csv`, `_actions.csv`, and `_runs.csv` files contain the underlying measurements, including flagged warm-ups.
- `summary.json` contains the live results and completion status. Practice output uses `summary_practice.json`.

The baseline runs three interrogations, one room search, one case-file query, and one confirmed accusation in Mystery. Kitchen uses a fixed five-item pantry and includes polling through the finished result. Quiz completes five rounds using a fixed option index. Mystery then repeats the same case with a shorter history window to measure its effect on prompt size, latency, and reported spend. Each baseline and comparison group has a separate warm-up. Keep generated reports local unless you intend to share their model and pricing details.

## Resume a benchmark

Use `--resume` with the checkpoint printed by the interrupted run. Pass the same mode, sample size, and spending limit. The runner checks provider, model, and rates against the current local configuration, carries over observed spend, and only measures missing samples. It writes a new checkpoint. The original checkpoint and partial report remain available as a record of the interruption.

For example, resume an interrupted 20-run live report with `report.py --live --runs 20 --max-spend 5.00 --resume PATH_TO_CHECKPOINT`. A timeout while reading a Fridge Wars job can retry the status read until the job deadline. It does not submit a second order.

Use `--group mystery-compact` to measure that comparison independently. The groups are `mystery`, `kitchen`, `quiz`, and `mystery-compact`. With `--resume`, the report keeps the prior completed readings from other groups.

## Live verification, 6 December 2026

The [partial live report](cost_report_2026-12-06_partial_003137_267711.md) has 20 Mystery baseline runs, 20 Kitchen baseline runs, and 20 Mystery shorter-history runs. Warm-ups are excluded. Its observed total was USD 0.047208. An earlier [Quiz attempt](cost_report_2026-12-06_partial_002542_287621.md) timed out in the ADK OpenAI adapter before returning provider usage. The spending guard stopped further Quiz calls because it could not price that attempt. The dashboard and any arcade-wide cost estimate should treat the missing Quiz measurements as incomplete.
