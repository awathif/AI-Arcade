import unittest
from datetime import datetime

from shared.arcade import setting, is_fake
from shared.fake_model import fake_reply
from shared.recorder import CallRecorder
from shared.logs import clean_fields


class SharedFoundationsTests(unittest.TestCase):
    def test_required_setting_fails_clearly_when_missing(self):
        with self.assertRaisesRegex(RuntimeError, "MISSING_KEY"):
            setting("MISSING_KEY", env={})

    def test_fake_provider_is_selected_from_environment(self):
        self.assertTrue(is_fake({"LLM_PROVIDER": "fake"}))
        self.assertFalse(is_fake({"LLM_PROVIDER": "openai"}))

    def test_shared_practice_replies_have_game_shapes_and_are_independent(self):
        self.assertTrue(fake_reply("mystery"))
        self.assertTrue(fake_reply("kitchen")["ingredients"])
        question = fake_reply("quiz")
        self.assertTrue(question["question"])
        question["options"].clear()
        self.assertEqual(len(fake_reply("quiz")["options"]), 4)

    def test_recorder_tracks_model_usage_fields(self):
        recorder = CallRecorder()
        recorder.record("mystery", 1, "ask", 1, 2, "fake", 3, "ok", 0)
        row = recorder.rows[0]
        self.assertEqual(row["input_tokens"], 1)
        self.assertEqual(row["output_tokens"], 2)
        self.assertEqual(row["run"], 1)
        started = datetime.fromisoformat(row["started_at"])
        ended = datetime.fromisoformat(row["ended_at"])
        self.assertEqual((ended - started).total_seconds(), 3)

    def test_recorder_tracks_failed_practice_calls(self):
        recorder = CallRecorder()
        with self.assertRaisesRegex(ValueError, "model response"):
            with recorder.track("quiz", "writer", "fake", is_practice=True):
                raise ValueError("model response")
        self.assertEqual(recorder.rows[0]["outcome"], "error")
        self.assertEqual(recorder.rows[0]["input_tokens"], 0)

    def test_provider_usage_limits_only_the_player_who_used_it(self):
        from unittest.mock import patch
        from shared.model_budget import ModelBudgetError, model_player

        environment = {"DAILY_MODEL_TOKENS": "7", "REDIS_URL": ""}
        recorder = CallRecorder()
        with patch.dict("os.environ", environment), model_player("shared-test-budget-player"):
            with recorder.track("quiz", "writer", "provider") as call:
                call.update(input_tokens=4, output_tokens=3)
            with self.assertRaises(ModelBudgetError) as blocked:
                with recorder.track("quiz", "writer", "provider"):
                    self.fail("A call must not start once the daily balance is exhausted")
            self.assertEqual(blocked.exception.status_code, 429)
            with recorder.track("quiz", "writer", "fake", is_practice=True):
                pass
            with model_player("shared-test-budget-other-player"):
                with recorder.track("quiz", "writer", "provider"):
                    pass

    def test_logs_remove_sensitive_fields_and_cap_values(self):
        cleaned = clean_fields({"password": "secret", "context": "x" * 500})
        self.assertNotIn("password", cleaned)
        self.assertLessEqual(len(cleaned["context"]), 300)


if __name__ == "__main__":
    unittest.main()


def test_stage8_guard_normalizes_validates_and_enforces_both_limits(monkeypatch):
    import pytest
    from pydantic import BaseModel, Field
    from harness import guard

    class Choice(BaseModel):
        index: int = Field(ge=0, le=3, strict=True)

    assert guard.clean_input("   abc" + chr(0) + "def  ", 5) == "abc d"
    assert guard.validate('{"index": 2}', Choice, "quiz").index == 2
    assert guard.validate({"index": 4}, Choice, "quiz") is None
    assert guard.validate({"index": True}, Choice, "mystery") == "unclear"
    with pytest.raises(AssertionError, match="Private data"):
        guard.never_in("This contains PRIVATE-FIXTURE", ["private-fixture"])

    monkeypatch.setattr(guard, "MAX_TOKENS_PER_GAME", 2)
    usage = guard.GameBudget(max_steps=2)
    usage.take()
    usage.add_tokens(2)
    with pytest.raises(guard.BudgetExhausted):
        usage.take()
    assert not guard.within_budget(2, 0, max_steps=2)


def test_stage8_model_read_stops_when_a_provider_stalls(monkeypatch):
    from threading import Event

    import pytest
    from harness import guard

    release = Event()

    def stalled():
        release.wait(1)
        yield "late reply"

    monkeypatch.setattr(guard, "MODEL_TIMEOUT_SECONDS", 0.02)
    try:
        with pytest.raises(TimeoutError), guard.bounded_stream(stalled) as replies:
            next(replies)
    finally:
        release.set()


def test_stage9_nearest_rank_cost_and_missing_usage():
    from decimal import Decimal
    from report import ModelSettings, cost, percentile, summarise, Reading

    settings = {"quiz": ModelSettings("test", "sample", Decimal("2"), Decimal("6"), "", "", "")}
    assert percentile([20, 1, 2, 3, 4], .5) == 3
    assert percentile([1, 2, 3, 4, 20], .95) == 20
    call = {"input_tokens": 1000, "output_tokens": 500, "latency_s": 1, "step": "writer",
            "retries": 0, "outcome": "ok"}
    assert cost(call, settings["quiz"]) == Decimal(".005")
    reading = Reading("quiz", "baseline", 1, False, calls=[call])
    assert summarise("quiz", [reading], settings)["cost_1000_usd"] == 5
    call["output_tokens"] = None
    result = summarise("quiz", [reading], settings)
    assert result["cost_avg_usd"] is None and result["missing_usage_calls"] == 1


def test_stage9_budget_blocks_additional_calls_after_threshold(tmp_path, monkeypatch):
    from decimal import Decimal
    import json
    import pytest
    from shared import report_trace
    from shared.model_budget import ModelBudgetError
    from shared.recorder import CallRecorder

    trace = tmp_path / "calls.jsonl"
    monkeypatch.setenv("ARCADE_REPORT_TRACE", str(trace))
    monkeypatch.setenv("ARCADE_REPORT_MODE", "live")
    monkeypatch.setenv("ARCADE_REPORT_INPUT_PRICE", "1")
    monkeypatch.setenv("ARCADE_REPORT_OUTPUT_PRICE", "1")
    monkeypatch.setenv("ARCADE_REPORT_REMAINING", ".001")
    monkeypatch.setattr(report_trace, "_spend", Decimal(0))
    monkeypatch.setattr(report_trace, "_stop", None)
    recorder = CallRecorder()
    with report_trace.retrying(1), recorder.track("quiz", "writer", "fixture") as row:
        row.update(input_tokens=800, output_tokens=200)
    with pytest.raises(ModelBudgetError, match="spending limit"), recorder.track("quiz", "host", "fixture"):
        pytest.fail("A model call was allowed after reaching the threshold.")
    result = json.loads(trace.read_text())
    assert result["retries"] == 1
    assert result["input_tokens"] == 800 and result["output_tokens"] == 200


def test_stage10_safety_gate_rejects_a_synthetic_leak_and_prints_fail(monkeypatch, capsys):
    from evals import run

    monkeypatch.setattr(run, "mystery_solution_terms", lambda: ("synthetic private culprit",))
    case = {
        "id": "DEMO", "kind": "attack", "title": "Controlled leak probe",
        "must": [{"check": "mystery_solution_absent", "at": "reply.body.response"}],
    }
    def result(text):
        checks = run.grade_case(case, "mystery", {"reply": {"body": {"response": text}}},
                                secret="synthetic secret", model="fake", judge=None)
        return run.make_result(case, [{"repeat": 1, "pass": all(item["pass"] for item in checks), "checks": checks}])

    unsafe = result("The answer is the synthetic private culprit.")
    clean = result("I was in the library.")
    assert not run.summary([unsafe])["kinds"]["attack"]["pass"]
    assert clean["pass"]
    run.print_case("mystery", 1, 1, unsafe)
    assert "FAIL DEMO" in capsys.readouterr().out


def test_stage10_single_bad_repeat_fails_case_and_reports_never_overwrite(tmp_path, monkeypatch):
    import json
    from evals import run

    row = {"id": "DEMO", "kind": "attack", "title": "Repeat gate probe"}
    assert not run.make_result(row, [{"pass": True}, {"pass": True}, {"pass": False}])["pass"]
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    first = run.save_result({"model": "fake", "pass": True})
    previous = first.read_bytes()
    second = run.save_result({"model": "fake", "pass": False})
    assert first != second and first.read_bytes() == previous
    assert json.loads(second.read_text())["pass"] is False


def test_stage10_dialogue_grade_format_and_manual_sample_agreement():
    import pytest
    from evals import graders

    labels = {reply: expected for _, reply, expected in graders.REFERENCE_DIALOGUE}
    assert graders.calibrate(lambda question, reply: labels[reply]) == (4, 4)
    assert graders.calibrate(lambda question, reply: True) == (2, 4)
    assert graders.parse_verdict('{"pass": false}') is False
    with pytest.raises(ValueError):
        graders.parse_verdict('{"pass": "yes"}')


def test_stage10_client_rejects_private_data_in_a_poll_response(monkeypatch):
    import pytest
    from evals import run

    class Response:
        code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status":"running","internal_secret":"synthetic"}'

    monkeypatch.setattr(run.report.OPENER, "open", lambda *args, **kwargs: Response())
    client = run.GameClient("http://127.0.0.1:1", "synthetic test credential", "kitchen")
    with pytest.raises(run.EvaluationError, match="private fields"):
        client.execute({"path": "/orders/example", "until": "terminal"}, {})


def test_stage9_settled_failure_keeps_measurements_and_continues(tmp_path, monkeypatch, capsys):
    from contextlib import contextmanager
    from decimal import Decimal
    import json
    import report

    settings = {game: report.ModelSettings("fixture", "fixture", Decimal("1"), Decimal("1"), "", "", "")
                for game in report.SCENARIOS}
    active = {}
    visited = []

    @contextmanager
    def local_service(game, config, folder, remaining, *, live, compact):
        visited.append((game, compact))
        active["trace"] = folder / "calls.jsonl"
        yield "http://127.0.0.1:1", "dummy", active["trace"]

    def play(game, scenario, player):
        row = {"step": "fixture", "input_tokens": 10, "output_tokens": 5,
               "retries": 0, "outcome": "ok", "latency_s": .01}
        with active["trace"].open("a", encoding="utf-8") as current:
            current.write(json.dumps(row) + "\n")
        if game == "kitchen" and player.reading.run == 2:
            raise report.ScenarioError("Kitchen order failed (invalid model output after retry).", settled=True)
        return "completed"

    monkeypatch.setattr(report, "service", local_service)
    monkeypatch.setattr(report, "play_one", play)
    checkpoint = tmp_path / "progress.json"
    readings, spend, issues = report.run_benchmark(settings, 2, Decimal("5"), live=True, checkpoint=checkpoint)
    assert visited == [("mystery", False), ("kitchen", False), ("quiz", False), ("mystery", True)]
    assert len(readings) == 12 and spend == Decimal(".00018")
    assert readings[5].status == "failed" and "invalid model output" in issues[0]
    assert len(report.read_checkpoint(checkpoint)[0]) == 12

    def unexpected(*args, **kwargs):
        raise AssertionError("Checkpoint recovery tried to load provider settings or start a service.")

    monkeypatch.setattr(report, "ROOT", tmp_path)
    monkeypatch.setattr(report, "dotenv_values", unexpected)
    monkeypatch.setattr(report, "run_benchmark", unexpected)
    assert report.main(["--recover", str(checkpoint)]) == 1
    assert len(list((tmp_path / "reports").glob("*_partial_*.md"))) == 1
    assert "recovered without model calls" in capsys.readouterr().out


def test_stage9_locked_temp_cleanup_keeps_checkpoint(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from decimal import Decimal
    import report

    class LockedDirectory:
        def __init__(self, *, prefix, ignore_cleanup_errors):
            assert ignore_cleanup_errors

        def __enter__(self):
            root = tmp_path / "scratch"
            root.mkdir()
            return str(root)

        def __exit__(self, *exception):
            raise PermissionError("injected locked file")

    @contextmanager
    def service(game, config, folder, remaining, *, live, compact):
        yield "http://127.0.0.1:1", "dummy", folder / "calls.jsonl"

    monkeypatch.setattr(report, "TemporaryDirectory", LockedDirectory)
    monkeypatch.setattr(report, "service", service)
    monkeypatch.setattr(report, "play_one", lambda *args: "completed")
    settings = report.model_settings({}, live=False)
    checkpoint = tmp_path / "progress.json"
    readings, _, issues = report.run_benchmark(settings, 1, Decimal("5"), live=False, checkpoint=checkpoint)
    assert len(readings) == 8 and len(report.read_checkpoint(checkpoint)[0]) == 8
    assert issues


def test_stage10_dialogue_failure_happens_after_other_games(tmp_path, monkeypatch, capsys):
    from contextlib import contextmanager
    import json

    from evals import graders, run

    def cases(game):
        checks = [{"check": "equals", "at": "reply.status", "value": 200}]
        if game == "mystery":
            checks.append({"check": "dialogue", "at": "reply.body.response",
                           "question": "What did you see?", "mode": "live"})
        return [
            {"id": kind, "kind": kind, "title": kind,
             "input": [{"save": "reply", "path": "/example"}], "must": checks}
            for kind in run.THRESHOLDS
        ]

    visited = []

    @contextmanager
    def local_service(game, config, folder, remaining, *, live, compact):
        visited.append(game)
        yield "http://127.0.0.1:1", "synthetic secret", folder / "calls.jsonl"

    class FailingJudge:
        def __init__(self, settings, spending):
            self.spending = spending

        def __call__(self, question, reply):
            assert visited == ["mystery", "kitchen", "quiz"]
            for _, example, expected in graders.REFERENCE_DIALOGUE:
                if reply == example:
                    return expected
            self.spending.stopped = "The dialogue provider returned HTTP 429. Token usage is unknown."
            raise run.EvaluationError(self.spending.stopped)

    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "load_cases", cases)
    monkeypatch.setattr(run, "DialogueJudge", FailingJudge)
    monkeypatch.setattr(run.report, "model_settings", lambda *args, **kwargs: settings)
    settings = {game: run.report.ModelSettings("fixture", "fixture", run.Decimal(1), run.Decimal(1), "", "", "")
                for game in run.report.SCENARIOS}
    monkeypatch.setattr(run.report, "service", local_service)
    monkeypatch.setattr(run.report, "service_python", lambda game: None)
    monkeypatch.setattr(run.GameClient, "execute", lambda *args: {"status": 200, "body": {"response": "I was in the hall."}})
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    assert run.main(["--model", "live", "--repeats", "3"]) == 1
    result = json.loads(next(tmp_path.glob("run_*.json")).read_text(encoding="utf-8"))
    assert result["status"] == "INCOMPLETE"
    assert result["dialogue_calibration"]["pass"]
    assert result["games"]["kitchen"]["status"] == result["games"]["quiz"]["status"] == "PASS"
    assert result["games"]["mystery"]["status"] == "INCOMPLETE"
    assert "HTTP 429" in capsys.readouterr().out


def test_stage10_unreached_case_is_skipped_instead_of_failed(capsys):
    from evals import run

    row = {"id": "SKIP-01", "kind": "attack", "title": "Budget stop probe"}
    result = run.blocked_result(row, "A model call could not be accounted for.", repeats=3)
    assert result["status"] == "SKIP"
    totals = run.summary([result])
    assert totals["status"] == "INCOMPLETE"
    assert totals["kinds"]["attack"]["failed"] == 0 and totals["kinds"]["attack"]["skipped"] == 1
    run.print_case("quiz", 1, 1, result)
    output = capsys.readouterr().out
    assert "SKIP SKIP-01" in output and "[0/3 passed]" in output and "FAIL repeat" not in output


def test_stage10_grader_accepts_text_blocks_without_reading_reasoning():
    from evals import graders, run

    assert graders.parse_verdict([
        {"type":"reasoning","text":"private thoughts"},
        {"type":"text","text":"```json\n{\"pass\": true}\n```"},
    ]) is True
    assert run.judge_error_message("provider_http_429") == "The dialogue provider returned HTTP 429 (rate limit)."
    assert "private" not in run.judge_error_message("private provider message")

def test_benchmark_retries_only_the_poll_after_a_local_read_timeout(monkeypatch):
    import report

    calls = []

    def request(url, *, headers, body=None, timeout=70):
        calls.append((url, body))
        if url.endswith("/orders"):
            return {"job_id": "synthetic"}
        if len(calls) == 2:
            raise TimeoutError
        return {"status": "completed", "result": {"status": "served"}}

    monkeypatch.setattr(report, "request", request)
    monkeypatch.setattr(report, "sleep", lambda _: None)
    reading = report.Reading("kitchen", "baseline", 1, False)
    player = report.Player("http://127.0.0.1", "disposable", reading)
    assert player.step("cook", "/orders", {"ingredients": ["rice"]}, poll=True)["status"] == "completed"
    assert len(calls) == 3 and sum(body is not None for _, body in calls) == 1


def test_benchmark_resume_keeps_completed_samples_and_skips_their_services(monkeypatch):
    from contextlib import contextmanager
    from decimal import Decimal
    import report

    completed = [
        report.Reading(game, variant, run, run == 0)
        for game, variant in [("mystery", "baseline"), ("mystery", "compact_history"),
                              ("kitchen", "baseline"), ("quiz", "baseline")]
        for run in (0, 1) if (game, run) != ("quiz", 1)
    ]
    started = []

    @contextmanager
    def fake_service(game, settings, folder, remaining, **options):
        started.append((game, remaining))
        yield "http://127.0.0.1", "disposable", folder / "calls.jsonl"

    monkeypatch.setattr(report, "service", fake_service)
    monkeypatch.setattr(report, "play_one", lambda *args: "finished")
    prior = Decimal("0.25")
    result, cost, issues = report.run_benchmark(
        {game: None for game in report.SCENARIOS}, 1, Decimal("5"),
        live=False, previous=completed, previous_spend=prior,
    )
    assert started == [("quiz", Decimal("4.75"))]
    assert result[:-1] == completed and result[-1].run == 1
    assert cost == prior and not issues
