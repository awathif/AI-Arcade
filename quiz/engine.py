from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import RLock
from typing import Any, Callable

import rules
from harness.guard import BudgetExhausted, GameBudget, budget_scope, validate
from llm import configured_model
from models import PANEL_NAMES, GeneratedQuestion, PanelAnswer, public_question
from shared.report_trace import retrying
from shared.model_budget import ModelBudgetError


class GameStateError(ValueError):
    """Raised for a disallowed game action."""


class Game:
    def __init__(
        self,
        topic: str,
        players: list[str],
        model: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.id = uuid.uuid4().hex
        self.topic = rules.clean_topic(topic)
        normalized_players = list(dict.fromkeys(players))
        if not normalized_players or any(not isinstance(player, str) or not player for player in normalized_players):
            raise GameStateError("At least one valid player is required.")
        self.players = normalized_players
        self.model = model if model is not None else configured_model()
        self._clock = clock
        self._model_budget = GameBudget(
            max_steps=rules.ROUNDS * (rules.QUESTION_TRIES + 2 * len(PANEL_NAMES)), game_ref=self.id
        )
        self._scores = {player: 0 for player in self.players}
        self._scores.update({name: 0 for name in PANEL_NAMES})
        self._round_number = 0
        self._question: dict[str, Any] | None = None
        self.__answer_key: int | None = None
        self._asked_at: float | None = None
        self._answers: dict[str, int] = {}
        self._status = "active"
        self._completed_rounds = 0
        self._last_panel: list[str] = []
        self._lock = RLock()
        self.next_round()

    def next_round(self) -> dict[str, Any]:
        with self._lock:
            return self._next_round()

    def _next_round(self) -> dict[str, Any]:
        if self._status != "active":
            raise GameStateError("This game has finished.")
        if self._question is not None:
            raise GameStateError("Finish the current round before starting another.")
        if self._round_number >= rules.ROUNDS:
            self._status = "finished"
            return self.view()
        generated = None
        with budget_scope(self._model_budget, round_number=self._round_number + 1):
            for _attempt in range(rules.QUESTION_TRIES):
                try:
                    with retrying(_attempt):
                        generated = validate(self.model.write_question(self.topic), GeneratedQuestion, "quiz")
                except ModelBudgetError:
                    raise
                except BudgetExhausted as exc:
                    if not self._completed_rounds:
                        raise GameStateError(str(exc)) from exc
                    self._status = "finished"
                    return self.view()
                except Exception:
                    continue
                if generated is not None:
                    break
        if generated is None:
            raise GameStateError("Question generation failed; please try again.")
        randomized = rules.shuffled(generated)
        self._round_number += 1
        self._question = public_question(randomized)
        self.__answer_key = randomized.correct
        self._asked_at = self._clock()
        self._answers = {}
        return self.view()

    def answer(self, player: str, choice: int, round_number: int | None = None) -> dict[str, Any]:
        with self._lock:
            if round_number is not None and round_number != self._round_number:
                raise GameStateError("The round is no longer active.")
            if self._status != "active" or self._question is None or self.__answer_key is None:
                raise GameStateError("There is no active round.")
            if player not in self.players:
                raise GameStateError("Player is not part of this game.")
            if player in self._answers:
                raise GameStateError("This player has already answered this round.")
            if isinstance(choice, bool) or not isinstance(choice, int) or not 0 <= choice < 4:
                raise GameStateError("Choose one of the four option numbers (0–3).")
            assert self._asked_at is not None
            if not rules.in_time(self._asked_at, self._clock()):
                raise GameStateError("The answer time limit has passed.")
            self._answers[player] = choice
            return self.view()

    def _run_panel(self) -> dict[str, PanelAnswer | None]:
        assert self._question is not None
        public = {"question": self._question["question"], "options": list(self._question["options"])}
        try:
            if hasattr(self.model, "run_panel"):
                raw = self.model.run_panel(public)
                result = {}
                for name in PANEL_NAMES:
                    try:
                        result[name] = validate(raw[name], PanelAnswer, "quiz")
                    except (ValueError, KeyError, TypeError):
                        result[name] = None
                return result
            with ThreadPoolExecutor(max_workers=len(PANEL_NAMES)) as pool:
                jobs = {
                    name: pool.submit(self.model.answer_panel, name,
                                      {**public, "options": list(public["options"])})
                    for name in PANEL_NAMES
                }
                results: dict[str, PanelAnswer | None] = {}
                for name, job in jobs.items():
                    try:
                        results[name] = validate(job.result(), PanelAnswer, "quiz")
                    except (ValueError, KeyError, TypeError, TimeoutError):
                        results[name] = None
                return results
        except Exception:
            # A panel/model outage never blocks the game or damages player scores.
            return {name: None for name in PANEL_NAMES}

    def finish_round(self, round_number: int | None = None) -> dict[str, Any]:
        with self._lock:
            if round_number is not None and round_number != self._round_number:
                raise GameStateError("The round is no longer active.")
            if round_number is not None and self._status == "finished":
                return self._view()
            if self._status == "active" and self._question is None:
                return self._next_round()
            return self._finish_round()

    def _finish_round(self) -> dict[str, Any]:
        if self._status != "active" or self._question is None or self.__answer_key is None:
            raise GameStateError("There is no active round to finish.")
        key = self.__answer_key
        with budget_scope(self._model_budget, round_number=self._round_number):
            panel = self._run_panel()
        self._last_panel = [name for name, answer in panel.items() if answer is not None]
        choices: dict[str, int | None] = {
            player: self._answers.get(player) for player in self.players
        }
        choices.update({name: panel[name].choice if panel[name] else None for name in PANEL_NAMES})
        self._scores = rules.score(self._scores, key, choices)
        self._completed_rounds += 1
        self.__answer_key = None
        self._question = None
        self._asked_at = None
        self._answers = {}
        if self._completed_rounds == rules.ROUNDS:
            self._status = "finished"
            return self.view()
        return self.next_round()

    def view(self, player: str | None = None) -> dict[str, Any]:
        with self._lock:
            return self._view(player)

    def _view(self, player: str | None = None) -> dict[str, Any]:
        active_question = self._question
        round_view = None
        if active_question is not None:
            round_view = {
                "number": self._round_number,
                "question": active_question["question"],
                "options": list(active_question["options"]),
                "answer_seconds": rules.ANSWER_SECONDS,
                "grace_seconds": rules.GRACE_SECONDS,
                "answered_players": sorted(self._answers) if player is None else [],
                "remaining_ms": rules.remaining_ms(self._asked_at, self._clock()),
            }
        return {
            "id": self.id,
            "topic": self.topic,
            "status": self._status,
            "rounds_total": rules.ROUNDS,
            "rounds_completed": self._completed_rounds,
            "round": round_view,
            "scoreboard": (dict(self._scores) if player is None
                           else {name: self._scores[name] for name in PANEL_NAMES}),
            "player_score": self._scores.get(player, 0),
            "player_answered": player in self._answers,
            "last_panel": list(self._last_panel),
            "points_per_correct": rules.POINTS,
        }
