from mystery.llm import FakeChatModel, get_chat_model


def test_fake_provider_needs_no_model_key_even_with_empty_provider_setting(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    model = get_chat_model()
    assert isinstance(model, FakeChatModel)
    assert "confess" in model.invoke("Anything").content.lower()


def test_real_provider_requires_key_before_model_use(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    try:
        get_chat_model("openai")
    except RuntimeError as exc:
        assert "LLM_API_KEY" in str(exc)
    else:
        raise AssertionError("Real mode accepted a missing API key")


def test_model_adapter_uses_server_settings_for_distinct_langchain_providers(monkeypatch):
    from mystery import llm

    selected = []
    monkeypatch.setattr(llm, "init_chat_model", lambda model, **options: selected.append((model, options)))
    monkeypatch.setenv("LLM_API_KEY", "example-provider-key")
    monkeypatch.setenv("LLM_BASE_URL", " ")
    monkeypatch.setenv("LLM_MODEL", "provider-a-model")
    get_chat_model("anthropic")
    monkeypatch.setenv("LLM_MODEL", "provider-b-model")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434")
    get_chat_model("ollama")

    assert selected[0][0] == "provider-a-model"
    assert selected[0][1]["model_provider"] == "anthropic"
    assert selected[0][1]["api_key"] == "example-provider-key"
    assert selected[1] == ("provider-b-model", {
        "model_provider": "ollama", "base_url": "http://127.0.0.1:11434",
        "client_kwargs": {"timeout": 30},
    })
