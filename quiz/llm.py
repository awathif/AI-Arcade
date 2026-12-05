from __future__ import annotations

import asyncio
from contextvars import copy_context
import uuid
from importlib.util import find_spec
from typing import Any

from harness import guard
from harness.guard import BudgetExhausted, validate
from models import GeneratedQuestion, PANEL_NAMES, PanelAnswer
from shared.arcade import llm_settings, model_key
from shared.fake_model import fake_reply
from shared.model_budget import ModelBudgetError
from shared.report_trace import retrying
from shared.recorder import CALLS


def practice_panel_choice(name: str, options: list[str]) -> int:
    # Pick using only the four public choices, with a stable preference for each role.
    preference = PANEL_NAMES.index(name) % len(options)
    return options.index(sorted(options, key=str.casefold)[preference])


class FakeModel:
    """Local deterministic model; no network or API key is used."""

    def __init__(self):
        self._round_index = 0

    def write_question(self, topic: str) -> GeneratedQuestion:
        del topic  # Practice uses a curated bank independent of the requested topic.
        with CALLS.track("quiz", "question_writer", "fake", is_practice=True):
            question = GeneratedQuestion.from_mapping(fake_reply("quiz", round_index=self._round_index))
            self._round_index += 1
            return question

    def answer_panel(self, name: str, question: dict[str, Any]) -> dict[str, Any]:
        with CALLS.track("quiz", name, "fake", is_practice=True):
            choice = practice_panel_choice(name, question["options"])
            return {"choice": choice, "reason": f"{name} practice response."}

    def run_panel(self, question: dict[str, Any]) -> dict[str, PanelAnswer]:
        # Distinct calls execute concurrently, like ADK's parallel workflow.
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=len(PANEL_NAMES)) as pool:
            futures = {
                name: pool.submit(copy_context().run, self.answer_panel, name, question)
                for name in PANEL_NAMES
            }
            valid = {}
            for name, future in futures.items():
                try:
                    valid[name] = PanelAnswer.from_mapping(future.result())
                except BudgetExhausted:
                    continue
            return valid


class ADKModel:
    """Google ADK-backed model. Writer and panel use separate sessions."""

    def __init__(self) -> None:
        try:
            import google.adk  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("Install google-adk to use a live Quiz model.") from exc

    @staticmethod
    def _run(agent: Any, user_id: str, text: str) -> list[Any]:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        async def execute() -> list[Any]:
            app_name = "quiz_showdown"
            sessions = InMemorySessionService()
            session_id = uuid.uuid4().hex
            await sessions.create_session(
                app_name=app_name, user_id=user_id, session_id=session_id
            )
            runner = Runner(agent=agent, app_name=app_name, session_service=sessions)
            content = types.Content(role="user", parts=[types.Part(text=text)])
            events = []
            async for event in runner.run_async(
                user_id=user_id, session_id=session_id, new_message=content
            ):
                events.append(event)
            return events

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(asyncio.wait_for(execute(), timeout=min(14, guard.MODEL_TIMEOUT_SECONDS)))
        raise RuntimeError("ADK model calls must run outside an active event loop.")

    @staticmethod
    def _text(event: Any) -> str:
        content = getattr(event, "content", None)
        parts = getattr(content, "parts", None) or []
        return "".join(
            part.text for part in parts if getattr(part, "text", None) and not getattr(part, "thought", False)
        )

    def write_question(self, topic: str) -> GeneratedQuestion:
        from quiz_agents.agent import question_writer

        agent = question_writer(topic)
        events = self._run(agent, user_id="writer", text="Write the requested question now.")
        for event in reversed(events):
            text = self._text(event)
            if text:
                question = validate(text, GeneratedQuestion, "quiz")
                if question is not None:
                    return question
        raise RuntimeError("Question writer did not return valid structured output.")

    def run_panel(self, question: dict[str, Any]) -> dict[str, PanelAnswer]:
        from quiz_agents.agent import panel_workflow

        result: dict[str, PanelAnswer] = {}
        for _attempt in range(2):
            missing = tuple(name for name in PANEL_NAMES if name not in result)
            if not missing:
                break
            workflow = panel_workflow(question, names=missing)
            try:
                with retrying(_attempt):
                    events = self._run(workflow, user_id="panel", text="Answer only your assigned question.")
            except (TimeoutError, BudgetExhausted, ModelBudgetError):
                break
            for event in events:
                author = str(getattr(event, "author", ""))
                if author in missing:
                    answer = validate(self._text(event), PanelAnswer, "quiz")
                    if answer is not None:
                        result[author] = answer
        return result


def quiz_provider() -> str:
    provider = llm_settings()["LLM_PROVIDER"].lower()
    return {"practice": "fake", "gemini": "google", "openai-compatible": "openai"}.get(provider, provider)


def validate_quiz_model() -> str:
    provider = quiz_provider()
    if provider == "google":
        model_key("GOOGLE_API_KEY")
    elif provider != "fake":
        if llm_settings()["LLM_MODEL"] == "fake":
            raise RuntimeError("Set LLM_MODEL to the selected provider's model name.")
        if provider != "ollama":
            model_key()
        if find_spec("litellm") is None:
            raise RuntimeError("Install ADK's LiteLLM integration for the selected Quiz provider.")
    return provider


def prepare_live_model() -> None:
    if validate_quiz_model() == "fake":
        return
    # Import and construct the adapter before reporting readiness. No model call is sent.
    from quiz_agents.agent import _recorded_model

    _recorded_model("question_writer")


def configured_model() -> FakeModel | ADKModel:
    if validate_quiz_model() == "fake":
        return FakeModel()
    return ADKModel()
