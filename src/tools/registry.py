"""Tool registry — đăng ký và discovery."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.llm.factory import create_embedding_provider
from src.memory.long_term import LongTermMemory
from src.memory.profile import ProfileStore
from src.memory.store import DataStore
from src.mcp.client import MCPClientManager
from src.mcp.config import load_mcp_config
from src.services.calendar import CalendarService
from src.services.activity_history import ActivityHistoryService
from src.services.inbox import InboxService
from src.services.notes import NotesService
from src.services.obsidian import ObsidianResearchService
from src.services.projects import ProjectService
from src.tools.base import Tool
from src.tools.builtin.calendar_tools import (
    CreateCalendarEventTool,
    DeleteCalendarEventTool,
    ListCalendarEventsTool,
)
from src.tools.builtin.activity_tools import (
    ClearDailyFocusTargetTool,
    RecordFocusSessionTool,
    SetDailyFocusTargetTool,
)
from src.tools.builtin.echo import EchoTool
from src.tools.builtin.get_time import GetTimeTool
from src.tools.builtin.memory_tools import DeleteMemoryTool, SaveMemoryTool, SearchMemoryTool
from src.tools.builtin.inbox_tools import (
    ArchiveInboxItemTool,
    CaptureInboxItemTool,
    ConvertInboxToNoteTool,
    ConvertInboxToTodoTool,
    LinkInboxToProjectTool,
    ReviewInboxItemTool,
)
from src.tools.builtin.note_tools import (
    CreateNoteTool,
    DeleteNoteTool,
    GetNoteTool,
    SearchNotesTool,
)
from src.tools.builtin.obsidian_tools import SaveResearchNoteTool
from src.tools.builtin.profile_tool import UpdateProfileTool
from src.tools.builtin.project_tools import (
    ChangeProjectMilestoneStatusTool,
    ChangeProjectStatusTool,
    CreateProjectMilestoneTool,
    CreateProjectTool,
    ChangeProjectDataClassTool,
    LinkTodoToProjectTool,
    UpdateProjectTool,
)
from src.tools.builtin.read_file import ReadFileTool
from src.tools.builtin.search_local_files import SearchLocalFilesTool
from src.tools.builtin.todo_tools import (
    AddTodoTool,
    ArchiveTodoTool,
    ClearTodoReminderTool,
    CompleteTodoTool,
    DeleteCompletedTodoTool,
    DeleteTodoTool,
    ListTodosTool,
    RestoreArchivedTodoTool,
    SetTodoReminderTool,
)
from src.tools.builtin.web_search import WebSearchTool
from src.tools.validation import validate_tool_schema


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool name bị trùng: {tool.name}")
        validate_tool_schema(tool.parameters)
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def schemas(self) -> list[dict[str, Any]]:
        return [t.to_schema() for t in self._tools.values()]


def create_tailnet_chat_registry(settings: Settings, store: DataStore) -> ToolRegistry:
    registry = ToolRegistry()
    calendar = CalendarService(store, settings)
    registry.register(GetTimeTool())
    registry.register(ListTodosTool(store))
    registry.register(AddTodoTool(store))
    registry.register(ListCalendarEventsTool(calendar))
    registry.register(CreateCalendarEventTool(calendar))
    return registry


def create_default_registry(
    settings: Settings,
    store: DataStore,
    long_term: LongTermMemory,
    profile_store: ProfileStore,
) -> ToolRegistry:
    registry = ToolRegistry()
    calendar = CalendarService(store, settings)
    notes = NotesService(store, settings.notes_dir)
    obsidian_research = ObsidianResearchService(store, settings.notes_dir)
    activities = ActivityHistoryService(store)
    projects = ProjectService(store)
    inbox = InboxService(store, notes)

    registry.register(EchoTool())
    registry.register(GetTimeTool())
    registry.register(ReadFileTool(settings.allowed_read_roots))
    registry.register(
        SearchLocalFilesTool(
            settings.allowed_read_roots,
            output_limit=settings.tool_result_max_chars,
        )
    )
    registry.register(WebSearchTool(default_max_results=settings.web_search_max_results))
    registry.register(SaveMemoryTool(long_term))
    registry.register(SearchMemoryTool(long_term))
    registry.register(DeleteMemoryTool(long_term))
    registry.register(UpdateProfileTool(profile_store))
    registry.register(AddTodoTool(store))
    registry.register(ListTodosTool(store))
    registry.register(CompleteTodoTool(store))
    registry.register(ArchiveTodoTool(store))
    registry.register(RestoreArchivedTodoTool(store))
    registry.register(DeleteCompletedTodoTool(store))
    registry.register(DeleteTodoTool(store))
    registry.register(SetTodoReminderTool(store))
    registry.register(ClearTodoReminderTool(store))
    registry.register(RecordFocusSessionTool(activities))
    registry.register(SetDailyFocusTargetTool(activities))
    registry.register(ClearDailyFocusTargetTool(activities))
    registry.register(CreateProjectTool(projects))
    registry.register(UpdateProjectTool(projects))
    registry.register(ChangeProjectStatusTool(projects))
    registry.register(ChangeProjectDataClassTool(projects))
    registry.register(CreateProjectMilestoneTool(projects))
    registry.register(ChangeProjectMilestoneStatusTool(projects))
    registry.register(LinkTodoToProjectTool(projects))
    registry.register(CaptureInboxItemTool(inbox))
    registry.register(ReviewInboxItemTool(inbox))
    registry.register(ArchiveInboxItemTool(inbox))
    registry.register(ConvertInboxToTodoTool(inbox))
    registry.register(ConvertInboxToNoteTool(inbox))
    registry.register(LinkInboxToProjectTool(inbox))
    registry.register(CreateCalendarEventTool(calendar))
    registry.register(ListCalendarEventsTool(calendar))
    registry.register(DeleteCalendarEventTool(calendar))
    registry.register(CreateNoteTool(notes))
    registry.register(SearchNotesTool(notes))
    registry.register(GetNoteTool(notes))
    registry.register(DeleteNoteTool(notes))
    registry.register(SaveResearchNoteTool(obsidian_research))
    return registry


def create_store(settings: Settings) -> tuple[DataStore, ProfileStore]:
    store = DataStore(settings.data_dir)
    store.initialize()
    return store, ProfileStore(store)


def create_services(settings: Settings) -> tuple[DataStore, ProfileStore, LongTermMemory]:
    store, profile_store = create_store(settings)
    embeddings = create_embedding_provider(settings)
    long_term = LongTermMemory(store, embeddings)
    return store, profile_store, long_term


async def create_mcp_manager(settings: Settings) -> MCPClientManager:
    configs = load_mcp_config(settings.mcp_config_path)
    manager = MCPClientManager(
        configs,
        allowed_local_roots=settings.allowed_read_roots,
    )
    if configs:
        await manager.connect_all()
    return manager
