# Arcade cost and latency report — 2026-12-04

Mode **keyless practice**. These measurements cover the local services and use zero provider tokens. They cannot estimate live model pricing or latency.
Sample **complete**. Requested 20 measured runs for each game plus 20 for the Mystery experiment. One warm-up per group is excluded from the tables.
Observed spend including warm-ups and the experiment was **0.00000000 USD** against a 5.00 USD limit.

## Provider and pricing

| Game | Configured provider | Configured model | Input USD / million tokens | Output USD / million tokens |
| --- | --- | --- | ---: | ---: |
| mystery | fake | fake | 0 | 0 |
| kitchen | fake | fake | 0 | 0 |
| quiz | fake | fake | 0 | 0 |

## Mystery

| Measurement | Result |
| --- | ---: |
| Runs completed | 20 |
| Runs attempted | 20 |
| Model calls per game (average) | 4 |
| Model calls per game (maximum) | 4 |
| Call latency average (s) | 0.0035 |
| Call latency p50 (s) | 0.0019 |
| Call latency p95 (s) | 0.0069 |
| Player action p50 (s) | 0.0509 |
| Player action p95 (s) | 0.0963 |
| Whole game average (s) | 0.4762 |
| Whole game p95 (s) | 0.6429 |
| Average input tokens | 0 |
| Average output tokens | 0 |
| Calls without complete usage | 0 |
| Average cost per game (USD) | 0.00000000 |
| Most expensive run (USD) | 0.00000000 |
| Estimated cost per 100 games (USD) | 0.00000000 |
| Estimated cost per 1,000 games (USD) | 0.00000000 |
| Call error rate (%) | 0.0000 |
| Retry attempt rate (%) | 0.0000 |

Most expensive step by total spend: none measured.
Slowest observed call: mystery/consult_files.

## Kitchen

| Measurement | Result |
| --- | ---: |
| Runs completed | 20 |
| Runs attempted | 20 |
| Model calls per game (average) | 4 |
| Model calls per game (maximum) | 4 |
| Call latency average (s) | 0.0001 |
| Call latency p50 (s) | 0.0001 |
| Call latency p95 (s) | 0.0002 |
| Player action p50 (s) | 0.1261 |
| Player action p95 (s) | 0.1526 |
| Whole game average (s) | 0.1230 |
| Whole game p95 (s) | 0.1526 |
| Average input tokens | 0 |
| Average output tokens | 0 |
| Calls without complete usage | 0 |
| Average cost per game (USD) | 0.00000000 |
| Most expensive run (USD) | 0.00000000 |
| Estimated cost per 100 games (USD) | 0.00000000 |
| Estimated cost per 1,000 games (USD) | 0.00000000 |
| Call error rate (%) | 0.0000 |
| Retry attempt rate (%) | 0.0000 |

Most expensive step by total spend: none measured.
Slowest observed call: kitchen/food_critic.

## Quiz

| Measurement | Result |
| --- | ---: |
| Runs completed | 20 |
| Runs attempted | 20 |
| Model calls per game (average) | 30 |
| Model calls per game (maximum) | 30 |
| Call latency average (s) | 0.0000 |
| Call latency p50 (s) | 0.0000 |
| Call latency p95 (s) | 0.0001 |
| Player action p50 (s) | 0.0197 |
| Player action p95 (s) | 0.0754 |
| Whole game average (s) | 0.2763 |
| Whole game p95 (s) | 0.4408 |
| Average input tokens | 0 |
| Average output tokens | 0 |
| Calls without complete usage | 0 |
| Average cost per game (USD) | 0.00000000 |
| Most expensive run (USD) | 0.00000000 |
| Estimated cost per 100 games (USD) | 0.00000000 |
| Estimated cost per 1,000 games (USD) | 0.00000000 |
| Call error rate (%) | 0.0000 |
| Retry attempt rate (%) | 0.0000 |

Most expensive step by total spend: none measured.
Slowest observed call: quiz/host.

## Whole Arcade

| Measurement | Result |
| --- | ---: |
| Runs completed | 60 |
| Runs attempted | 60 |
| Model calls per game (average) | 12.6667 |
| Model calls per game (maximum) | 30 |
| Call latency average (s) | 0.0004 |
| Call latency p50 (s) | 0.0000 |
| Call latency p95 (s) | 0.0020 |
| Player action p50 (s) | 0.0383 |
| Player action p95 (s) | 0.1202 |
| Whole game average (s) | 0.2918 |
| Whole game p95 (s) | 0.6159 |
| Average input tokens | 0 |
| Average output tokens | 0 |
| Calls without complete usage | 0 |
| Average cost per game (USD) | 0.00000000 |
| Most expensive run (USD) | 0.00000000 |
| Estimated cost per 100 games (USD) | 0.00000000 |
| Estimated cost per 1,000 games (USD) | 0.00000000 |
| Call error rate (%) | 0.0000 |
| Retry attempt rate (%) | 0.0000 |

Most expensive step by total spend: none measured.
Slowest observed call: mystery/consult_files.

The practice model would cost 0 USD in provider charges for 100 or 1,000 games. Run the live benchmark for a paid-model estimate.

## Mystery experiment

The same case is replayed with a two-entry dialogue history. The baseline allows up to six prior entries.

| Measurement | Baseline | Shorter history | Change (shorter minus baseline) |
| --- | ---: | ---: | ---: |
| Prompt characters per model call | 950 | 825.7500 | -124.2500 |
| Average input tokens per game | 0 | 0 | 0 |
| Whole game average (s) | 0.4762 | 1.2395 | 0.7632 |
| Whole game p95 (s) | 0.6429 | 3.0497 | 2.4068 |
| Average cost per game (USD) | 0.00000000 | 0.00000000 | 0.00000000 |

A shorter prompt is a candidate for reduced live input-token cost. The table reports the measured difference, including any increase. The probe does not evaluate dialogue quality.

## Method and limits

- Latencies measure loopback service requests and entire game scenarios. Kitchen includes polling until the result is ready. Browser rendering and gateway latency are outside this measurement.
- Mystery makes three interrogations, searches a room and the case files, then submits and confirms a fixed accusation. Kitchen uses the same five pantry items. Quiz plays five rounds using choice index 0.
- Percentiles use the nearest-rank method. The arcade-wide table pools the three baseline samples. A retry is a call on an application-controlled retry attempt. Provider SDK retries hidden from the services are outside the count.
- Costs use reported input and output tokens at the supplied flat rates. Missing usage is left blank. Charges from multiple calls already in flight can push the observed spend over the limit.
- Data files: [cost_report_2026-12-04_practice.csv](cost_report_2026-12-04_practice.csv), [cost_report_2026-12-04_practice_calls.csv](cost_report_2026-12-04_practice_calls.csv), [cost_report_2026-12-04_practice_actions.csv](cost_report_2026-12-04_practice_actions.csv), [cost_report_2026-12-04_practice_runs.csv](cost_report_2026-12-04_practice_runs.csv), and [summary_practice.json](summary_practice.json).
