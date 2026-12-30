"""Structured JSONL event logger and run summary writer."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any


class RunLogger:
    """Writes structured JSONL trace events to runs/<run_id>.jsonl and summary JSON."""

    def __init__(self, runs_dir: Path | str, run_id: str) -> None:
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.jsonl_path = self.runs_dir / f"{run_id}.jsonl"
        self.summary_path = self.runs_dir / f"{run_id}_summary.json"

    def log_event(self, event_type: str, **fields: Any) -> dict[str, Any]:
        payload = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
            "run_id": self.run_id,
            "event": event_type,
            **fields,
        }
        with self.jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, default=str) + "\n")
        return payload

    def write_summary(self, summary: dict[str, Any]) -> Path:
        with self.summary_path.open("w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2, default=str)
        return self.summary_path
