"""Tests for Claude Skills discovery, YAML frontmatter validation, prompt loading, and CLI flag."""

from __future__ import annotations

from pathlib import Path

import pytest

from edgar_agent.agent import EdgarResearchAgent
from edgar_agent.cli import build_parser
from edgar_agent.config import Settings, default_project_root
from edgar_agent.skills import (
    default_skills_dir,
    format_skills_for_prompt,
    list_skills,
    load_skill,
    parse_skill_markdown,
)


def test_discover_and_validate_both_repo_skills() -> None:
    skills_dir = default_skills_dir(default_project_root())
    specs = list_skills(skills_dir)
    names = [s.name for s in specs]
    assert "filing-memo" in names
    assert "figure-verification" in names

    for spec in specs:
        assert len(spec.description) >= 20
        assert "## When to Use" in spec.body
        assert "verify_citations" in spec.body


def test_load_skill_and_inject_into_agent_system_prompt(tmp_path: Path) -> None:
    spec = load_skill("filing-memo")
    assert spec.name == "filing-memo"

    rendered = format_skills_for_prompt(["filing-memo", "figure-verification"])
    assert "## Active Skill: filing-memo" in rendered
    assert "## Active Skill: figure-verification" in rendered

    settings = Settings(project_root=default_project_root(), cache_db_path=tmp_path / "c.db", runs_dir=tmp_path / "runs")
    agent = EdgarResearchAgent(settings=settings, skills=["filing-memo"])
    prompt = agent.build_system_prompt()
    assert "## Active Skill: filing-memo" in prompt
    assert "Mandatory Tool Workflow" in prompt


def test_missing_skill_and_malformed_frontmatter_raise(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        load_skill("nonexistent-skill-xyz")

    bad_path = tmp_path / "SKILL.md"
    with pytest.raises(ValueError):
        parse_skill_markdown("# Missing frontmatter\nbody", bad_path)


def test_cli_accepts_repeatable_skill_flag() -> None:
    parser = build_parser()
    args = parser.parse_args(["ask", "Analyze AAPL", "--skill", "filing-memo", "--skill", "figure-verification"])
    assert args.command == "ask"
    assert args.skill == ["filing-memo", "figure-verification"]
