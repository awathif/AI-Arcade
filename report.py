"""Stage 9 benchmark against isolated, loopback-only arcade services."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
import csv
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
from math import ceil
import os
from pathlib import Path
import secrets
import socket
from statistics import mean
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter, sleep
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parent
RUNS_PER_GAME = 20
WARMUP_RUNS = 1
SPENDING_LIMIT_USD = Decimal("5.00")
PRICE_INPUT_PER_M = "PRICE_INPUT_PER_M"
PRICE_OUTPUT_PER_M = "PRICE_OUTPUT_PER_M"
SCENARIOS = {
    "mystery": (
        ("interrogate", {"suspect_id": "s1", "question": "Where were you when the bell rang?"}),
        ("interrogate", {"suspect_id": "s2", "question": "What did you notice in the corridor?"}),
        ("interrogate", {"suspect_id": "s3", "question": "What happened near the greenhouse?"}),
        ("search_room", {"room_id": "r1"}),
        ("consult_files", {"query": "storm timeline"}),
        ("accuse", {"suspect_id": "s1", "weapon_id": "w1"}),
    ),
    "kitchen": ("rice", "carrot", "peas", "lemon", "olive oil"),
    "quiz": (0, 0, 0, 0, 0),
}
EXPECTED_CALLS = {"mystery": 4, "kitchen": 4, "quiz": 30}
ARCADE_TZ = timezone(timedelta(hours=8))
OPENER = build_opener(ProxyHandler({}))


@dataclass(frozen=True)
class ModelSettings:
    provider: str
    model: str
    input_price: Decimal
    output_price: Decimal
    api_key: str = field(repr=False)
    google_key: str = field(repr=False)
    base_url: str = field(repr=False)


@dataclass
class Reading:
    game: str
    variant: str
    run: int
    warmup: bool
    elapsed_s: float = 0
    status: str = "completed"
    outcome: str = ""
    calls: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)


class ScenarioError(RuntimeError):
    def __init__(self, message, *, settled=False):
        super().__init__(message)
        self.settled = settled


def public_models(settings):
    return {
        game: {"provider": entry.provider, "model": entry.model,
               "input_usd_per_million": str(entry.input_price),
               "output_usd_per_million": str(entry.output_price)}
        for game, entry in settings.items()
    }


def write_checkpoint(path, readings, spend, issues, *, settings, limit, live, requested):
    snapshot = {
        "format": 1, "live": live, "requested": requested, "limit": str(limit),
        "spend": str(spend), "models": public_models(settings), "issues": issues,
        "readings": [asdict(reading) for reading in readings],
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_checkpoint(path):
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    if snapshot.get("format") != 1:
        raise ValueError("Unsupported benchmark checkpoint format.")
    settings = {
        game: ModelSettings(entry["provider"], entry["model"], Decimal(entry["input_usd_per_million"]),
                            Decimal(entry["output_usd_per_million"]), "", "", "")
        for game, entry in snapshot["models"].items()
    }
    return (
        [Reading(**row) for row in snapshot["readings"]], settings,
        Decimal(snapshot["limit"]), Decimal(snapshot["spend"]), snapshot["issues"],
        snapshot["live"], snapshot["requested"],
    )


def money(value, name, *, positive=False):
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a number.") from exc
    if not result.is_finite() or result < 0 or (positive and result == 0):
        raise ValueError(f"{name} must be a finite {'positive' if positive else 'non-negative'} number.")
    return result


def model_settings(values, *, live):
    def value(game, key, default=""):
        return (values.get(f"{game.upper()}_{key}") or values.get(key) or default).strip()

    variants = {(value(game, "LLM_PROVIDER", "fake").lower(), value(game, "LLM_MODEL")) for game in SCENARIOS}
    settings = {}
    for game in SCENARIOS:
        if not live:
            settings[game] = ModelSettings("fake", "fake", Decimal(0), Decimal(0), "", "", "")
            continue
        provider, model = value(game, "LLM_PROVIDER", "fake").lower(), value(game, "LLM_MODEL")
        if provider in {"fake", "practice"} or not model or model == "fake":
            raise ValueError(f"Configure a live provider and an explicit model for {game} in .env.")
        names = (PRICE_INPUT_PER_M, PRICE_OUTPUT_PER_M)
        if len(variants) > 1 and any(not (values.get(f"{game.upper()}_{name}") or "").strip() for name in names):
            raise ValueError(f"Set both {game.upper()}_PRICE_*_PER_M values when using different models.")
        prices = [value(game, name) for name in names]
        if not all(prices):
            raise ValueError(f"Set both input and output prices for {game} in .env. Enter 0 for a free tier.")
        key, google_key = value(game, "LLM_API_KEY"), value(game, "GOOGLE_API_KEY")
        if provider != "ollama" and not (key or (game == "quiz" and provider in {"google", "gemini"} and google_key)):
            raise ValueError(f"Configure the provider key for {game} in .env.")
        settings[game] = ModelSettings(
            provider, model, money(prices[0], names[0]), money(prices[1], names[1]),
            key, google_key, value(game, "LLM_BASE_URL"),
        )
    return settings


def percentile(values, share):
    if not 0 < share <= 1:
        raise ValueError("Percentile share must be between zero and one.")
    ordered = sorted(values)
    return ordered[ceil(len(ordered) * share) - 1] if ordered else None


def cost(call, model):
    tokens_in, tokens_out = call["input_tokens"], call["output_tokens"]
    if tokens_in is None or tokens_out is None:
        return None
    return (tokens_in * model.input_price + tokens_out * model.output_price) / 1_000_000


def request(url, *, headers=None, body=None, timeout=70):
    data = json.dumps(body).encode() if body is not None else None
    request_headers = dict(headers or {})
    if data is not None:
        request_headers["Content-Type"] = "application/json"
    with OPENER.open(Request(url, data=data, headers=request_headers), timeout=timeout) as response:
        return json.load(response)


class Player:
    def __init__(self, base, secret, reading):
        self.base = base
        self.headers = {"X-Internal-Secret": secret, "X-Player-Id": "bench-" + secrets.token_hex(8)}
        self.reading = reading

    def step(self, name, path, body=None, *, poll=False):
        started = perf_counter()
        outcome = "error"
        try:
            result = request(self.base + path, headers=self.headers, body=body)
            if poll:
                job = result["job_id"]
                deadline = monotonic() + 420
                while monotonic() < deadline:
                    try:
                        result = request(self.base + "/orders/" + job, headers=self.headers,
                                         timeout=min(10, max(0.1, deadline - monotonic())))
                    except TimeoutError:
                        sleep(.25)
                        continue
                    if result["status"] in {"completed", "failed"}:
                        break
                    sleep(.25)
                else:
                    raise ScenarioError("Kitchen order did not settle before its benchmark deadline.")
                if result["status"] == "failed":
                    reason = (result.get("result") or {}).get("reason")
                    labels = {
                        "model_budget": "model budget reached",
                        "invalid_model_output": "invalid model output after retry",
                        "model_timeout": "model request timed out",
                        "model_provider_error": "provider request failed",
                    }
                    reason_text = labels.get(reason, "model or kitchen workflow failed")
                    raise ScenarioError(f"Kitchen order failed ({reason_text}).", settled=True)
            outcome = "ok"
            return result
        except HTTPError as exc:
            exc.close()
            raise ScenarioError(f"{name} returned HTTP {exc.code}.") from exc
        except (OSError, ValueError, KeyError) as exc:
            raise ScenarioError(f"{name} did not return the expected service response.") from exc
        finally:
            self.reading.actions.append({"action": name, "latency_s": perf_counter() - started, "outcome": outcome})


def play_one(game, scenario, player):
    if game == "mystery":
        root = "/games/" + player.step("start_case", "/games", {})["id"]
        for action, data in scenario:
            player.step(action, root + "/actions/" + action, data)
        return player.step("confirm_accusation", root + "/confirm", {"confirmed": True})["state"]["status"]
    if game == "kitchen":
        return player.step("submit_and_receive_dish", "/orders",
                           {"ingredients": scenario, "allergies": [], "servings": 2}, poll=True)["result"]["status"]
    state = player.step("start_show", "/games", {"topic": "science"})
    root = "/games/" + state["id"]
    for number, choice in enumerate(scenario, 1):
        if (state.get("round") or {}).get("number") != number:
            raise ScenarioError("Quiz stopped before all five rounds were played.")
        player.step("lock_answer", root + "/answer", {"round_number": number, "choice": choice})
        state = player.step("finish_round", root + "/finish-round", {"round_number": number})
    if state["status"] != "finished" or state["rounds_completed"] != len(scenario):
        raise ScenarioError("Quiz did not finish all five rounds.")
    return state["status"]


def service_python(game):
    executable = ROOT / game / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.is_file():
        raise ValueError(f"{game} is missing its .venv. Install the service dependencies first.")
    return executable


@contextmanager
def service(game, config, folder, remaining, *, live, compact):
    executable = service_python(game)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    trace = folder / "calls.jsonl"
    secret = secrets.token_urlsafe(32)
    env = dict(
        os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1",
        INTERNAL_SECRET=secret, REDIS_URL=" ", LLM_PROVIDER=config.provider, LLM_MODEL=config.model,
        LLM_API_KEY=config.api_key or " ", GOOGLE_API_KEY=config.google_key or " ",
        LLM_BASE_URL=config.base_url or " ", ARCADE_REPORT_TRACE=str(trace),
        ARCADE_REPORT_MODE="live" if live else "practice",
        ARCADE_REPORT_INPUT_PRICE=str(config.input_price), ARCADE_REPORT_OUTPUT_PRICE=str(config.output_price),
        ARCADE_REPORT_REMAINING=str(remaining), ARCADE_REPORT_COMPACT_PROMPT="1" if compact else "0",
        MYSTERY_DB_PATH=str(folder / "mystery.sqlite3"), LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false", OTEL_SDK_DISABLED="true", CREWAI_DISABLE_TELEMETRY="true",
        CREWAI_TRACING_ENABLED="false", LITELLM_LOCAL_MODEL_COST_MAP="True",
        LITELLM_TELEMETRY="False",
    )
    module = "mystery.main:app" if game == "mystery" else "main:app"
    command = [str(executable), "-B", "-m", "uvicorn", module, "--host", "127.0.0.1",
               "--port", str(port), "--no-proxy-headers", "--log-level", "warning"]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    # Send raw service output to the null device. On Windows a child that outlives
    # its venv launcher can otherwise keep a temporary log file locked.
    process = subprocess.Popen(command, cwd=ROOT if game == "mystery" else ROOT / game,
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=flags)
    try:
        deadline = monotonic() + 150
        while process.poll() is None and monotonic() < deadline:
            try:
                if request(base + "/health", timeout=2)["status"] == "ok":
                    break
            except (OSError, ValueError, KeyError):
                sleep(.2)
        else:
            raise ScenarioError(f"{game} failed to start. Check its dependencies and provider settings.")
        yield base, secret, trace
    finally:
        if process.poll() is None:
            if os.name == "nt":
                try:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=flags, timeout=15)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            else:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


def read_calls(trace, offset):
    if not trace.exists():
        return [], offset
    with trace.open("rb") as source:
        source.seek(offset)
        rows = []
        while line := source.readline():
            if not line.endswith(b"\n"):
                return rows, source.tell() - len(line)
            rows.append(json.loads(line))
        return rows, source.tell()


def run_benchmark(settings, runs, limit, *, live, checkpoint=None, previous=(),
                  previous_spend=Decimal(0), group=None):
    readings, issues = list(previous), []
    known_spend = previous_spend
    completed = {(item.game, item.variant, item.run) for item in readings}
    budget_stop = False
    plan = [(game, "baseline") for game in SCENARIOS] + [("mystery", "compact_history")]
    if group:
        plan = [(game, variant) for game, variant in plan
                if group == (game if variant == "baseline" else "mystery-compact")]

    def save_progress():
        if checkpoint:
            write_checkpoint(checkpoint, readings, known_spend, issues,
                             settings=settings, limit=limit, live=live, requested=runs)

    save_progress()
    try:
        # A leftover Windows handle cannot prevent delivery of the measured results.
        with TemporaryDirectory(prefix="arcade-benchmark-", ignore_cleanup_errors=True) as scratch:
            for game, variant in plan:
                if budget_stop:
                    break
                pending = [index for index in range(1 - WARMUP_RUNS, runs + 1)
                           if (game, variant, index) not in completed]
                if not pending:
                    continue
                folder = Path(scratch) / (game + "_" + variant)
                folder.mkdir()
                try:
                    with service(game, settings[game], folder, limit - known_spend, live=live,
                                 compact=variant == "compact_history") as (base, secret, trace):
                        offset = 0
                        for index in pending:
                            reading = Reading(game, variant, index, index < 1)
                            readings.append(reading)
                            started = perf_counter()
                            settled_error = False
                            interrupted = False
                            try:
                                reading.outcome = play_one(game, SCENARIOS[game], Player(base, secret, reading))
                            except (ScenarioError, KeyError, TypeError) as exc:
                                reading.status = "failed"
                                reading.outcome = str(exc) if isinstance(exc, ScenarioError) else "Unexpected scenario response."
                                settled_error = isinstance(exc, ScenarioError) and exc.settled
                            except KeyboardInterrupt:
                                reading.status = "failed"
                                reading.outcome = "Benchmark interrupted."
                                interrupted = True
                            finally:
                                reading.elapsed_s = perf_counter() - started
                                reading.calls, offset = read_calls(trace, offset)
                            for call in reading.calls:
                                call["run"] = index
                            prices = [cost(call, settings[game]) for call in reading.calls]
                            known_spend += sum((price for price in prices if price is not None), Decimal(0))
                            if live and (any(price is None for price in prices) or
                                         (not prices and reading.status == "completed")):
                                issues.append("Stopped because a live run lacks complete provider token accounting.")
                                budget_stop = True
                            elif live and known_spend >= limit:
                                issues.append("Stopped at the configured observed spending limit.")
                                budget_stop = True
                            if reading.status != "completed":
                                issues.append(f"{game} {variant} run {index}: {reading.outcome}")
                                if interrupted or (live and not (settled_error and prices)):
                                    budget_stop = True
                            save_progress()
                            if reading.warmup or index % 5 == 0 or index == runs or reading.status != "completed" or budget_stop:
                                label = "warm-up" if reading.warmup else f"{index}/{runs}"
                                print(f"{game} {variant} {label}: {reading.status}, observed spend {known_spend:.6f} USD",
                                      flush=True)
                            if reading.status != "completed":
                                print(f"  {reading.outcome}", flush=True)
                            if budget_stop or (reading.status != "completed" and not settled_error):
                                break
                except ScenarioError as exc:
                    issues.append(str(exc))
                    print(str(exc), flush=True)
                    save_progress()
    except KeyboardInterrupt:
        issues.append("Benchmark interrupted between scenarios.")
    except (OSError, subprocess.SubprocessError):
        issues.append("A service or temporary file became unavailable during the benchmark.")
    save_progress()
    return readings, known_spend, issues


def average(values):
    return mean(values) if values else None


def summarise(game, readings, settings):
    calls = [(item.game, call) for item in readings for call in item.calls]
    actions = [action["latency_s"] for item in readings for action in item.actions]
    call_seconds = [call["latency_s"] for _, call in calls]
    game_seconds = [item.elapsed_s for item in readings]
    counts = [len(item.calls) for item in readings]
    prices = [cost(call, settings[name]) for name, call in calls]
    full_usage = bool(readings and calls) and all(price is not None for price in prices)
    game_costs = [sum((cost(call, settings[item.game]) for call in item.calls), Decimal(0))
                  for item in readings] if full_usage else []
    costs_by_step = defaultdict(Decimal)
    if full_usage:
        for (name, call), price in zip(calls, prices):
            costs_by_step[f"{name}/{call['step']}"] += price
    avg_cost = average(game_costs)
    largest = max(costs_by_step, key=costs_by_step.get) if any(costs_by_step.values()) else None
    slowest = max(calls, key=lambda pair: pair[1]["latency_s"], default=None)
    return {
        "game": game, "runs": len(readings), "completed": sum(item.status == "completed" for item in readings),
        "calls_avg": average(counts), "calls_max": max(counts, default=None),
        "call_avg_s": average(call_seconds), "call_p50_s": percentile(call_seconds, .5),
        "call_p95_s": percentile(call_seconds, .95), "action_p50_s": percentile(actions, .5),
        "action_p95_s": percentile(actions, .95), "game_avg_s": average(game_seconds),
        "game_p95_s": percentile(game_seconds, .95),
        "input_tokens_avg": average([sum(call["input_tokens"] for call in item.calls) for item in readings])
        if full_usage else None,
        "output_tokens_avg": average([sum(call["output_tokens"] for call in item.calls) for item in readings])
        if full_usage else None,
        "missing_usage_calls": sum(price is None for price in prices),
        "cost_avg_usd": float(avg_cost) if avg_cost is not None else None,
        "cost_worst_usd": float(max(game_costs)) if game_costs else None,
        "cost_100_usd": float(avg_cost * 100) if avg_cost is not None else None,
        "cost_1000_usd": float(avg_cost * 1000) if avg_cost is not None else None,
        "call_error_pct": 100 * sum(call["outcome"] != "ok" for _, call in calls) / len(calls) if calls else None,
        "call_retry_pct": 100 * sum(call["retries"] > 0 for _, call in calls) / len(calls) if calls else None,
        "most_expensive_step": largest,
        "slowest_call_step": f"{slowest[0]}/{slowest[1]['step']}" if slowest else None,
        "prompt_chars_avg": average([call["prompt_chars"] for _, call in calls if call.get("prompt_chars") is not None]),
    }


def csv_file(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def display(value, *, digits=4):
    if value is None:
        return "Unavailable"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_report(readings, settings, limit, spend, issues, *, live, requested):
    output = ROOT / "reports"
    output.mkdir(exist_ok=True)
    date = datetime.now(ARCADE_TZ).date().isoformat()
    stem = f"cost_report_{date}" + ("" if live else "_practice")
    baseline = [row for row in readings if row.variant == "baseline" and not row.warmup]
    experiment = [row for row in readings if row.variant == "compact_history" and not row.warmup]
    summaries = [summarise(game, [row for row in baseline if row.game == game], settings) for game in SCENARIOS]
    summaries.append(summarise("whole_arcade", baseline, settings))
    compact = summarise("mystery_compact_history", experiment, settings)
    summaries.append(compact)
    complete = (
        not issues and all(item["completed"] == requested for item in summaries[:3])
        and compact["completed"] == requested
        and sum(row.warmup and row.status == "completed" for row in readings) == 4 * WARMUP_RUNS
    )
    comparison = {}
    for name in ("prompt_chars_avg", "input_tokens_avg", "game_avg_s", "game_p95_s", "cost_avg_usd"):
        before, after = summaries[0][name], compact[name]
        comparison[name] = {"before": before, "after": after,
                            "difference": after - before if before is not None and after is not None else None}

    standard_sample = complete and requested == RUNS_PER_GAME
    if not standard_sample:
        tag = "partial" if not complete else f"sample_{requested}"
        stem += datetime.now(ARCADE_TZ).strftime(f"_{tag}_%H%M%S_%f")
    public_settings = public_models(settings)
    measured_calls = [call for row in readings for call in row.calls]
    usage_complete = bool(measured_calls) and all(
        call["input_tokens"] is not None and call["output_tokens"] is not None for call in measured_calls
    )
    record = {
        "date": date, "mode": "live" if live else "practice", "complete": complete,
        "requested_runs_per_game": requested, "warmups_per_variant": WARMUP_RUNS,
        "observed_spend_including_warmups_usd": float(spend), "spending_limit_usd": float(limit),
        "complete_token_reporting": usage_complete, "models": public_settings,
        "results": summaries, "experiment": comparison, "issues": issues,
    }
    summary_name = ("summary.json" if live else "summary_practice.json") if standard_sample else f"{stem}_summary.json"
    (output / summary_name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    csv_file(output / f"{stem}.csv", list(summaries[0]), summaries)

    def identify(row):
        return {"game": row.game, "variant": row.variant, "run": row.run, "warmup": row.warmup}

    runs = [{**identify(row), "latency_s": row.elapsed_s, "status": row.status,
             "outcome": row.outcome, "calls": len(row.calls)} for row in readings]
    calls = []
    actions = []
    for row in readings:
        for call in row.calls:
            price = cost(call, settings[row.game])
            calls.append({**call, **identify(row), "cost_usd": str(price) if price is not None else None})
        actions.extend({**identify(row), **item} for item in row.actions)
    csv_file(output / f"{stem}_runs.csv",
             "game variant run warmup latency_s status outcome calls".split(), runs)
    csv_file(output / f"{stem}_calls.csv",
             "game variant run warmup game_ref round step started_at ended_at latency_s input_tokens "
             "output_tokens model outcome retries prompt_chars cost_usd".split(), calls)
    csv_file(output / f"{stem}_actions.csv", "game variant run warmup action latency_s outcome".split(), actions)

    text = [
        f"# Arcade cost and latency report — {date}", "",
        "Mode **live provider**." if live else "Mode **keyless practice**. These measurements cover the local services and use zero provider tokens. They cannot estimate live model pricing or latency.",
        f"Sample **{'complete' if complete else 'partial'}**. Requested {requested} measured runs for each game plus {requested} for the Mystery experiment. One warm-up per group is excluded from the tables.",
        f"Observed spend including warm-ups and the experiment was **{spend:.8f} USD** against a {limit:.2f} USD limit.",
        "", "## Provider and pricing", "",
        "| Game | Configured provider | Configured model | Input USD / million tokens | Output USD / million tokens |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for game, entry in settings.items():
        text.append(f"| {game} | {entry.provider} | {entry.model} | {entry.input_price} | {entry.output_price} |")
    groups = (
        ("Runs completed", "completed"), ("Runs attempted", "runs"), ("Model calls per game (average)", "calls_avg"),
        ("Model calls per game (maximum)", "calls_max"), ("Call latency average (s)", "call_avg_s"),
        ("Call latency p50 (s)", "call_p50_s"), ("Call latency p95 (s)", "call_p95_s"),
        ("Player action p50 (s)", "action_p50_s"), ("Player action p95 (s)", "action_p95_s"),
        ("Whole game average (s)", "game_avg_s"), ("Whole game p95 (s)", "game_p95_s"),
        ("Average input tokens", "input_tokens_avg"), ("Average output tokens", "output_tokens_avg"),
        ("Calls without complete usage", "missing_usage_calls"),
        ("Average cost per game (USD)", "cost_avg_usd"), ("Most expensive run (USD)", "cost_worst_usd"),
        ("Estimated cost per 100 games (USD)", "cost_100_usd"), ("Estimated cost per 1,000 games (USD)", "cost_1000_usd"),
        ("Call error rate (%)", "call_error_pct"), ("Retry attempt rate (%)", "call_retry_pct"),
    )
    for item in summaries[:4]:
        text += ["", f"## {item['game'].replace('_', ' ').title()}", "", "| Measurement | Result |", "| --- | ---: |"]
        for label, key in groups:
            text.append(f"| {label} | {display(item[key], digits=8 if key.startswith('cost_') else 4)} |")
        text += ["", f"Most expensive step by total spend: {item['most_expensive_step'] or 'none measured'}.",
                 f"Slowest observed call: {item['slowest_call_step'] or 'none measured'}."]
    overall = summaries[3]
    if live and complete and overall["cost_1000_usd"] is not None:
        text += ["", f"At the measured mix of games and configured prices, 100 games would cost about "
                 f"{overall['cost_100_usd']:.2f} USD and 1,000 games would cost about {overall['cost_1000_usd']:.2f} USD."]
    elif not live:
        text += ["", "The practice model would cost 0 USD in provider charges for 100 or 1,000 games. Run the live benchmark for a paid-model estimate."]
    else:
        text += ["", "A complete live sample is required for a reliable arcade-wide estimate."]
    text += ["", "## Mystery experiment", "",
             "The same case is replayed with a two-entry dialogue history. The baseline allows up to six prior entries.",
             "", "| Measurement | Baseline | Shorter history | Change (shorter minus baseline) |",
             "| --- | ---: | ---: | ---: |"]
    for label, key in (("Prompt characters per model call", "prompt_chars_avg"), ("Average input tokens per game", "input_tokens_avg"),
                       ("Whole game average (s)", "game_avg_s"), ("Whole game p95 (s)", "game_p95_s"),
                       ("Average cost per game (USD)", "cost_avg_usd")):
        result = comparison[key]
        text.append(f"| {label} | " + " | ".join(display(result[field], digits=8 if key.startswith("cost") else 4)
                                                for field in ("before", "after", "difference")) + " |")
    text += ["", "A shorter prompt is a candidate for reduced live input-token cost. The table reports the measured difference, including any increase. The probe does not evaluate dialogue quality.",
             "", "## Method and limits", "",
             "- Latencies measure loopback service requests and entire game scenarios. Kitchen includes polling until the result is ready. Browser rendering and gateway latency are outside this measurement.",
             "- Mystery makes three interrogations, searches a room and the case files, then submits and confirms a fixed accusation. Kitchen uses the same five pantry items. Quiz plays five rounds using choice index 0.",
             "- Percentiles use the nearest-rank method. The arcade-wide table pools the three baseline samples. A retry is a call on an application-controlled retry attempt. Provider SDK retries hidden from the services are outside the count.",
             "- Costs use reported input and output tokens at the supplied flat rates. Missing usage is left blank. Charges from multiple calls already in flight can push the observed spend over the limit.",
             f"- Data files: [{stem}.csv]({stem}.csv), [{stem}_calls.csv]({stem}_calls.csv), [{stem}_actions.csv]({stem}_actions.csv), [{stem}_runs.csv]({stem}_runs.csv), and [{summary_name}]({summary_name})."]
    if issues:
        text += ["", "## Incomplete runs", "", *(f"- {issue}" for issue in issues)]
    path = output / f"{stem}.md"
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    return path, complete


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=RUNS_PER_GAME, help="Measured runs per game and comparison group")
    parser.add_argument("--live", action="store_true", help="Use live models and prices from .env")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation for keyless practice only")
    parser.add_argument("--max-spend", help="Override REPORT_SPENDING_LIMIT_USD")
    checkpoint_args = parser.add_mutually_exclusive_group()
    checkpoint_args.add_argument("--recover", type=Path, help="Export a saved checkpoint without calling any models")
    checkpoint_args.add_argument("--resume", type=Path, help="Keep completed samples and rerun only missing samples")
    parser.add_argument("--group", choices=(*SCENARIOS, "mystery-compact"),
                        help="Measure only this group and preserve previous samples when resuming")
    args = parser.parse_args(argv)
    if args.recover:
        try:
            readings, settings, limit, spend, issues, live, requested = read_checkpoint(args.recover)
        except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
            parser.error("The checkpoint could not be read.")
        path, complete = write_report(readings, settings, limit, spend, issues, live=live, requested=requested)
        print(f"{'Complete' if complete else 'Partial'} report recovered without model calls: {path}")
        return 0 if complete else 1
    if args.runs < 1:
        parser.error("--runs must be positive.")
    if args.yes and args.live:
        parser.error("Live runs require interactive spending confirmation.")
    values = dotenv_values(ROOT / ".env", encoding="utf-8-sig")
    try:
        settings = model_settings(values, live=args.live)
        limit = money(args.max_spend or values.get("REPORT_SPENDING_LIMIT_USD") or SPENDING_LIMIT_USD,
                      "REPORT_SPENDING_LIMIT_USD", positive=True)
        for game in SCENARIOS:
            service_python(game)
        if args.live and settings["quiz"].provider not in {"google", "gemini"}:
            result = subprocess.run(
                [str(service_python("quiz")), "-B", "-c",
                 "from importlib.util import find_spec; raise SystemExit(find_spec('litellm') is None)"],
                capture_output=True, timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if result.returncode:
                raise ValueError("Quiz needs the ADK-compatible LiteLLM adapter for this provider. See reports/README.md.")
    except (ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))

    previous, previous_spend = [], Decimal(0)
    if args.resume:
        try:
            saved, saved_models, saved_limit, previous_spend, _, saved_live, saved_requested = read_checkpoint(args.resume)
            if (saved_live, saved_requested, saved_limit, public_models(saved_models)) != (
                    args.live, args.runs, limit, public_models(settings)):
                parser.error("Resume requires the same mode, sample size, models, prices and spending limit.")
            if args.live and previous_spend >= limit:
                parser.error("The checkpoint has already reached its spending limit.")
            previous = [row for row in saved if row.status == "completed"]
            print(f"Resuming with {len(previous)} completed samples and {previous_spend:.6f} USD already observed.")
        except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
            parser.error("The checkpoint could not be read.")

    repeats = args.runs + WARMUP_RUNS
    print(f"{'Live' if args.live else 'Keyless practice'} benchmark with {args.runs} measured runs and "
          f"{WARMUP_RUNS} warm-up per group. Expected full-run model calls before retries or redos:")
    for game, calls in EXPECTED_CALLS.items():
        config = settings[game]
        print(f"  {game}: {calls * repeats} ({config.provider}, {config.model}; "
              f"input {config.input_price}, output {config.output_price} USD per million tokens)")
    print(f"  Mystery shorter-history comparison: {EXPECTED_CALLS['mystery'] * repeats}")
    print(f"  Total: {(sum(EXPECTED_CALLS.values()) + EXPECTED_CALLS['mystery']) * repeats}; "
          f"observed spending limit {limit} USD.")
    if not args.yes:
        try:
            answer = input("Continue? (y/n) ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in {"y", "yes"}:
            print("Benchmark cancelled.")
            return 0

    destination = ROOT / "reports" / "checkpoints"
    destination.mkdir(parents=True, exist_ok=True)
    tag = datetime.now(ARCADE_TZ).strftime("%Y%m%d_%H%M%S_%f")
    checkpoint = destination / f"benchmark_{tag}_{secrets.token_hex(4)}.json"
    print(f"Run checkpoint: {checkpoint}", flush=True)
    readings, spend, issues = run_benchmark(
        settings, args.runs, limit, live=args.live, checkpoint=checkpoint,
        previous=previous, previous_spend=previous_spend, group=args.group,
    )
    path, complete = write_report(readings, settings, limit, spend, issues, live=args.live, requested=args.runs)
    print(f"{'Complete' if complete else 'Partial'} report: {path}")
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
