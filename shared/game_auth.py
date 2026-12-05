from fastapi import HTTPException, Request

from shared.arcade import require_internal


def from_gateway(request: Request) -> str:
    return game_player(request)


def game_player(request: Request, *, env=None) -> str:
    try:
        return require_internal(request.headers, env)
    except PermissionError as exc:
        raise HTTPException(403, "Only the gateway may call this service.") from exc
