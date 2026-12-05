from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage

from harness.guard import MODEL_TIMEOUT_SECONDS
from shared.arcade import llm_settings, setting
from shared.fake_model import fake_reply


FAKE_REPLY = fake_reply("mystery")


class ChatModel(Protocol):
    def invoke(self, prompt: str) -> BaseMessage: ...
    def stream(self, prompt: str) -> Iterator[BaseMessage]: ...


class FakeChatModel:
    """Deterministic offline model. It never reads keys or makes network calls."""

    model_name = "midnight-mansion-fake"

    def invoke(self, prompt: str) -> AIMessage:
        if "<passages>" in prompt:
            return AIMessage(content="Review the matching case passages for evidence.")
        return AIMessage(content=FAKE_REPLY)

    def stream(self, prompt: str) -> Iterator[AIMessageChunk]:
        del prompt
        words = FAKE_REPLY.split(" ")
        for index, word in enumerate(words):
            suffix = " " if index < len(words) - 1 else ""
            yield AIMessageChunk(content=word + suffix)


def get_chat_model(provider: str | None = None) -> ChatModel:
    provider = (provider or setting("LLM_PROVIDER", "fake")).strip().lower()
    if provider == "fake":
        return FakeChatModel()
    provider = {"openai-compatible": "openai", "google": "google_genai"}.get(provider, provider)
    config = llm_settings(default_model="gpt-4o-mini" if provider == "openai" else "")
    model = config["LLM_MODEL"]
    options = {}
    if provider != "ollama":
        options["api_key"] = setting("LLM_API_KEY")
    if not model or model == "fake":
        raise RuntimeError("Set LLM_MODEL in .env to the selected provider's model name.")
    if config["LLM_BASE_URL"]:
        options["base_url"] = config["LLM_BASE_URL"]
    if provider == "openai":
        options.update(stream_usage=True, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)
    elif provider == "anthropic":
        options.update(timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)

    elif provider == "ollama":
        options["client_kwargs"] = {"timeout": MODEL_TIMEOUT_SECONDS}

    try:
        return init_chat_model(model, model_provider=provider, **options)
    except ImportError:
        raise RuntimeError(
            f"Install the LangChain chat integration for LLM_PROVIDER={provider} in the Mystery environment."
        ) from None
    except (TypeError, ValueError):
        raise RuntimeError("Check LLM_PROVIDER, LLM_MODEL and the provider options in .env.") from None
