from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from harness.guard import BudgetExhausted, GameBudget, budget_scope

from .case import MAX_QUESTION_LENGTH, MAX_QUESTIONS, discovered_clues, player_case, public_case
from .graph import build_graph
from .input_rules import clean_question
from .llm import ChatModel, get_chat_model


class NotOwner(PermissionError):
    pass


class GameLimitExceeded(ValueError):
    pass


class GameFinished(ValueError):
    pass


class GameService:
    """Owner-checked games backed by a persistent LangGraph SQLite checkpointer."""

    def __init__(self, db_path: str | Path, provider: str = "fake", *, model: ChatModel | None = None) -> None:
        self.provider = provider.strip().lower()
        model = get_chat_model(self.provider) if model is None else model
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS mansion_games ("
            "id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS mansion_model_usage ("
            "game_id TEXT PRIMARY KEY, steps INTEGER NOT NULL, tokens INTEGER NOT NULL)"
        )
        self._connection.commit()
        self.checkpointer = SqliteSaver(self._connection)
        self.checkpointer.setup()
        self.graph = build_graph(self.checkpointer, model=model)
        self.case = public_case()
        self.suspect_ids = {suspect["id"] for suspect in self.case["suspects"]}
        self.room_ids = {room["id"] for room in self.case["rooms"]}
        self.weapon_ids = {weapon["id"] for weapon in self.case["weapons"]}

    @staticmethod
    def _config(game_id: str, player_id: str | None = None) -> dict[str, Any]:
        return {"configurable": {"thread_id": game_id, "player_id": player_id}}

    def new_game(self, owner_id: str) -> dict[str, Any]:
        if not owner_id or not owner_id.strip():
            raise ValueError("A player ID is required.")
        game_id = str(uuid.uuid4())
        with self._lock:
            self._connection.execute(
                "INSERT INTO mansion_games (id, owner_id) VALUES (?, ?)",
                (game_id, owner_id),
            )
            self._connection.commit()
            self.graph.invoke(
                {"action": "start", "turn": {}},
                config=self._config(game_id),
            )
        return self.get_game(game_id, owner_id)

    def _assert_owner(self, game_id: str, owner_id: str) -> None:
        row = self._connection.execute(
            "SELECT owner_id FROM mansion_games WHERE id = ?", (game_id,)
        ).fetchone()
        if row is None or row[0] != owner_id:
            raise NotOwner("This case does not belong to this player.")

    def _snapshot(self, game_id: str):
        snapshot = self.graph.get_state(self._config(game_id))
        if not snapshot or not snapshot.values:
            raise KeyError("Game not found.")
        return snapshot

    @staticmethod
    def _pending_confirmation(snapshot) -> dict[str, Any] | None:
        for task in getattr(snapshot, "tasks", ()):
            for pending in getattr(task, "interrupts", ()):
                value = getattr(pending, "value", None)
                if isinstance(value, dict) and value.get("type") == "accusation_confirmation":
                    return value
        return None

    @staticmethod
    def _view(game_id: str, snapshot) -> dict[str, Any]:
        state = snapshot.values
        clue_ids = list(state.get("clues", []))
        questions_used = int(state.get("question_count", 0))
        public_state = {
            "history": list(state.get("history", [])),
            "clues": clue_ids,
            "clue_details": discovered_clues(clue_ids),
            "file_passages": list(state.get("file_passages", [])),
            "searched_rooms": list(state.get("searched_rooms", [])),
            "question_count": questions_used,
            "questions_left": max(0, MAX_QUESTIONS - questions_used),
            "status": state.get("status", "active"),
            "response": state.get("response", ""),
        }
        confirmation = GameService._pending_confirmation(snapshot)
        verdict = state.get("verdict")
        return {
            "id": game_id,
            "public_case": player_case(),
            "max_question_length": MAX_QUESTION_LENGTH,
            "state": public_state,
            "confirmation_required": confirmation is not None,
            "confirmation": confirmation,
            "verdict": verdict,
        }

    def get_game(self, game_id: str, owner_id: str) -> dict[str, Any]:
        with self._lock:
            self._assert_owner(game_id, owner_id)
            return self._view(game_id, self._snapshot(game_id))

    def _validate_action(self, state: dict[str, Any], action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if state.get("status") != "active":
            raise GameFinished("This case is already finished.")
        if action not in {"interrogate", "search_room", "consult_files", "compare_alibis", "accuse"}:
            raise ValueError("Choose a valid case action.")
        turn = dict(payload)
        question_action = action in {"interrogate", "consult_files"}
        if question_action:
            if state.get("question_count", 0) >= MAX_QUESTIONS:
                raise GameLimitExceeded("No questions remain in this case.")
            field = "question" if action == "interrogate" else "query"
            turn[field] = clean_question(turn.get(field, ""))
        if action in {"interrogate", "compare_alibis", "accuse"} and turn.get("suspect_id") not in self.suspect_ids:
            raise ValueError("Choose a known suspect.")
        if action == "compare_alibis":
            other = turn.get("other_suspect_id")
            if other not in self.suspect_ids or other == turn["suspect_id"]:
                raise ValueError("Choose two different suspects.")
        elif action == "search_room":
            if turn.get("room_id") not in self.room_ids:
                raise ValueError("Choose a known room.")
        elif action == "accuse":
            if turn.get("weapon_id") not in self.weapon_ids:
                raise ValueError("Choose a known weapon.")
        return turn

    @contextmanager
    def _budget(self, game_id: str, questions_used: int):
        saved = self._connection.execute(
            "SELECT steps, tokens FROM mansion_model_usage WHERE game_id = ?", (game_id,)
        ).fetchone()
        budget = GameBudget(*(saved or (questions_used, 0)), game_ref=game_id)
        try:
            with budget_scope(budget):
                yield
        except BudgetExhausted as exc:
            raise GameLimitExceeded(str(exc)) from exc
        finally:
            self._connection.execute(
                "INSERT INTO mansion_model_usage VALUES (?, ?, ?) "
                "ON CONFLICT(game_id) DO UPDATE SET steps = excluded.steps, tokens = excluded.tokens",
                (game_id, budget.steps, budget.tokens),
            )
            self._connection.commit()

    def act(self, game_id: str, owner_id: str, action: str, **payload: Any) -> dict[str, Any]:
        with self._lock:
            self._assert_owner(game_id, owner_id)
            snapshot = self._snapshot(game_id)
            if self._pending_confirmation(snapshot):
                raise ValueError("Confirm or decline the pending accusation first.")
            turn = self._validate_action(snapshot.values, action, payload)
            with self._budget(game_id, snapshot.values.get("question_count", 0)):
                self.graph.invoke(
                    {"action": action, "turn": turn},
                    config=self._config(game_id, owner_id),
                )
            return self._view(game_id, self._snapshot(game_id))

    def validate_interrogation(self, game_id: str, owner_id: str, suspect_id: str, question: str) -> None:
        with self._lock:
            self._assert_owner(game_id, owner_id)
            snapshot = self._snapshot(game_id)
            if self._pending_confirmation(snapshot):
                raise ValueError("Confirm or decline the pending accusation first.")
            self._validate_action(
                snapshot.values,
                "interrogate",
                {"suspect_id": suspect_id, "question": question},
            )

    def stream_interrogation(
        self, game_id: str, owner_id: str, suspect_id: str, question: str
    ):
        with self._lock:
            self._assert_owner(game_id, owner_id)
            snapshot = self._snapshot(game_id)
            if self._pending_confirmation(snapshot):
                raise ValueError("Confirm or decline the pending accusation first.")
            turn = self._validate_action(
                snapshot.values,
                "interrogate",
                {"suspect_id": suspect_id, "question": question},
            )
            with self._budget(game_id, snapshot.values.get("question_count", 0)):
                yield from self.graph.stream(
                    {"action": "interrogate", "turn": turn},
                    config=self._config(game_id, owner_id),
                    stream_mode="custom",
                )

    def confirm(self, game_id: str, owner_id: str, confirmed: bool) -> dict[str, Any]:
        if not isinstance(confirmed, bool):
            raise ValueError("Confirmation must be true or false.")
        with self._lock:
            self._assert_owner(game_id, owner_id)
            snapshot = self._snapshot(game_id)
            if not self._pending_confirmation(snapshot):
                raise ValueError("There is no accusation waiting for confirmation.")
            self.graph.invoke(
                Command(resume=confirmed),
                config=self._config(game_id),
            )
            return self._view(game_id, self._snapshot(game_id))

    def close(self) -> None:
        with self._lock:
            self._connection.close()
