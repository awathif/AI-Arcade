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

The gateway and game services emit one JSON object per line. Events carry UTC time, service, level, request ID, and operational fields such as the public player Game ID, game ID, step, and outcome. Model events add latency, token counts, retries, and estimated USD cost when both token counts and prices are available. Rejected requests and Kitchen safety refusals are separate events. Passwords, session tokens, API keys, email addresses, private game answers, and prompt or reply bodies stay out of these records.

Set `ARCADE_LOG_DIR` to an account-private directory for a daily UTC log file per service. Rotated files expire after 14 days at startup or rollover. For the Docker developer build, the optional Compose file enables logs and traces in an internal named volume.

~~~sh
docker compose -f docker-compose.yml -f deploy/compose.observability.yml up -d --build
docker compose exec gateway python -m shared.traces /var/lib/arcade-observability/traces --request-id req_EXAMPLE
~~~

Use the request ID from the HTTP `X-Request-ID` response header. Trace records share the request ID, and span and parent IDs link the gateway action, game request, and model calls. Use `--game-id` to inspect a full case, job, or quiz across requests. A model span includes round number when the game supplies it. Trace files are retained for the current and preceding UTC date. Add `--prune` to the trace reader for scheduled cleanup while services are idle. Traces are opt-in and have no HTTP export endpoint. Use account-only access for the path or restrict access to the Docker daemon.

The [practice verification](security/observability-evidence.json) exercised all three games through Nuxt and confirmed linked request and model spans. Disposable credential and input markers were absent from both logs and traces. The [gateway regression](gateway/tests/test_observability.py) also verifies token counts and cost calculation.

This implementation records operational metadata. Full prompt and reply collection, external trace backends, and a hosted dashboard are separate production work. The dashboard should chart the signals in the table and count lines by level, with an alert on an error-rate increase.

## Budget and resilience controls

- Timeouts and bounded retries are required for every model call; retry budgets are part of the cost report.
- Midnight Mansion has a question/token budget. Fridge Wars has one active job per player and at most two redos. Quiz Showdown has five rounds, one answer per round and a server-owned timer.
- Redis request counters are shared by gateway workers in the developer build. The in-process fallback is for one local gateway only, not a multi-worker deployment.
- Model spend is bounded per player per day. Production deployment should also enforce a global/monthly provider budget and alert thresholds.
- State remains code-owned and server-side; a model timeout does not award points, serve an unsafe dish, or judge an accusation.

## Dashboard and release checks

Dashboard panels: request volume and log levels; p50/p95 game and action latency; model calls/tokens/cost per game/model; retry/error rates; job and queue age; 401/403/429 rates; service health. Run the fake-model eval harness in CI on every change and make every secret/allergy-isolation safety case a release blocker. Re-run real-model evals and the 20-run cost report after any provider/model/prompt change, and manually review a small sample against the written rubric.

The local implementation should be verified against this plan before any real-player deployment; this document describes what to monitor, not evidence of a production dashboard already running.
