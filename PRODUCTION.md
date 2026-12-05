# Production readiness plan

| Signal | Dimensions | Target / trigger | Response |
|---|---|---|---|
| Latency | p50 and p95 per game, model and player action | Alert when p95 exceeds 8s for 10 minutes; tune per provider/step after baseline | Check model timeouts, retries and queue depth; shed new model work if needed |
| Cost | Cost/game, daily player spend, monthly total, model/provider | Alert at 80% daily/monthly budget; hard stop at configured cap | Pause new model calls for the affected player/service, keep saved state, review prompt and model choice |
| Reliability | Error, timeout, retry, failed job, refused safety check, 429 rates | Alert when 5xx >2% for 5 minutes or timeout/error rate doubles | Check service health and provider status; avoid retry storms; preserve state and show a friendly retry option |
| Safety | Secret-leak tests, allergy refusals, auth/ownership denials | Any key/answer/solution leak or allergy bypass is a release blocker | Stop the affected service, preserve a redacted request ID trace, add a regression test, rerun evals |
| Gateway | 401/403/429 counts, password-reset delivery, refresh reuse, request IDs | Alert on sudden auth failures, reset mail queue errors, or repeated token reuse | Investigate structured logs; never log raw credentials or tokens |
| Runtime | CPU/memory, process health, queue size, DB/Redis connectivity | Alert on repeated health-check failure or sustained queue growth | Restart only the unhealthy service; games are independently deployed |

## Structured logs

The gateway and game services emit one JSON object per line with UTC time, service, level, request ID, public Game ID (not email), game, step/event, outcome, latency, model and token/cost fields when a model response supplies those counts. Rejected inputs and safety denials are events. Do not log passwords, cookies, access/refresh/reset tokens, API keys, the solution/key, or full prompts/replies in ordinary logs. Full traces, if added, must be developer-only with short retention and access control.

Rotate application logs daily and retain ordinary logs for 14 days by default; delete older files. Keep a separate, access-controlled trace retention policy (default no raw traces until configured). Logs must not contain user email or full ingredient/question text.

## Budget and resilience controls

- Timeouts and bounded retries are required for every model call; retry budgets are part of the cost report.
- Midnight Mansion has a question/token budget. Fridge Wars has one active job per player and at most two redos. Quiz Showdown has five rounds, one answer per round and a server-owned timer.
- Redis request counters are shared by gateway workers in the developer build. The in-process fallback is for one local gateway only, not a multi-worker deployment.
- Model spend is bounded per player per day. Production deployment should also enforce a global/monthly provider budget and alert thresholds.
- State remains code-owned and server-side; a model timeout does not award points, serve an unsafe dish, or judge an accusation.

## Dashboard and release checks

Dashboard panels: request volume and log levels; p50/p95 game and action latency; model calls/tokens/cost per game/model; retry/error rates; job and queue age; 401/403/429 rates; service health. Run the fake-model eval harness in CI on every change and make every secret/allergy-isolation safety case a release blocker. Re-run real-model evals and the 20-run cost report after any provider/model/prompt change, and manually review a small sample against the written rubric.

The local implementation should be verified against this plan before any real-player deployment; this document describes what to monitor, not evidence of a production dashboard already running.
