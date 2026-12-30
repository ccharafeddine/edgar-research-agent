"""Configuration and environment loading for edgar-research-agent."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def default_project_root() -> Path:
    """Resolve the repository root from this module's location."""
    return Path(__file__).resolve().parents[2]


@dataclass(slots=True)
class Settings:
    """Runtime settings loaded from environment variables and optional .env file."""

    project_root: Path = field(default_factory=default_project_root)
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-6"
    edgar_user_agent: str = "Chafic Charafeddine Research ccharafeddine@protonmail.com"
    edgar_min_interval_sec: float = 0.15
    cache_db_path: Path | None = None
    runs_dir: Path | None = None
    max_steps: int = 12
    max_tool_calls: int = 24
    max_cost_usd: float = 0.50

    def __post_init__(self) -> None:
        self.project_root = Path(self.project_root)
        if self.cache_db_path is None:
            self.cache_db_path = self.project_root / "data" / "edgar_cache.db"
        else:
            self.cache_db_path = Path(self.cache_db_path)
        if self.runs_dir is None:
            self.runs_dir = self.project_root / "runs"
        else:
            self.runs_dir = Path(self.runs_dir)

    @classmethod
    def from_env(cls, project_root: Path | None = None, load_dotenv_file: bool = True) -> "Settings":
        """Load settings from .env (if present) and process environment."""
        root = Path(project_root) if project_root else default_project_root()
        if load_dotenv_file:
            env_path = root / ".env"
            if env_path.exists():
                load_dotenv(env_path, override=False)
            else:
                load_dotenv(override=False)

        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip() or None
        if api_key == "your-anthropic-api-key-here":
            api_key = None

        return cls(
            project_root=root,
            anthropic_api_key=api_key,
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-6").strip() or "claude-sonnet-5-6",
            edgar_user_agent=(
                os.getenv("EDGAR_USER_AGENT", "").strip()
                or "Chafic Charafeddine Research ccharafeddine@protonmail.com"
            ),
            edgar_min_interval_sec=float(os.getenv("EDGAR_MIN_INTERVAL_SEC", "0.15")),
            max_steps=int(os.getenv("EDGAR_MAX_STEPS", "12")),
            max_tool_calls=int(os.getenv("EDGAR_MAX_TOOL_CALLS", "24")),
            max_cost_usd=float(os.getenv("EDGAR_MAX_COST_USD", "0.50")),
        )
