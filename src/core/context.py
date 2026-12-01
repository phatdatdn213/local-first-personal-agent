"""Build system prompt context from profile, rules, skills, memory."""

from __future__ import annotations

from src.config.rules_loader import RulesLoader
from src.config.settings import Settings
from src.core.observability import emit_event
from src.memory.long_term import LongTermMemory
from src.memory.profile import ProfileStore
from src.skills.loader import SkillLoader


class ContextBuilder:
    def __init__(
        self,
        settings: Settings,
        profile_store: ProfileStore,
        long_term: LongTermMemory,
        rules_loader: RulesLoader,
        skill_loader: SkillLoader,
        *,
        tailnet_local_chat: bool = False,
    ) -> None:
        self._settings = settings
        self._profile = profile_store
        self._long_term = long_term
        self._rules = rules_loader
        self._skills = skill_loader
        self._tailnet_local_chat = tailnet_local_chat

    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        template = self._settings.system_prompt_path.read_text(encoding="utf-8")
        base = template.replace("{{agent_name}}", self._settings.agent_name)

        sections = [base]

        if self._tailnet_local_chat:
            sections.append(
                "## Trợ lý trên máy qua kết nối riêng\n"
                "Chỉ dùng hội thoại và các công cụ công việc được cung cấp. "
                "Các thay đổi cần được người dùng duyệt từng lần."
            )
            return "\n\n".join(sections)

        if not include_local_context:
            sections.append(
                "## Chế độ nghiên cứu công khai\n"
                "Không nạp profile, memory, rules, skills hoặc file local. "
                "Chỉ dùng dữ liệu mà người dùng đã xác nhận là công khai."
            )
            return "\n\n".join(sections)

        if not self._settings.llm_is_local:
            sections.append(
                "## Chế độ model remote\n"
                "Không nạp profile, memory, rules hoặc skills local vào model remote."
            )
            return "\n\n".join(sections)

        profile = self._profile.load()
        sections.append(f"## Thông tin người dùng\n{profile.to_context()}")

        rules_section = self._rules.to_prompt_section()
        if rules_section:
            sections.append(rules_section)

        skills_index = self._skills.to_prompt_index()
        if skills_index:
            sections.append(skills_index)

        relevant_skills = self._skills.find_relevant(user_input)
        for skill in relevant_skills:
            sections.append(f"## Skill: {skill.name}\n{skill.content}")

        try:
            memories = await self._long_term.search(
                user_input,
                limit=self._settings.memory_search_limit,
            )
        except Exception as error:
            # Long-term recall is optional context. A provider/store outage must
            # not make basic local chat unavailable.
            emit_event(
                "context.memory.unavailable",
                status="degraded",
                error_type=type(error).__name__,
            )
            memories = []
        if memories:
            mem_lines = [f"- {m.content} (độ liên quan: {m.score:.2f})" for m in memories]
            sections.append("## Ký ức liên quan\n" + "\n".join(mem_lines))

        return "\n\n".join(sections)
