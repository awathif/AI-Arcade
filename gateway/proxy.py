import re
import httpx
from fastapi import HTTPException
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse
from gateway import config
from shared.arcade import setting

from shared.logs import current_log

SERVICES = {
    "mystery": setting("MYSTERY_URL", "http://127.0.0.1:8301"),
    "kitchen": setting("KITCHEN_URL", "http://127.0.0.1:8302"),
    "quiz": setting("QUIZ_URL", "http://127.0.0.1:8303"),
}
TIMEOUT_SECONDS = float(setting("GATEWAY_TIMEOUT_SECONDS", "60"))
GAME_ID = r"[A-Za-z0-9_-]+"
ALLOWED_PATHS = {
    "mystery": {
        "GET": re.compile(rf"(?:games/{GAME_ID}|health)"),
        "POST": re.compile(
            rf"games(?:/{GAME_ID}/(?:ask|search|files|accuse|confirm|stream"
            r"|actions/(?:interrogate(?:/stream)?|search_room|consult_files|compare_alibis|accuse)))?"
        ),
    },
    "kitchen": {
        "GET": re.compile(rf"(?:orders/{GAME_ID}(?:/(?:progress|status))?|health)"),
        "POST": re.compile(r"orders"),
    },
    "quiz": {
        "GET": re.compile(rf"(?:games/{GAME_ID}|health)"),
        "POST": re.compile(rf"games(?:/{GAME_ID}/(?:next|answer|finish|finish-round))?"),
    },
}


def is_model_action(game: str, method: str, path: str) -> bool:
    if method != "POST":
        return False
    path = path.strip("/")
    if game == "kitchen":
        return path == "orders"
    if game == "quiz":
        return path == "games" or path.rsplit("/", 1)[-1] in {"next", "finish", "finish-round"}
    return path.rsplit("/", 1)[-1] in {"ask", "files", "stream", "interrogate", "consult_files"}


def allowed(game: str, path: str, method: str | None = None) -> bool:
    patterns = ALLOWED_PATHS.get(game, {})
    if method is not None:
        pattern = patterns.get(method)
        return bool(pattern and pattern.fullmatch(path.strip("/")))
    return any(pattern.fullmatch(path.strip("/")) for pattern in patterns.values())


_MYSTERY_ALIASES = {
    "ask": "actions/interrogate",
    "search": "actions/search_room",
    "files": "actions/consult_files",
    "accuse": "actions/accuse",
    "stream": "actions/interrogate/stream",
}


async def _relay_suspect_reply(response: httpx.Response, client: httpx.AsyncClient):
    try:
        async for chunk in response.aiter_bytes():
            yield chunk
    except httpx.HTTPError:
        yield b'event: error\ndata: {"message":"The suspect reply was interrupted."}\n\n'
    finally:
        await client.aclose()


async def forward(game: str, path: str, method: str, player, body, request_id: str):
    if not allowed(game, path, method):
        raise HTTPException(404, "That game action is not available.")
    path = path.strip("/")
    if game == "mystery" and path.count("/") == 2:
        parent, _, action = path.rpartition("/")
        if action in _MYSTERY_ALIASES:
            path = f"{parent}/{_MYSTERY_ALIASES[action]}"
            if action == "files" and isinstance(body, dict) and "question" in body:
                body = dict(body)
                question = body.pop("question")
                body.setdefault("query", question)
    if game == "quiz" and path.rsplit("/", 1)[-1] in {"next", "finish"}:
        path = path.rsplit("/", 1)[0] + "/finish-round"
        if body == {}:
            body = None
    streaming = game == "mystery" and path.endswith("/actions/interrogate/stream") and method == "POST"
    headers = {
        "X-Internal-Secret": config.INTERNAL_SECRET,
        "X-Player-Id": str(player.id),
        "X-Request-ID": request_id,
    }
    if public_id := getattr(player, "game_id", None):
        headers["X-Player-Game-ID"] = public_id
    if ctx := current_log():
        headers["X-Arcade-Parent-Span"] = ctx.span_id
    client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS, trust_env=False)
    relay_open = False
    try:
        request = client.build_request(
            method, f"{SERVICES[game]}/{path}",
            json=body if method not in {"GET", "HEAD"} else None,
            headers=headers,
        )
        response = await client.send(request, stream=streaming)
        if streaming:
            if response.is_success and response.headers.get("content-type", "").startswith("text/event-stream"):
                relay_open = True
                return StreamingResponse(
                    _relay_suspect_reply(response, client), media_type="text/event-stream",
                    headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
                    background=BackgroundTask(client.aclose),
                )
            await response.aread()
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "The game is taking too long. Please try again.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(503, "This game is not running right now.") from exc
    finally:
        if not relay_open:
            await client.aclose()
    if response.status_code >= 500:
        raise HTTPException(502, "The game could not finish that action.")
    if response.status_code >= 400:
        message = "The game rejected that action."
        try:
            data = response.json()
        except ValueError:
            data = None
        if isinstance(data, dict):
            detail = data.get("message") or data.get("detail")
            if isinstance(detail, str):
                message = detail[:200]
        retry_after = response.headers.get("retry-after")
        headers = {"Retry-After": retry_after} if retry_after else None
        raise HTTPException(response.status_code, message, headers=headers)
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(502, "The game returned an invalid response.") from exc
    if not isinstance(data, dict):
        raise HTTPException(502, "The game returned an invalid response.")
    return data
