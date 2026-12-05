from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

import rules
from engine import Game, GameStateError
from llm import validate_quiz_model
from shared.arcade import load_settings, setting
from shared.game_auth import from_gateway
from shared.logs import bind_log_context, configure_json_logging, observe_request
from shared.model_budget import ModelBudgetError, model_budget_response, model_player


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_settings()
    configure_json_logging("quiz")
    setting("INTERNAL_SECRET")
    validate_quiz_model()
    yield

app = FastAPI(title="Quiz Showdown", version="1.0.0", lifespan=lifespan)
app.add_exception_handler(ModelBudgetError, model_budget_response)
GAMES: dict[str, Game] = {}


class GameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewGame(GameRequest):
    topic: str = Field(min_length=2, max_length=40)


class RoundRequest(GameRequest):
    round_number: int = Field(ge=1, le=rules.ROUNDS, strict=True)


class AnswerRequest(RoundRequest):
    choice: int = Field(ge=0, le=3, strict=True)


@app.middleware("http")
async def no_store(response_request: Request, call_next):
    response: Response = await observe_request(response_request, call_next, "quiz")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(GameStateError)
@app.exception_handler(rules.BadMove)
async def game_error(_request: Request, error: Exception) -> Response:
    return Response(
        content=__import__("json").dumps({"detail": str(error)}),
        status_code=400,
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "quiz"}


@app.post("/games", status_code=201)
def create_game(
    request: NewGame,
    player: str = Depends(from_gateway),
) -> dict:
    try:
        with model_player(player):
            game = Game(topic=request.topic, players=[player])
    except (rules.BadMove, GameStateError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    GAMES[game.id] = game
    bind_log_context(game_id=game.id)
    return game.view(player)


def owned_game(game_id: str, player: str) -> Game:
    game = GAMES.get(game_id)
    if game is None or player not in game.players:
        raise HTTPException(status_code=404, detail="Game not found.")
    return game


@app.get("/games/{game_id}")
def get_game(game_id: str, player: str = Depends(from_gateway)) -> dict:
    return owned_game(game_id, player).view(player)


@app.post("/games/{game_id}/answer")
def submit_answer(
    game_id: str,
    request: AnswerRequest,
    player: str = Depends(from_gateway),
) -> dict:
    game = owned_game(game_id, player)
    try:
        game.answer(player, request.choice, round_number=request.round_number)
        return game.view(player)
    except GameStateError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.post("/games/{game_id}/finish-round")
def finish_round(game_id: str, request: RoundRequest | None = None,
                 player: str = Depends(from_gateway)) -> dict:
    game = owned_game(game_id, player)
    try:
        with model_player(player):
            game.finish_round(request.round_number if request else None)
            return game.view(player)
    except GameStateError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
