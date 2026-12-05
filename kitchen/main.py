from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from crew import model_options
from jobs import JobBusy, JobManager
from rules import BadOrder, clean_allergies, clean_ingredients
from shared.arcade import is_fake, load_settings, setting
from shared.game_auth import from_gateway
from shared.logs import bind_log_context, configure_json_logging, observe_request
from shared.model_budget import ModelBudgetError, check_model_budget, model_budget_response

@asynccontextmanager
async def lifespan(_: FastAPI):
    load_settings()
    configure_json_logging("kitchen")
    setting("INTERNAL_SECRET")
    if not is_fake():
        model_options()
    yield


app = FastAPI(title="Fridge Wars Kitchen Service", version="1.0.0", lifespan=lifespan)
app.add_exception_handler(ModelBudgetError, model_budget_response)
manager = JobManager()


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ingredients: list[str] = Field(min_length=1, max_length=100)
    allergies: list[str] = Field(default_factory=list, max_length=30)
    servings: int = Field(default=2, ge=1, le=12)


@app.middleware("http")
async def private_responses(request, call_next):
    response: Response = await observe_request(request, call_next, "kitchen")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health():
    return {"status": "ok", "service": "kitchen"}


@app.post("/orders", status_code=status.HTTP_202_ACCEPTED)
def create_order(order: OrderRequest, player_id: str = Depends(from_gateway)):
    try:
        ingredients = clean_ingredients(order.ingredients)
        allergies = clean_allergies(order.allergies)
    except BadOrder as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not is_fake():
        check_model_budget(player_id)
    try:
        job_id = manager.submit(player_id, ingredients, allergies, order.servings)
    except JobBusy:
        raise HTTPException(status_code=409, detail="A cooking job is already running for this player.") from None
    bind_log_context(game_id=job_id)
    return {"job_id": job_id, "status": "queued", "status_url": f"/orders/{job_id}"}


@app.get("/orders/{job_id}/progress", include_in_schema=False)
@app.get("/orders/{job_id}/status", include_in_schema=False)
@app.get("/orders/{job_id}")
def get_order(job_id: str, player_id: str = Depends(from_gateway)):
    job = manager.get(job_id, player_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Cooking job not found.")
    return job
