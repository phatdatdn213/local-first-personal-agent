"""Security boundary tests for the local file reader."""

from pathlib import Path

import pytest

from src.core.types import DataClassification
from src.tools.builtin.read_file import MAX_BYTES, ReadFileTool


@pytest.mark.asyncio
async def test_read_file_allows_text_inside_root(tmp_path: Path):
    target = tmp_path / "public.txt"
    target.write_text("hello", encoding="utf-8")
    result = await ReadFileTool([tmp_path]).execute(path=str(target))
    assert result.success
    assert result.output == "hello"
    assert result.classification == DataClassification.LOCAL_ONLY


@pytest.mark.asyncio
async def test_read_file_denies_escape_and_does_not_echo_path(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    result = await ReadFileTool([root]).execute(path=str(root / ".." / "outside.txt"))
    assert not result.success
    assert str(outside) not in (result.error or "")


@pytest.mark.asyncio
async def test_read_file_denies_symlink_escape(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    link = root / "link.txt"
    link.symlink_to(outside)
    result = await ReadFileTool([root]).execute(path=str(link))
    assert not result.success
    assert result.output == ""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name",
    [".env", ".env.local", "customer-token.json", "google_credentials.json", "key.pem"],
)
async def test_read_file_denies_sensitive_names(tmp_path: Path, name: str):
    target = tmp_path / name
    target.write_text("secret sentinel", encoding="utf-8")
    result = await ReadFileTool([tmp_path]).execute(path=str(target))
    assert not result.success
    assert "sentinel" not in (result.error or "")


@pytest.mark.asyncio
async def test_read_file_is_bounded_and_rejects_binary(tmp_path: Path):
    large = tmp_path / "large.txt"
    large.write_bytes(b"a" * (MAX_BYTES + 100))
    large_result = await ReadFileTool([tmp_path]).execute(path=str(large))
    assert large_result.success
    assert large_result.output.endswith("... (truncated)")
    assert len(large_result.output.encode()) < MAX_BYTES + 100

    binary = tmp_path / "binary.txt"
    binary.write_bytes(b"\xff\xfe")
    binary_result = await ReadFileTool([tmp_path]).execute(path=str(binary))
    assert not binary_result.success
    assert binary_result.output == ""
