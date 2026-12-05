from types import SimpleNamespace

from models import PantryReport

import crew


def test_sequential_crew_accepts_unhashable_agent_objects(monkeypatch):
    class UnhashableAgent:
        __hash__ = None

        def __init__(self):
            self.role = "inspector"

    worker = UnhashableAgent()
    output = SimpleNamespace(pydantic=PantryReport(usable=["tomato"], rejected=[]))
    seen_agents = []

    class FakeTask:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeCrew:
        def __init__(self, agents, tasks, process, verbose):
            seen_agents.extend(agents)

        def kickoff(self):
            return SimpleNamespace(tasks_output=[output])

    monkeypatch.setattr(crew, "Task", FakeTask)
    monkeypatch.setattr(crew, "Crew", FakeCrew)
    monkeypatch.setattr(crew, "Process", SimpleNamespace(sequential="sequential"))
    result = crew._run_structured([(worker, "inspect", PantryReport, [])])
    assert result == [output.pydantic]
    assert seen_agents == [worker]


def test_real_model_client_has_a_bounded_timeout(monkeypatch):
    captured = {}

    def fake_llm(**options):
        captured.update(options)
        return object()

    monkeypatch.setattr(crew, "CREWAI_AVAILABLE", True)
    monkeypatch.setattr(crew, "LLM", fake_llm)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "test-key-only")
    crew._get_llm()
    assert captured["timeout"] == 30


def test_provider_selection_is_independent_of_the_cooking_agents(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-key")
    monkeypatch.setenv("LLM_BASE_URL", " ")
    assert crew.model_options() == {
        "model": "anthropic/test-model", "timeout": 30, "api_key": "synthetic-key",
    }
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("LLM_API_KEY", " ")
    assert crew.model_options() == {
        "model": "ollama/test-model", "timeout": 30, "base_url": "http://127.0.0.1:11434",
    }


def test_provider_timeout_fails_without_retrying_the_task(monkeypatch):
    import pytest

    attempts = []

    class TimeoutCrew:
        def __init__(self, **kwargs):
            pass

        def kickoff(self):
            attempts.append(1)
            raise TimeoutError("simulated timeout")

    monkeypatch.setattr(crew, "Crew", TimeoutCrew)
    monkeypatch.setattr(crew, "Task", lambda **kwargs: object())
    monkeypatch.setattr(crew, "Process", SimpleNamespace(sequential="sequential"))
    with pytest.raises(crew.ModelUnavailable, match="timed out"):
        crew._run_structured([(object(), "inspect", PantryReport, [])])
    assert attempts == [1]
