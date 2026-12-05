from __future__ import annotations

import re
from pathlib import Path


CASE_FILES_DIR = Path(__file__).with_name("data") / "case_files"
WORD = re.compile(r"[a-z0-9]+", re.IGNORECASE)
COMMON_WORDS = frozenset(
    "and are can could did does for from had has have how in is it me of on or please "
    "tell that the there they this to was were what when where which who with would you".split()
)


def _terms(text: str) -> set[str]:
    return {word.casefold() for word in WORD.findall(text) if len(word) > 1} - COMMON_WORDS


def search_case_files(query: str, limit: int = 5) -> list[dict[str, str]]:
    """Return keyword-ranked document sections with file citations."""
    if limit < 1:
        return []
    query_terms = _terms(query)
    if not query_terms:
        return []
    matches: list[tuple[int, str, str]] = []
    for path in sorted(CASE_FILES_DIR.glob("*.md")):
        current_heading = path.stem.replace("_", " ")
        body: list[str] = []
        sections: list[tuple[str, str]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                if body:
                    sections.append((current_heading, "\n".join(body).strip()))
                current_heading = line.lstrip("# ").strip()
                body = []
            elif line.strip():
                body.append(line.strip())
        if body:
            sections.append((current_heading, "\n".join(body).strip()))
        for heading, text in sections:
            overlap = len(query_terms & _terms(heading + " " + text))
            if overlap:
                matches.append((overlap, path.name, f"{heading}\n{text}"))
    matches.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [
        {"source": source, "text": text}
        for _, source, text in matches[:limit]
    ]
