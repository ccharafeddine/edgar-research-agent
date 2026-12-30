"""Discovery, parsing, validation, and prompt loading for Claude Skills (skills/*/SKILL.md)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from edgar_agent.config import default_project_root


@dataclass(slots=True)
class SkillSpec:
    """Parsed Claude Skill loaded from a SKILL.md file."""

    name: str
    description: str
    body: str
    path: Path


def default_skills_dir(project_root: Path | None = None) -> Path:
    root = Path(project_root) if project_root else default_project_root()
    return root / "skills"


def parse_skill_markdown(text: str, path: Path) -> SkillSpec:
    """Parse YAML frontmatter (name, description) and Markdown body from SKILL.md."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"Skill file {path} is missing opening YAML frontmatter '---'.")

    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError(f"Skill file {path} is missing closing YAML frontmatter '---'.")

    meta: dict[str, str] = {}
    for raw_line in lines[1:end_idx]:
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        meta[key.strip().lower()] = val.strip().strip('"').strip("'")

    name = meta.get("name", "").strip()
    description = meta.get("description", "").strip()
    body = "\n".join(lines[end_idx + 1 :]).strip()

    if not name:
        raise ValueError(f"Skill file {path} frontmatter must define 'name'.")
    if not description:
        raise ValueError(f"Skill file {path} frontmatter must define 'description'.")
    if not body:
        raise ValueError(f"Skill file {path} must have a non-empty Markdown body.")

    return SkillSpec(name=name, description=description, body=body, path=path)


def list_skills(skills_dir: Path | str | None = None) -> list[SkillSpec]:
    """Discover and parse all skills/*/SKILL.md files sorted by name."""
    base = Path(skills_dir) if skills_dir else default_skills_dir()
    if not base.exists():
        return []
    specs: list[SkillSpec] = []
    for skill_md in sorted(base.glob("*/SKILL.md")):
        specs.append(parse_skill_markdown(skill_md.read_text(encoding="utf-8"), skill_md))
    return sorted(specs, key=lambda s: s.name)


def load_skill(name: str, skills_dir: Path | str | None = None) -> SkillSpec:
    """Load a single Skill by name."""
    target = name.strip().lower()
    for spec in list_skills(skills_dir):
        if spec.name.lower() == target:
            return spec
    available = [s.name for s in list_skills(skills_dir)]
    raise KeyError(f"Skill '{name}' not found. Available skills: {available}")


def format_skills_for_prompt(skill_names: list[str], skills_dir: Path | str | None = None) -> str:
    """Render one or more Skills as structured prompt instructions."""
    if not skill_names:
        return ""
    blocks: list[str] = []
    for name in skill_names:
        spec = load_skill(name, skills_dir=skills_dir)
        blocks.append(f"## Active Skill: {spec.name}\n{spec.body}")
    return "\n\n".join(blocks)
