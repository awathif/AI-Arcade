import json
from types import SimpleNamespace

import pytest
from google.genai import types
from harness.guard import never_in

from llm import ADKModel
from models import PANEL_NAMES


def test_adk_practice_runs_writer_and_public_panel_without_a_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_API_KEY", " ")
    monkeypatch.setenv("GOOGLE_API_KEY", " ")
    from quiz_agents.agent import panel_workflow

    model = ADKModel()
    written = model.write_question("science")
    public = {"question": written.question, "options": written.options}
    marker = "the answer is on the host's card"
    model_input = {**public, "correct": written.correct, "unrelated": marker}
    with pytest.raises(AssertionError, match="Private data"):
        never_in(json.dumps(model_input), ['"correct":', marker])
    workflow = panel_workflow(model_input)

    for member in workflow.sub_agents:
        assert member.include_contents == "none"
        never_in(member.instruction, ['"correct":', marker])
        assert json.loads(member.instruction.split("PUBLIC QUESTION ONLY:\n")[1]) == public

    answers = model.run_panel(model_input)
    assert set(answers) == set(PANEL_NAMES)
    assert all(0 <= answer.choice < 4 for answer in answers.values())


def test_live_panel_retries_only_invalid_contestants(monkeypatch):
    from shared.fake_model import fake_reply

    monkeypatch.setenv("LLM_PROVIDER", "fake")
    question = fake_reply("quiz")
    batches = []

    def attempt(workflow, user_id, text):
        names = [member.name for member in workflow.sub_agents]
        batches.append(names)
        return [
            SimpleNamespace(author=name, content=types.Content(parts=[
                types.Part(text=json.dumps({"choice": 99 if len(batches) == 1 and name == "host" else 0}))
            ]))
            for name in names
        ]

    model = ADKModel()
    monkeypatch.setattr(model, "_run", attempt)
    assert set(model.run_panel(question)) == set(PANEL_NAMES)
    assert batches == [list(PANEL_NAMES), ["host"]]


def test_adk_timeout_stops_panel_safely(monkeypatch):
    from shared.fake_model import fake_reply

    monkeypatch.setenv("LLM_PROVIDER", "fake")
    attempts = []

    def timed_out(*args, **kwargs):
        attempts.append(True)
        raise TimeoutError

    model = ADKModel()
    monkeypatch.setattr(model, "_run", timed_out)
    assert model.run_panel(fake_reply("quiz")) == {}
    assert len(attempts) == 1
