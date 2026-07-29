"""Skill loader — đọc SKILL.md từ thư mục skills/."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Skill:
    name: str
    path: Path
    content: str
    description: str = ""


_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text

    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    body = text[match.end() :]
    return meta, body


class SkillLoader:
    def __init__(self, skills_dir: Path | None = None) -> None:
        self._dir = skills_dir or Path("skills")

    def load_all(self) -> list[Skill]:
        if not self._dir.exists():
            return []

        skills: list[Skill] = []
        for skill_file in self._dir.glob("*/SKILL.md"):
            raw = skill_file.read_text(encoding="utf-8")
            meta, body = _parse_frontmatter(raw)
            skills.append(
                Skill(
                    name=skill_file.parent.name,
                    path=skill_file,
                    content=body.strip(),
                    description=meta.get("description", ""),
                )
            )
        return skills

    def get_skill(self, name: str) -> Skill | None:
        skill_file = self._dir / name / "SKILL.md"
        if not skill_file.exists():
            return None
        raw = skill_file.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(raw)
        return Skill(
            name=name,
            path=skill_file,
            content=body.strip(),
            description=meta.get("description", ""),
        )

    def to_prompt_index(self) -> str:
        skills = self.load_all()
        if not skills:
            return ""
        lines = ["## Skills có sẵn"]
        for skill in skills:
            desc = skill.description or "Không có mô tả"
            lines.append(f"- **{skill.name}**: {desc}")
        lines.append("\nKhi task phù hợp với một skill, áp dụng hướng dẫn trong skill đó.")
        return "\n".join(lines)

    def find_relevant(self, user_input: str) -> list[Skill]:
        """Tìm skill có keyword khớp với input (đơn giản, Phase 1)."""
        query = user_input.lower()
        matched: list[Skill] = []
        for skill in self.load_all():
            keywords = [skill.name.replace("-", " ")] + skill.description.lower().split()
            if any(kw in query for kw in keywords if len(kw) > 3):
                matched.append(skill)
        return matched
