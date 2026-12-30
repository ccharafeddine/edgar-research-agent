"""Privacy check: ensure zero forbidden pseudonym or unrelated project strings appear in the repo."""

from __future__ import annotations

from pathlib import Path

FORBIDDEN_HEX = [
    "6a6f6520626175657273",
    "6a3065626175657273",
    "74726163652074686520726f6f7473",
    "7472616365746865726f6f7473",
    "70697a7a61206e696e6a6173",
    "70697a7a616e696e6a6173",
]

SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "data", "runs", "node_modules", "dist", ".wrangler"}


def test_no_forbidden_strings_in_repository() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    forbidden = [bytes.fromhex(h).decode("utf-8") for h in FORBIDDEN_HEX]

    violations: list[str] = []
    for path in repo_root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in {".pyc", ".db", ".sqlite", ".png", ".jpg", ".zip"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for token in forbidden:
            if token in text:
                violations.append(f"{path.relative_to(repo_root)} contains forbidden token")

    assert not violations, f"Privacy violations found: {violations}"
