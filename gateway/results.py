from collections import defaultdict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from gateway.db import Result, User

GAMES = ("mystery", "kitchen", "quiz")
BOARD_SIZE = 10
CACHE_SECONDS = 30
RANKING = {
    "mystery": "Most cases solved, then fewest questions used.",
    "kitchen": "Highest total critic score for served dishes, then fewest redos.",
    "quiz": "Most total points, then most games finished.",
}


def record_result(db, user_id: int, game: str, game_ref: str, outcome: str,
                  points: int, effort: int) -> bool:
    if game not in GAMES:
        raise ValueError("Unknown game")
    try:
        db.add(Result(user_id=user_id, game=game, game_ref=game_ref,
                      outcome=outcome, points=max(0, int(points)), effort=max(0, int(effort))))
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def board(db, game: str, player_id: int | None = None) -> dict:
    if game not in GAMES:
        raise ValueError("Unknown game")
    results = db.scalars(select(Result).where(Result.game == game)).all()
    aggregate = defaultdict(lambda: {"score": 0, "effort": 0, "finished": 0})
    for result in results:
        if game == "kitchen" and result.outcome != "served":
            continue
        slot = aggregate[result.user_id]
        slot["finished"] += 1
        slot["effort"] += result.effort
        if game == "mystery":
            slot["score"] += int(result.outcome == "win")
        else:
            slot["score"] += result.points
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(aggregate.keys()))).all()} if aggregate else {}
    ranking = sorted(aggregate.items(), key=lambda item: (
        -item[1]["score"], item[1]["effort"] if game != "quiz" else -item[1]["finished"],
        users[item[0]].username.lower() if item[0] in users else ""))
    entries = []
    own_rank = None
    for rank, (user_id, stats) in enumerate(ranking, 1):
        user = users.get(user_id)
        if not user:
            continue
        entry = {"rank": rank, "username": user.username, "game_id": user.game_id,
                 "score": stats["score"]}
        if rank <= BOARD_SIZE:
            entries.append(entry)
        if player_id == user_id:
            own_rank = entry
    return {"game": game, "ranking_rule": RANKING[game], "entries": entries,
            "my_rank": own_rank}
