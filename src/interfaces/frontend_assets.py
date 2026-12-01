"""One immutable, content-addressed frontend snapshot per application instance."""

from __future__ import annotations

import hashlib
import mimetypes
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from fastapi import HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import QueryParams
from starlette.types import Scope

# Literal local URLs cover static/dynamic ES imports, HTML attributes and CSS url/import.
_REFERENCE = re.compile(
    r"""(?P<quote>["'])(?P<url>(?:\.{1,2}/|/static/)[^"'\s?#]+\.(?:js|css|svg|jpg)(?:\?v=[A-Za-z0-9._-]+)?)(?P=quote)"""
)
_TEXT_SUFFIXES = {".html", ".js", ".css"}


class FrontendAssets(StaticFiles):
    """Keep bytes and transitive import identities consistent across disk edits.

    A release changes when any asset changes. Old URLs fail closed on a new app;
    a running app continues serving its original snapshot until explicit restart.
    This object neither expands the access-profile allowlist nor follows symlinks.
    """

    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory, html=False, follow_symlink=False)
        raw = {
            path.relative_to(directory).as_posix(): path.read_bytes()
            for path in sorted(directory.rglob("*"))
            if path.is_file()
            and not path.is_symlink()
            and not any(parent.is_symlink() for parent in path.parents)
        }
        digest = hashlib.sha256(b"frontend-assets-v1\0")
        for name, content in raw.items():
            digest.update(name.encode() + b"\0" + len(content).to_bytes(8, "big") + content)
        self.version = digest.hexdigest()
        self._assets = {
            name: self._rewrite(name, content, raw)
            if Path(name).suffix in _TEXT_SUFFIXES
            else content
            for name, content in raw.items()
        }

    def _rewrite(self, name: str, content: bytes, raw: dict[str, bytes]) -> bytes:
        def replace(match: re.Match[str]) -> str:
            target = urlsplit(urljoin("/static/" + name, match["url"])).path
            if not target.startswith("/static/") or target.removeprefix("/static/") not in raw:
                raise ValueError("frontend_asset_reference_missing")
            return f"{match['quote']}{target}?v={self.version}{match['quote']}"

        return _REFERENCE.sub(replace, content.decode("utf-8")).encode("utf-8")

    def dashboard(self) -> Response:
        content = self._assets.get("dashboard.html")
        if content is None:
            raise HTTPException(404, "Dashboard not found")
        return Response(content, media_type="text/html")

    async def get_response(self, path: str, scope: Scope) -> Response:
        # Retain StaticFiles' method/path/topology validation before snapshot lookup.
        await super().get_response(path, scope)
        content = self._assets.get(path)
        if content is None:
            raise HTTPException(404, "Not Found")
        query = QueryParams(scope.get("query_string", b""))
        versions = query.getlist("v")
        if versions and versions != [self.version]:
            raise HTTPException(404, "Asset release unavailable; reload dashboard")
        media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        return Response(
            b"" if scope["method"] == "HEAD" else content,
            media_type=media_type,
            headers={"content-length": str(len(content))},
        )
