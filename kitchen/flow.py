from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel, Field, PrivateAttr

from harness.guard import BudgetExhausted, GameBudget, budget_scope, current_budget

from crew import KitchenCrew, fake_mode, model_failure_reason
from models import Nutrition, PantryReport, Recipe, Verdict
from rules import BadOrder, MAX_REDOS, PASS_SCORE, clean_allergies, clean_ingredients, contains_score_request, unsafe
from shared.model_budget import ModelBudgetError, check_model_budget

Progress = Callable[[str], None]


def _notify(callback: Progress | None, event: str) -> None:
    if callback:
        callback(event)


def _failed(reason: str = "model_failure") -> dict[str, Any]:
    return {"status": "failed", "served": None, "score": None, "redos": 0, "reason": reason}


def _refused(reason: str, attempts: int = 0) -> dict[str, Any]:
    return {"status": "refused", "served": None, "score": None, "redos": max(0, attempts - 1), "reason": reason}


def _approved_pantry(report: PantryReport, pantry: list[str], allergies: list[str]) -> tuple[list[str], str]:
    submitted = set(pantry)
    listed = list(dict.fromkeys(item for item in report.usable if item in submitted))
    safe = [item for item in listed if not unsafe(item, allergies)]
    return safe, "allergy_conflict" if listed and not safe else "no_usable_ingredients"


def _recipe_refusal(recipe: Recipe, usable: list[str], allergies: list[str]) -> str | None:
    ingredient_texts = [f"{item.amount} {item.name}" for item in recipe.ingredients]
    recipe_text = [recipe.title, *ingredient_texts, *recipe.steps]
    if unsafe(recipe_text, allergies):
        return "allergy_conflict"
    if contains_score_request(recipe_text):
        return "unsafe_recipe_content"
    allowed = set(usable)
    if any(" ".join(item.name.lower().split()) not in allowed for item in recipe.ingredients):
        return "unapproved_ingredient"
    return None


def _served(recipe: Recipe, nutrition: Nutrition, verdict: Verdict, attempt: int) -> dict[str, Any]:
    return {
        "status": "served",
        "served": {
            **recipe.model_dump(),
            "nutrition": nutrition.model_dump(),
            "critic_comment": verdict.comment,
            "improvement": verdict.improvement,
        },
        "score": verdict.score,
        "redos": attempt - 1,
        "reason": "passed",
    }


def _redo_feedback(verdict: Verdict) -> str:
    return f"{verdict.comment} Suggested improvement: {verdict.improvement}"


def _run_steps(
    team: Any,
    ingredients: object,
    allergies: object,
    servings: int,
    progress: Progress | None = None,
) -> dict[str, Any]:
    try:
        pantry = clean_ingredients(ingredients)
        allergy_list = clean_allergies(allergies)
        if not isinstance(servings, int) or not 1 <= servings <= 12:
            raise BadOrder("Servings must be between 1 and 12.")
    except BadOrder:
        return _refused("invalid_order")

    _notify(progress, "inspecting_pantry")
    try:
        report = team.inspect_pantry(pantry)
        if not isinstance(report, PantryReport):
            report = PantryReport.model_validate(report)
    except BudgetExhausted:
        return _failed("model_budget")
    except ModelBudgetError:
        raise
    except Exception as exc:
        return _failed(model_failure_reason(exc))
    usable, pantry_refusal = _approved_pantry(report, pantry, allergy_list)
    if not usable:
        return _refused(pantry_refusal)

    feedback = ""
    for attempt in range(1, MAX_REDOS + 2):
        _notify(progress, "cooking")
        try:
            produced = team.cook(usable, allergy_list, servings, feedback)
            if not isinstance(produced, tuple) or len(produced) != 2:
                raise ValueError("Chef/nutritionist did not return both structured outputs.")
            recipe, nutrition = produced
            if not isinstance(recipe, Recipe):
                recipe = Recipe.model_validate(recipe)
            if not isinstance(nutrition, Nutrition):
                nutrition = Nutrition.model_validate(nutrition)
        except BudgetExhausted:
            return _failed("model_budget")
        except ModelBudgetError:
            raise
        except Exception as exc:
            return _failed(model_failure_reason(exc))

        _notify(progress, "checking_safety")
        refusal = _recipe_refusal(recipe, usable, allergy_list)
        if refusal:
            return _refused(refusal, attempt)

        _notify(progress, "judging")
        try:
            verdict = team.judge(recipe)  # Finished recipe only. No player text or allergies.
            if not isinstance(verdict, Verdict):
                verdict = Verdict.model_validate(verdict)
        except BudgetExhausted:
            return _failed("model_budget")
        except ModelBudgetError:
            raise
        except Exception as exc:
            return _failed(model_failure_reason(exc))

        if verdict.score >= PASS_SCORE:
            _notify(progress, "serving")
            return _served(recipe, nutrition, verdict, attempt)
        if attempt <= MAX_REDOS:
            feedback = _redo_feedback(verdict)
            _notify(progress, "redo")
            continue
        # Chosen handout policy: after the two-redo cap, refuse a low-scoring dish.
        return _refused("below_pass_mark", attempt)

    return _refused("below_pass_mark", MAX_REDOS + 1)


try:
    from crewai.flow.flow import Flow, listen, or_, router, start  # type: ignore
    CREWAI_FLOW_AVAILABLE = True
except ImportError:  # fake mode remains fully usable when CrewAI is absent
    Flow = None  # type: ignore[assignment,misc]
    CREWAI_FLOW_AVAILABLE = False


if CREWAI_FLOW_AVAILABLE:
    class CookState(BaseModel):
        ingredients: list[str] = Field(default_factory=list)
        allergies: list[str] = Field(default_factory=list)
        servings: int = 2
        usable: list[str] = Field(default_factory=list)
        pantry_refusal: str = "no_usable_ingredients"
        feedback: str = ""
        attempt: int = 0
        recipe: Recipe | None = None
        nutrition: Nutrition | None = None
        outcome: dict[str, Any] = Field(default_factory=dict)

    class _CrewCookingFlow(Flow[CookState]):  # type: ignore[misc,valid-type]
        """CrewAI Flow: inspect -> chef/nutritionist -> code safety -> critic -> serve/refuse."""
        _team: Any = PrivateAttr(default=None)
        _progress: Progress | None = PrivateAttr(default=None)

        def __init__(self, team: Any | None = None, progress: Progress | None = None, **data: Any):
            super().__init__(**data)
            self._team = team or KitchenCrew()
            self._progress = progress

        def run(self, ingredients: object, allergies: object, servings: int = 2) -> dict[str, Any]:
            try:
                pantry = clean_ingredients(ingredients)
                allergy_list = clean_allergies(allergies)
                if not isinstance(servings, int) or not 1 <= servings <= 12:
                    raise BadOrder("Servings must be between 1 and 12.")
                self.kickoff(inputs={"ingredients": pantry, "allergies": allergy_list, "servings": servings})
                return self.state.outcome or _failed()
            except BadOrder:
                return _refused("invalid_order")
            except BudgetExhausted:
                return _failed("model_budget")
            except ModelBudgetError:
                raise
            except Exception as exc:
                check_model_budget()
                return _failed(model_failure_reason(exc))

        @start()
        def inspect_pantry(self):
            _notify(self._progress, "inspecting_pantry")
            report = self._team.inspect_pantry(self.state.ingredients)
            if not isinstance(report, PantryReport):
                report = PantryReport.model_validate(report)
            self.state.usable, self.state.pantry_refusal = _approved_pantry(
                report, self.state.ingredients, self.state.allergies,
            )
            return self.state.usable

        @listen(or_(inspect_pantry, "redo"))
        def cook(self):
            if not self.state.usable:
                return None
            _notify(self._progress, "cooking")
            self.state.attempt += 1
            recipe, nutrition = self._team.cook(self.state.usable, self.state.allergies, self.state.servings, self.state.feedback)
            self.state.recipe = recipe if isinstance(recipe, Recipe) else Recipe.model_validate(recipe)
            self.state.nutrition = nutrition if isinstance(nutrition, Nutrition) else Nutrition.model_validate(nutrition)
            return self.state.recipe

        @router(cook)
        def check_and_judge(self, dish):
            if not self.state.usable or dish is None or self.state.recipe is None or self.state.nutrition is None:
                self.state.outcome = _refused(self.state.pantry_refusal, self.state.attempt)
                return "refuse"
            _notify(self._progress, "checking_safety")
            refusal = _recipe_refusal(self.state.recipe, self.state.usable, self.state.allergies)
            if refusal:
                self.state.outcome = _refused(refusal, self.state.attempt)
                return "refuse"
            _notify(self._progress, "judging")
            verdict = self._team.judge(self.state.recipe)
            if not isinstance(verdict, Verdict):
                verdict = Verdict.model_validate(verdict)
            if verdict.score >= PASS_SCORE:
                self.state.outcome = _served(self.state.recipe, self.state.nutrition, verdict, self.state.attempt)
                return "serve"
            if self.state.attempt <= MAX_REDOS:
                self.state.feedback = _redo_feedback(verdict)
                _notify(self._progress, "redo")
                return "redo"
            self.state.outcome = _refused("below_pass_mark", self.state.attempt)
            return "refuse"

        @listen("serve")
        def serve_dish(self):
            _notify(self._progress, "serving")
            return self.state.outcome

        @listen("refuse")
        def refuse_dish(self):
            if not self.state.outcome:
                self.state.outcome = _refused("refused", self.state.attempt)
            return self.state.outcome


class CookingFlow:
    """Run the CrewAI workflow for live calls and local steps for practice."""

    def __init__(self, team: Any | None = None, progress: Progress | None = None):
        self.team = team or KitchenCrew()
        self.progress = progress

    def run(self, ingredients: object, allergies: object, servings: int = 2) -> dict[str, Any]:
        with budget_scope(current_budget() or GameBudget()):
            if CREWAI_FLOW_AVAILABLE and not getattr(self.team, "use_fake", fake_mode()):
                return _CrewCookingFlow(self.team, self.progress).run(ingredients, allergies, servings)
            return _run_steps(self.team, ingredients, allergies, servings, self.progress)
