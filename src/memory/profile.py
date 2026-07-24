"""User profile management."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from src.memory.store import DataStore


@dataclass
class UserProfile:
    name: str = ""
    timezone: str = "Asia/Ho_Chi_Minh"
    language: str = "vi"
    preferences: dict[str, Any] = field(default_factory=dict)

    def to_context(self) -> str:
        lines = [
            f"- Tên: {self.name or '(chưa biết)'}",
            f"- Timezone: {self.timezone}",
            f"- Ngôn ngữ ưu tiên: {self.language}",
        ]
        if self.preferences:
            prefs = ", ".join(f"{k}={v}" for k, v in self.preferences.items())
            lines.append(f"- Sở thích: {prefs}")
        return "\n".join(lines)


class ProfileStore:
    PROFILE_KEY = "user_profile"

    def __init__(self, store: DataStore) -> None:
        self._store = store

    def load(self) -> UserProfile:
        data = self._store.get_profile_data()
        raw = data.get(self.PROFILE_KEY)
        if not raw:
            return UserProfile()
        return UserProfile(
            name=raw.get("name", ""),
            timezone=raw.get("timezone", "Asia/Ho_Chi_Minh"),
            language=raw.get("language", "vi"),
            preferences=raw.get("preferences", {}),
        )

    def save(self, profile: UserProfile) -> None:
        self._store.set_profile_field(self.PROFILE_KEY, asdict(profile))

    def update(self, **kwargs: Any) -> UserProfile:
        profile = self.load()
        for key, value in kwargs.items():
            if key == "preferences" and isinstance(value, dict):
                profile.preferences.update(value)
            elif hasattr(profile, key):
                setattr(profile, key, value)
        self.save(profile)
        return profile
