"""Remote models must not receive local dynamic context automatically."""

from pathlib import Path

import pytest

from src.config.rules_loader import RulesLoader
from src.config.settings import Settings
from src.core.context import ContextBuilder
from src.skills.loader import SkillLoader


class ForbiddenProfile:
    def load(self):
        raise AssertionError("remote context accessed local profile")


class ForbiddenMemory:
    async def search(self, query: str, limit: int):
        raise AssertionError("remote context accessed local memory")


@pytest.mark.asyncio
async def test_remote_context_excludes_local_dynamic_data(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="test-only",
        allow_remote_llm=True,
        rules_dir=tmp_path / "rules",
        skills_dir=tmp_path / "skills",
    )
    context = ContextBuilder(
        settings=settings,
        profile_store=ForbiddenProfile(),  # type: ignore[arg-type]
        long_term=ForbiddenMemory(),  # type: ignore[arg-type]
        rules_loader=RulesLoader(settings.rules_dir),
        skill_loader=SkillLoader(settings.skills_dir),
    )

    prompt = await context.build_system_prompt("safe public question")

    assert "Chế độ model remote" in prompt
    assert "Không nạp profile" in prompt
