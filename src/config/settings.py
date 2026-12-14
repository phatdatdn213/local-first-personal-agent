"""Application settings."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.config.model_baseline import REFERENCE_LOCAL_CHAT_MODEL
from src.core.access_profile import AccessProfile

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def require_loopback_host(host: str) -> str:
    if not isinstance(host, str) or host.lower() not in LOOPBACK_HOSTS:
        raise ValueError("API host phải là localhost, 127.0.0.1 hoặc ::1.")
    return host


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Local-first: OpenAI phải được bật rõ ràng bằng allow_remote_llm.
    llm_provider: str = "ollama"
    openai_api_key: str = ""
    llm_model: str = REFERENCE_LOCAL_CHAT_MODEL
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    ollama_base_url: str = "http://localhost:11434/v1"
    allow_remote_llm: bool = False
    llm_request_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_base_delay_seconds: float = Field(default=0.25, ge=0, le=60)
    llm_retry_max_delay_seconds: float = Field(default=2.0, ge=0, le=60)

    agent_max_steps: int = Field(default=10, ge=1, le=50)
    agent_max_tool_calls_per_turn: int = Field(default=8, ge=1, le=32)
    agent_max_input_chars: int = Field(default=20_000, ge=1_000, le=200_000)
    tool_routing_enabled: bool = True
    deterministic_read_transitions_enabled: bool = True
    deterministic_response_finalization_enabled: bool = True
    deterministic_approval_finalization_enabled: bool = True
    deterministic_tool_argument_recovery_enabled: bool = True
    deterministic_exact_write_approval_enabled: bool = True
    tool_routing_max_corrections: int = Field(default=1, ge=0, le=3)
    tool_routing_max_tool_retries: int = Field(default=1, ge=0, le=3)
    tool_result_max_chars: int = Field(default=4_000, ge=500, le=100_000)
    tool_execution_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    agent_name: str = "TroLy"
    data_dir: Path = Path("./data")
    skills_dir: Path = Path("skills")
    rules_dir: Path = Path("rules")
    embedding_model: str = "nomic-embed-text"
    memory_search_limit: int = Field(default=3, ge=1, le=20)
    approval_grants_path: Path = Path("./data/approval_grants.json")
    read_file_roots: str = "."
    workspace_personal_os_root: Path | None = None
    workspace_work_knowledge_root: Path | None = None
    workspace_strategist_lab_root: Path | None = None
    workspace_rd_lab_root: Path | None = None
    workspace_reminders_enabled: bool = False
    workspace_tailnet_calendar_enabled: bool = False

    # Phase 2
    mcp_config_path: Path = Path("mcp_servers.json")
    notes_dir: Path = Path("./data/notes")
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_key: str = ""
    api_auth_required: bool = True
    api_allowed_hosts: str = "127.0.0.1,localhost,testserver"
    access_profile: AccessProfile = AccessProfile.LOCAL_FULL
    remote_write_backup_snapshot_id: str = ""
    session_max_count: int = Field(default=8, ge=1, le=64)
    session_ttl_minutes: int = Field(default=30, ge=5, le=1440)
    session_max_messages: int = Field(default=50, ge=10, le=500)
    session_max_chars: int = Field(default=100_000, ge=10_000, le=1_000_000)
    web_search_max_results: int = Field(default=5, ge=1, le=20)
    google_calendar_token_path: Path = Path("./data/google_calendar_token.json")
    google_calendar_credentials_path: Path = Path("./data/google_credentials.json")
    google_calendar_enabled: bool = False

    # Phase 3
    telegram_bot_token: str = ""
    telegram_allowed_user_ids: str = ""
    telegram_notify_chat_id: str = ""
    scheduler_enabled: bool = True
    scheduler_restore_pending: bool = False
    scheduler_timezone: str = "Asia/Ho_Chi_Minh"
    scheduler_receipts_path: Path | None = None
    scheduler_execution_timeout_seconds: float = Field(default=300.0, gt=0, le=3600)

    @field_validator("api_host")
    @classmethod
    def validate_api_host(cls, value: str) -> str:
        return require_loopback_host(value)

    @model_validator(mode="after")
    def validate_retry_delays(self) -> Settings:
        if self.llm_retry_max_delay_seconds < self.llm_retry_base_delay_seconds:
            raise ValueError(
                "LLM_RETRY_MAX_DELAY_SECONDS phải lớn hơn hoặc bằng LLM_RETRY_BASE_DELAY_SECONDS."
            )
        return self

    @model_validator(mode="after")
    def validate_remote_access_profile(self) -> Settings:
        if self.access_profile is not AccessProfile.LOCAL_FULL and not self.api_auth_required:
            raise ValueError("TAILNET access profile yêu cầu API_AUTH_REQUIRED=true.")
        if self.access_profile in {
            AccessProfile.TAILNET_TODO_WRITE,
            AccessProfile.TAILNET_WORK_WRITE,
        } and (
            len(self.remote_write_backup_snapshot_id) != 32
            or any(
                character not in "0123456789abcdef"
                for character in self.remote_write_backup_snapshot_id
            )
        ):
            raise ValueError("TAILNET write profile yêu cầu verified backup snapshot ID.")
        return self

    @property
    def allowed_telegram_ids(self) -> set[int]:
        if not self.telegram_allowed_user_ids.strip():
            return set()
        result: set[int] = set()
        for item in self.telegram_allowed_user_ids.split(","):
            try:
                result.add(int(item.strip()))
            except ValueError:
                continue
        return result

    @property
    def allowed_api_hosts(self) -> set[str]:
        return {
            item.strip().lower().rstrip(".")
            for item in self.api_allowed_hosts.split(",")
            if item.strip()
        }

    @property
    def system_prompt_path(self) -> Path:
        return Path(__file__).parent / "prompts" / "system.txt"

    @property
    def effective_scheduler_receipts_path(self) -> Path:
        return self.scheduler_receipts_path or (self.data_dir / "scheduler_receipts.json")

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "ollama":
            return bool(self.llm_model) and (self.llm_is_local or self.allow_remote_llm)
        if self.llm_provider == "openai":
            return self.allow_remote_llm and bool(self.openai_api_key)
        return False

    @property
    def llm_is_local(self) -> bool:
        if self.llm_provider != "ollama":
            return False
        hostname = urlparse(self.ollama_base_url).hostname
        return hostname in LOOPBACK_HOSTS

    @property
    def allowed_read_roots(self) -> list[Path]:
        roots = [item.strip() for item in self.read_file_roots.split(",") if item.strip()]
        return [Path(item).resolve() for item in roots] or [Path.cwd().resolve()]


def get_settings() -> Settings:
    """Backward-compatible entrypoint for code-owned runtime composition."""

    from src.composition import load_runtime_settings

    return load_runtime_settings()
