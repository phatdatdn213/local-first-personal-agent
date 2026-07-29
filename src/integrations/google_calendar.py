"""Optional Google Calendar integration."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class GoogleCalendarClient:
    SCOPES = ["https://www.googleapis.com/auth/calendar"]

    def __init__(self, token_path: Path, credentials_path: Path) -> None:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        creds = None
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), self.SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            elif credentials_path.exists():
                flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), self.SCOPES)
                creds = flow.run_local_server(port=0)
            else:
                raise FileNotFoundError("Thiếu google_credentials.json hoặc token")

            token_path.parent.mkdir(parents=True, exist_ok=True)
            token_path.write_text(creds.to_json(), encoding="utf-8")
            try:
                os.chmod(token_path, 0o600)
            except OSError:
                pass

        self._service = build("calendar", "v3", credentials=creds)

    def list_events(self, time_min: str, time_max: str) -> list[dict[str, Any]]:
        result = (
            self._service.events()
            .list(
                calendarId="primary",
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        events = []
        for item in result.get("items", []):
            start = item["start"].get("dateTime", item["start"].get("date", ""))
            end = item["end"].get("dateTime", item["end"].get("date", ""))
            events.append(
                {
                    "id": None,
                    "title": item.get("summary", "(no title)"),
                    "description": item.get("description", ""),
                    "start_at": start,
                    "end_at": end,
                    "location": item.get("location", ""),
                    "source": "google",
                    "external_id": item.get("id"),
                }
            )
        return events

    def create_event(
        self,
        title: str,
        start_at: str,
        end_at: str | None,
        description: str = "",
        location: str = "",
    ) -> str:
        body: dict[str, Any] = {
            "summary": title,
            "description": description,
            "location": location,
            "start": {"dateTime": start_at, "timeZone": "Asia/Ho_Chi_Minh"},
        }
        if end_at:
            body["end"] = {"dateTime": end_at, "timeZone": "Asia/Ho_Chi_Minh"}
        else:
            body["end"] = {"dateTime": start_at, "timeZone": "Asia/Ho_Chi_Minh"}

        created = self._service.events().insert(calendarId="primary", body=body).execute()
        event_id = created.get("id")
        if not isinstance(event_id, str) or not event_id:
            raise RuntimeError("Google Calendar không trả về event ID hợp lệ.")
        return event_id
