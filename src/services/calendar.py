"""Calendar service — local + optional Google Calendar."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from src.config.settings import Settings
from src.memory.store import DataStore


class CalendarService:
    def __init__(self, store: DataStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self._google: Any | None = None
        self._google_loaded = False

    def _get_google(self) -> Any | None:
        if not self._settings.google_calendar_enabled:
            return None
        if self._google_loaded:
            return self._google
        self._google_loaded = True
        token_path = self._settings.google_calendar_token_path
        creds_path = self._settings.google_calendar_credentials_path
        if not token_path.exists() and not creds_path.exists():
            return None
        try:
            from src.integrations.google_calendar import GoogleCalendarClient

            self._google = GoogleCalendarClient(token_path, creds_path)
        except Exception:
            self._google = None
        return self._google

    @property
    def google_configured(self) -> bool:
        return self._settings.google_calendar_enabled and (
            self._settings.google_calendar_token_path.exists()
            or self._settings.google_calendar_credentials_path.exists()
        )

    @property
    def google_available(self) -> bool:
        return self.google_configured

    def create_event(
        self,
        title: str,
        start_at: str,
        end_at: str | None = None,
        description: str = "",
        location: str = "",
        sync_google: bool = False,
    ) -> dict[str, Any]:
        google = self._get_google() if sync_google else None
        if sync_google and google is None:
            raise RuntimeError("Google Calendar không khả dụng")

        event_id = self._store.insert_calendar_event(
            title=title,
            start_at=start_at,
            end_at=end_at,
            description=description,
            location=location,
        )
        result: dict[str, Any] = {"id": event_id, "source": "local", "title": title}

        if sync_google and google:
            external_id = google.create_event(
                title=title,
                start_at=start_at,
                end_at=end_at,
                description=description,
                location=location,
            )
            result["google_event_id"] = external_id
            result["source"] = "local+google"

        return result

    def list_events(
        self,
        days_ahead: int = 7,
        *,
        include_google: bool = True,
    ) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=days_ahead)
        local = self._store.list_calendar_events(
            start_from=now.isoformat(),
            start_to=end.isoformat(),
        )

        google = self._get_google() if include_google else None
        if google:
            try:
                google_events = google.list_events(
                    time_min=now.isoformat(),
                    time_max=end.isoformat(),
                )
                seen = {e.get("external_id") for e in local if e.get("external_id")}
                for ge in google_events:
                    if ge.get("external_id") not in seen:
                        local.append(ge)
                local.sort(key=lambda e: e.get("start_at", ""))
            except Exception:
                # Google failure must not break the local calendar view.
                return local

        return local

    def delete_event(self, event_id: int) -> bool:
        """Delete a local event only; never mutate an external calendar."""
        return self._store.delete_calendar_event(event_id)
