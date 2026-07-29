"""Tests for rules and skills loaders."""

from pathlib import Path

from src.config.rules_loader import RulesLoader
from src.skills.loader import SkillLoader


def test_rules_loader():
    rules_dir = Path(__file__).parent.parent / "rules"
    loader = RulesLoader(rules_dir)
    rules = loader.load_all()
    assert len(rules) >= 1
    section = loader.to_prompt_section()
    assert "Quy tắc" in section


def test_skills_loader_frontmatter():
    skills_dir = Path(__file__).parent.parent / "skills"
    loader = SkillLoader(skills_dir)
    skills = loader.load_all()
    assert len(skills) >= 1
    assert skills[0].description
    index = loader.to_prompt_index()
    assert "Skills có sẵn" in index
