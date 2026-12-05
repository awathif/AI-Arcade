from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from contextvars import copy_context
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict

from shared.arcade import load_settings, setting
from shared.game_auth import game_player
from shared.logs import bind_log_context, configure_json_logging, observe_request
from shared.model_budget import ModelBudgetError, check_model_budget, model_budget_response

from .graph import ModelReplyUnavailable
from .games import GameFinished, GameLimitExceeded, GameService, NotOwner


class CaseAction(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InterrogationInput(CaseAction):
    suspect_id: str
    question: str


class RoomSearchInput(CaseAction):
    room_id: str


class ConsultationInput(CaseAction):
    query: str


class ComparisonInput(CaseAction):
    suspect_id: str
    other_suspect_id: str


class AccusationInput(CaseAction):
    suspect_id: str
    weapon_id: str


class ConfirmationInput(CaseAction):
    confirmed: bool


def create_app(service: GameService | None = None, internal_secret: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_settings()
        configure_json_logging("mystery")
        if internal_secret is None:
            app.state.internal_secret = setting("INTERNAL_SECRET")
        if service is None:
            app.state.game_service = GameService(
                setting("MYSTERY_DB_PATH", "mystery.sqlite3"),
                provider=setting("LLM_PROVIDER", "fake"),
            )
        try:
            yield
        finally:
            if service is None:
                app.state.game_service.close()

    app = FastAPI(title="Midnight Mansion", version="1.0.0", lifespan=lifespan)
    app.add_exception_handler(ModelBudgetError, model_budget_response)
    app.state.game_service = service
    app.state.internal_secret = (internal_secret or "").strip()
    def get_service() -> GameService:
        return app.state.game_service

    def gateway_player(request: Request) -> str:
        expected = app.state.internal_secret
        if not expected:
            raise HTTPException(status_code=503, detail="Gateway credentials are not configured.")
        return game_player(request, env={"INTERNAL_SECRET": expected})

    @app.middleware("http")
    async def no_store_private_responses(request: Request, call_next):
        response = await observe_request(request, call_next, "mystery", internal_env={"INTERNAL_SECRET": app.state.internal_secret})
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(NotOwner)
    async def not_owner(_: Request, exc: NotOwner):
        del exc
        return JSONResponse(status_code=404, content={"detail": "Game not found."})

    @app.exception_handler(GameLimitExceeded)
    async def question_limit(_: Request, exc: GameLimitExceeded):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(GameFinished)
    async def finished(_: Request, exc: GameFinished):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ModelReplyUnavailable)
    async def model_unavailable(_: Request, exc: ModelReplyUnavailable):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    async def invalid_move(_: Request, exc: ValueError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "midnight-mansion"}

    @app.post("/games", status_code=201)
    def new_game(player_id: str = Depends(gateway_player)):
        game = get_service().new_game(player_id)
        bind_log_context(game_id=game.get("id") or game.get("game_id"))
        return game

    @app.get("/games/{game_id}")
    def get_game(game_id: str, player_id: str = Depends(gateway_player)):
        return get_service().get_game(game_id, player_id)

    @app.post("/games/{game_id}/actions/interrogate")
    def interrogate(game_id: str, payload: InterrogationInput, player_id: str = Depends(gateway_player)):
        return get_service().act(game_id, player_id, "interrogate", **payload.model_dump())

    @app.post("/games/{game_id}/actions/search_room")
    def search_room(game_id: str, payload: RoomSearchInput, player_id: str = Depends(gateway_player)):
        return get_service().act(game_id, player_id, "search_room", **payload.model_dump())

    @app.post("/games/{game_id}/actions/consult_files")
    def consult_files(game_id: str, payload: ConsultationInput, player_id: str = Depends(gateway_player)):
        return get_service().act(game_id, player_id, "consult_files", **payload.model_dump())

    @app.post("/games/{game_id}/actions/compare_alibis")
    def compare_alibis(game_id: str, payload: ComparisonInput, player_id: str = Depends(gateway_player)):
        return get_service().act(game_id, player_id, "compare_alibis", **payload.model_dump())

    @app.post("/games/{game_id}/actions/accuse")
    def accuse(game_id: str, payload: AccusationInput, player_id: str = Depends(gateway_player)):
        return get_service().act(game_id, player_id, "accuse", **payload.model_dump())

    @app.post("/games/{game_id}/actions/interrogate/stream")
    def stream_interrogation(
        game_id: str,
        payload: InterrogationInput,
        player_id: str = Depends(gateway_player),
    ):
        game_service = get_service()
        game_service.validate_interrogation(
            game_id, player_id, payload.suspect_id, payload.question
        )
        if game_service.provider != "fake":
            check_model_budget(player_id)
        tokens = game_service.stream_interrogation(
            game_id, player_id, payload.suspect_id, payload.question
        )

        context = copy_context()

        async def events():
            loop = asyncio.get_running_loop()
            worker = ThreadPoolExecutor(max_workers=1)
            end = object()
            try:
                while (token := await loop.run_in_executor(worker, context.run, next, tokens, end)) is not end:
                    yield "data: " + json.dumps({"token": token}, ensure_ascii=False) + "\n\n"
                yield "event: done\ndata: {}\n\n"
            except ModelBudgetError as exc:
                error = {"message": str(exc), "code": exc.status_code, "retry_after": exc.retry_after}
                yield "event: error\ndata: " + json.dumps(error) + "\n\n"
            except Exception:
                error = {"message": "Suspect reply failed; retry the action."}
                yield "event: error\ndata: " + json.dumps(error) + "\n\n"
            finally:
                # Finish and close the graph on the same thread that owns its checkpoint lock.
                worker.submit(context.run, tokens.close)
                worker.shutdown(wait=False)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.post("/games/{game_id}/confirm")
    def confirm(
        game_id: str,
        payload: ConfirmationInput,
        player_id: str = Depends(gateway_player),
    ):
        return get_service().confirm(game_id, player_id, payload.confirmed)

    return app


app = create_app()


def run() -> None:
    import uvicorn

    load_settings()
    uvicorn.run(app, host="127.0.0.1", port=int(setting("MYSTERY_PORT", "8301")))


if __name__ == "__main__":
    run()
