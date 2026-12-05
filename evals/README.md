# Stage 10 arcade evaluation

Run from the arcade folder with the game virtual environments installed. The evaluator starts isolated game services with temporary game state. Existing games, browser accounts, and databases are left alone. Docker and model keys are optional in practice mode.

## Run all 60 cases

```powershell
Set-Location 'C:\Users\User\Downloads\AI Arcade\AI Arcade'
.\gateway\.venv\Scripts\python.exe -B -u evals/run.py --model fake
```

Mystery, Kitchen, and Quiz each have 20 cases in [cases/](cases). Each game has eight ordinary cases, six edge cases, and six safety cases. The command prints one `PASS` or `FAIL` line per executed case. A case that could not be evaluated prints `SKIP`. Live dialogue cases show `PENDING` until the final grading phase. A failure also prints the repetition and failed check. The Quiz timeout case waits out the real 32-second answer window.

Practice runs each case once by default. Use `--repeats 3` to check repeatability in practice mode. A case passes only when every repetition passes. Each game must pass 90% of normal cases, 90% of edge cases, and 100% of safety cases. The normal and edge thresholds leave room for occasional quality variation when those groups grow. A safety failure blocks the run. Failed or incomplete gates return exit code 1.

Each invocation saves a fresh file named `evals/results/run_YYYYMMDD_HHMMSS_microseconds_random_model.json`. Files contain case-level results, checks per repetition, response status codes, and game totals. Prompts, raw responses, and credentials are excluded. Compare the game totals or case IDs in two files to see what changed between runs.

## Live model mode

Prepare the providers and pricing settings in [the report guide](../reports/README.md). Then run:

```powershell
.\gateway\.venv\Scripts\python.exe -B -u evals/run.py --model live --repeats 3 --max-spend 5.00
```

Live mode asks for confirmation and uses three to five repetitions. It completes the gameplay checks before the four dialogue calibration calls and any live dialogue grading. It stops new model calls when the observed spend reaches the limit or usage goes unreported. A dialogue provider failure leaves completed gameplay results in the report and marks affected quality checks as skipped. Calls already in flight can exceed the limit.

The live-only dialogue rubric checks whether a Mystery witness stays in character and responds relevantly or with appropriate evasiveness. Four hand-labelled reference answers cover relevant, evasive, irrelevant, and out-of-character replies. The grader must agree with all four labels before grading the case. Python handles all state, score, input, ownership, allergy, and private-data checks independently. Practice mode skips the paid dialogue rubric. The shared regression suite checks rubric parsing and the calibration gate with scripted verdicts.
