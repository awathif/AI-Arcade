import os
from collections.abc import Mapping

DEFAULTS = {
    "LLM_PROVIDER": "fake",
    "LLM_MODEL": "fake",
    "LLM_API_KEY": "",
    "LLM_BASE_URL": "",
}


def load_settings() -> None:
    if os.getenv('ARCADE_PLAYER') == '1':
        return
    from dotenv import find_dotenv, load_dotenv

    load_dotenv(find_dotenv(usecwd=True))


def setting(name: str, default=None, env=None) -> str:
    source = os.environ if env is None else env
    value = str(source.get(name, "")).strip()
    if value:
        return value
    if default is not None:
        return default
    raise RuntimeError(f"{name} is not set. Add it to .env")


def llm_settings(env=None, *, default_model="fake") -> dict[str, str]:
    defaults = {**DEFAULTS, "LLM_MODEL": default_model}
    return {name: setting(name, default, env) for name, default in defaults.items()}


def validate_model_provider(*providers: str, provider: str | None = None,
                            key_alias: str | None = None) -> str:
    selected = (provider or setting("LLM_PROVIDER", DEFAULTS["LLM_PROVIDER"])).strip().lower()
    if selected == "fake":
        return selected
    if selected not in providers:
        supported = ", ".join(("fake", *providers))
        raise RuntimeError(f"LLM_PROVIDER must be one of: {supported}")
    model_key(key_alias)
    return selected


def model_key(alias: str | None = None) -> str:
    if alias:
        return setting("LLM_API_KEY", setting(alias, "")) or setting("LLM_API_KEY")
    return setting("LLM_API_KEY")


def is_fake(env=None) -> bool:
    return llm_settings(env)["LLM_PROVIDER"].lower() == "fake"


def require_internal(headers: Mapping[str, str], env=None) -> str:
    import hmac

    expected = setting("INTERNAL_SECRET", "", env=env)
    supplied = headers.get("x-internal-secret", "")
    player_id = headers.get("x-player-id", "").strip()
    if (not expected or not hmac.compare_digest(supplied.encode(), expected.encode())
            or not player_id or len(player_id) > 128 or any(ord(char) < 32 for char in player_id)):
        raise PermissionError("Only the gateway may call this.")
    return player_id
