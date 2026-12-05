from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

_LOCK = Lock()
_SERVICES = {"gateway", "mystery", "kitchen", "quiz"}


def prune(directory: Path, today: date) -> None:
    for path in directory.glob("*-trace-*.jsonl"):
        try:
            day = date.fromisoformat(path.stem.rsplit("-trace-", 1)[1])
        except ValueError:
            continue
        if day < today - timedelta(days=1):
            path.unlink(missing_ok=True)


def append_trace(service: str, row: dict) -> None:
    directory = os.getenv("ARCADE_TRACE_DIR")
    if not directory or service not in _SERVICES:
        return
    now = datetime.now(timezone.utc)
    root = Path(directory)
    try:
        with _LOCK:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            prune(root, now.date())
            path = root / f"{service}-trace-{now.date().isoformat()}.jsonl"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "ab") as stream:
                stream.write((json.dumps(row, separators=(",", ":")) + "\n").encode("utf-8"))
    except OSError:
        # A diagnostic storage failure must not change a game outcome.
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="Read local redacted Arcade trace spans.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--request-id")
    parser.add_argument("--game-id")
    parser.add_argument("--prune", action="store_true")
    args = parser.parse_args()
    if args.prune:
        prune(args.directory, datetime.now(timezone.utc).date())
    if not args.request_id and not args.game_id:
        if args.prune:
            return
        parser.error("Provide --request-id or --game-id.")
    spans = []
    for path in args.directory.glob("*-trace-*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # The writer may still be appending the last line.
            if args.request_id and row.get("request_id") != args.request_id:
                continue
            if args.game_id and row.get("game_id") != args.game_id:
                continue
            spans.append(row)
    for row in sorted(spans, key=lambda row: row["time"]):
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
