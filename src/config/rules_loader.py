"""Rules loader — đọc RULE.md từ thư mục rules/."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Rule:
    name: str
    path: Path
    content: str


class RulesLoader:
    def __init__(self, rules_dir: Path | None = None) -> None:
        self._dir = rules_dir or Path("rules")

    def load_all(self) -> list[Rule]:
        if not self._dir.exists():
            return []

        rules: list[Rule] = []
        for rule_file in sorted(self._dir.glob("*.md")):
            if rule_file.name.startswith("."):
                continue
            content = rule_file.read_text(encoding="utf-8").strip()
            if content:
                rules.append(Rule(name=rule_file.stem, path=rule_file, content=content))
        return rules

    def to_prompt_section(self) -> str:
        rules = self.load_all()
        if not rules:
            return ""
        parts = ["## Quy tắc bổ sung"]
        for rule in rules:
            parts.append(f"### {rule.name}\n{rule.content}")
        return "\n\n".join(parts)
