"""Read-only dashboard projections of explicitly configured Obsidian vaults."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from json import JSONDecoder
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core.todo_request import FOOD_REPEAT_INTERVALS, FoodRepeatRule, parse_food_repeat_rule

MAX_NOTE_BYTES = 256 * 1024
MAX_DIRECTORY_ENTRIES = 512
MAX_ROWS = 40
MAX_WORK_NOTES = 160
AI_CRM_PROJECT_TITLE = "Chất lượng bot AI CRM"
_AI_CRM_REPORT_DIR = "20_PROJECTS/AI_CRM/TASK_NOTES"
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
NOTE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
WIKI = re.compile(r"\[\[([^\[\]]+?)\]\]")


def _plain(value: str, limit: int = 240) -> str:
    value = WIKI.sub(lambda match: match[1].replace(r"\|", "|").split("|")[-1], value)
    return " ".join(value.replace("**", "").replace("`", "").split())[:limit]


def _day(value: str) -> str:
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value).isoformat()
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", value):
            return datetime.strptime(value, "%d/%m/%Y").date().isoformat()
    except ValueError:
        pass
    return ""


def _parts(path: str) -> tuple[str, ...]:
    parts = tuple(path.split("/"))
    if any(not part or part in {".", ".."} or "\\" in part for part in parts):
        raise ValueError("invalid_note_path")
    return parts


@contextmanager
def _directory(start: int, parts: tuple[str, ...]) -> Iterator[int]:
    fd = os.dup(start)
    try:
        for part in parts:
            next_fd = os.open(part, DIRECTORY_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd
    finally:
        os.close(fd)


class Vault:
    def __init__(self, fd: int, name: str) -> None:
        self.fd = fd
        self.name = name

    def read(self, path: str) -> str:
        *parents, name = _parts(path)
        if not name.endswith(".md"):
            raise ValueError("invalid_note_path")
        with _directory(self.fd, tuple(parents)) as directory:
            with os.fdopen(os.open(name, NOTE_FLAGS, dir_fd=directory), "rb") as note:
                before = os.fstat(note.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                    raise ValueError("invalid_note_type")
                data = note.read(MAX_NOTE_BYTES + 1)
                after = os.fstat(note.fileno())
        if len(data) > MAX_NOTE_BYTES or before.st_mtime_ns != after.st_mtime_ns:
            raise ValueError("invalid_note_read")
        return data.decode("utf-8-sig")

    def names(self, path: str, *, directories: bool = False) -> list[str]:
        with _directory(self.fd, _parts(path)) as fd, os.scandir(fd) as entries:
            names = []
            for index, entry in enumerate(entries):
                if index >= MAX_DIRECTORY_ENTRIES:
                    raise ValueError("directory_limit")
                if directories:
                    include = entry.is_dir(follow_symlinks=False)
                else:
                    include = entry.name.endswith(".md") and entry.is_file(follow_symlinks=False)
                if include and not entry.name.startswith("."):
                    names.append(entry.name)
            return sorted(names)

    def item(
        self, path: str, title: str, *, status: str = "", detail: str = "", day: str = ""
    ) -> dict[str, str]:
        return {
            "note_id": sha256(path.encode()).hexdigest(),
            "title": _plain(title),
            "status": _plain(status),
            "detail": _plain(detail, 450),
            "date": day,
            "url": "obsidian://open?" + urlencode({"vault": self.name, "file": path}),
        }


def _heading(text: str, fallback: str) -> str:
    return next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), fallback)


def _section(text: str, name: str) -> str:
    match = re.search(rf"^## {re.escape(name)}[ \t]*\r?$\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if match is None:
        raise ValueError("missing_section")
    return match[1]


def _table(
    text: str, first_column: str, width: int, *, multiple: bool = False
) -> Iterator[list[str]]:
    started = False
    found = False
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            if started:
                if not multiple:
                    break
                started = False
            continue
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if not started:
            started = bool(cells and cells[0] == first_column)
            found = found or started
        elif not re.fullmatch(r"[-: ]+", cells[0]):
            if len(cells) != width:
                raise ValueError("invalid_table_row")
            yield cells
    if not found:
        raise ValueError("missing_table")


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("missing_frontmatter")
    values = {}
    for line in lines[1 : lines.index("---", 1)]:
        key, delimiter, value = line.partition(":")
        if delimiter and key in {
            "trang_thai",
            "buoc_tiep_theo",
            "buoc_id",
            "cho_ai",
            "han",
            "tailnet_calendar",
            "tailnet_title",
        }:
            if key in values:
                raise ValueError("duplicate_property")
            values[key] = value.strip().strip("\"'")
    return values


FOOD_GROUPS = {
    "chot-booking": "Chốt booking, nhận brief, lên lịch quay",
    "san-xuat-clip": "Quay, dựng, lồng tiếng",
    "dang-bai": "Đăng bài",
    "nhan-thanh-toan": "Nhận thanh toán",
}
FOOD_POSTING_LABELS = {
    "": "Chưa xác minh",
    "chua_dang": "Chưa đăng",
    "da_dang": "Đã đăng",
}
FOOD_PAYMENT_LABELS = {
    "": "Chưa xác minh",
    "chua": "Chưa nhận thanh toán",
    "mot_phan": "Đã nhận một phần",
    "da_du": "Đã nhận đủ",
}
FOOD_BOOKING_ID = re.compile(r"BK-\d{4}-\d+")
_FOOD_STEP_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,47}")
_FOOD_JOURNAL_TRANSITION = re.compile(r"`([a-z0-9._-]+)`\s*→\s*`([a-z0-9._-]+)`")


@dataclass(frozen=True)
class FoodBooking:
    booking: str
    projection_id: int
    title: str
    url: str
    group: str = ""
    status: str = ""
    posting: str = ""
    payment: str = ""
    step: str = ""
    detail: str = ""
    waiting_for: str = ""
    due: str = ""
    previous_step: str = ""
    evidence: str = ""
    issue: str = ""

    @property
    def legacy_step_marker(self) -> str:
        return f"food-step:{self.booking}:{sha256(self.step.encode()).hexdigest()}" if self.step else ""


def _food_fields(note: str, keys: frozenset[str] = frozenset({
    "loai", "id", "nhom_todo", "trang_thai", "buoc_id", "buoc_tiep_theo",
    "han", "cho_ai", "tieu_de_tailnet", "tailnet_title", "dang_bai", "thanh_toan",
})) -> dict[str, str]:
    lines = note.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("missing_frontmatter")
    values = {}
    for line in lines[1 : lines.index("---", 1)]:
        key, _, value = line.partition(":")
        if key not in keys:
            continue
        if key in values:
            raise ValueError("duplicate_property")
        value = value.strip()
        if value.startswith('"'):
            # Obsidian emits double-quoted strings with JSON-compatible escapes.
            decoded, end = JSONDecoder().raw_decode(value)
            suffix = value[end:].lstrip()
            if suffix and not suffix.startswith("#"):
                raise ValueError("invalid_food_property")
            value = decoded
        elif value.startswith("'"):
            quoted = re.fullmatch(r"'((?:[^']|'')*)'\s*(?:#.*)?", value)
            if quoted is None:
                raise ValueError("invalid_food_property")
            value = quoted[1].replace("''", "'")
        elif value.startswith(("[", "{", "|", ">", "&", "*", "!")):
            raise ValueError("unsupported_food_property")
        else:
            value = re.split(r"(?:^|\s+)#", value, maxsplit=1)[0].rstrip()
            if value.casefold() in {"null", "~"}:
                value = ""
        values[key] = value
    return values


def read_food_repeat_rules(root: Path | None) -> list[FoodRepeatRule]:
    if root is None:
        return []
    rules = []
    try:
        with _open_vault(root) as vault:
            for identity, interval in FOOD_REPEAT_INTERVALS.items():
                try:
                    fields = _food_fields(
                        vault.read(f"40-Quy-trinh/Lich-dinh-ky-Food/{identity}.md"),
                        frozenset({
                            "loai", "id", "ten", "tan_suat", "mui_gio",
                            "gio_nhac", "ngay_trong_thang", "quy_tac_ky",
                        }),
                    )
                except (OSError, ValueError):
                    continue
                monthly = interval == "monthly"
                expected = {
                    "loai": "lich_dinh_ky",
                    "id": identity,
                    "tan_suat": "hang_thang" if monthly else "hang_ngay",
                    "mui_gio": "Asia/Ho_Chi_Minh",
                    "ngay_trong_thang": "1" if monthly else "",
                    "quy_tac_ky": "thang_truoc" if monthly else "ngay_hien_tai",
                }
                title = _plain(fields.get("ten", ""), 160)
                rule = FoodRepeatRule(identity, title, fields.get("gio_nhac", ""))
                if title and all(fields.get(k, "") == v for k, v in expected.items()):
                    if parse_food_repeat_rule(rule.description) is not None:
                        rules.append(rule)
    except (OSError, ValueError):
        return []
    return rules


def read_food_repeat_results(root: Path | None, markers: list[str]) -> dict[str, str]:
    """Resolve only canonical result paths for known, existing Todo occurrences."""
    if root is None or not markers:
        return {}
    evidence = {}
    try:
        with _open_vault(root) as vault:
            for marker in markers:
                prefix, _, rest = marker.partition(":")
                identity, _, period = rest.partition(":")
                if prefix != "food-repeat" or identity not in FOOD_REPEAT_INTERVALS:
                    continue
                monthly = FOOD_REPEAT_INTERVALS[identity] == "monthly"
                pattern = r"\d{4}-\d{2}" if monthly else r"\d{4}-\d{2}-\d{2}"
                if not re.fullmatch(pattern, period):
                    continue
                suffix = "Food" if monthly else identity
                try:
                    note = vault.read(f"60-Review/{period}-{suffix}.md")
                    fields = _food_fields(note, frozenset({"ma_viec", "ky", "trang_thai"}))
                except (OSError, ValueError):
                    continue
                if fields == {"ma_viec": identity, "ky": period, "trang_thai": "hoan_tat"}:
                    evidence[marker] = sha256(note.encode()).hexdigest()
    except (OSError, ValueError):
        return {}
    return evidence


def _food_journal(note: str, booking: str, step: str) -> tuple[str, str]:
    if not step:
        return "", ""
    try:
        section = _section(note, "Nhật ký quyết định")
    except ValueError:
        return "", ""
    for line in reversed(section.splitlines()):
        if booking not in line.split(" · "):
            continue
        match = _FOOD_JOURNAL_TRANSITION.search(line)
        if match and match[2] == step and _FOOD_STEP_ID.fullmatch(match[1]):
            return match[1], _plain(line.lstrip("- "), 450)
    return "", ""


def _link(cell: str, prefix: str) -> str:
    match = WIKI.search(cell)
    if match is None:
        return ""
    path = match[1].replace(r"\|", "|").split("|", 1)[0]
    if not path.startswith(prefix):
        return ""
    _parts(path)
    return path if path.endswith(".md") else path + ".md"


def _personal_os(vault: Vault, *, ai_crm_only: bool = False) -> dict[str, list[dict[str, str]]]:
    crm_notes = _AI_CRM_REPORT_DIR
    quality: list[dict[str, str]] = []
    weekly: list[dict[str, str]] = []
    try:
        crm_files = vault.names(crm_notes)
    except FileNotFoundError:
        crm_files = []
    for name in reversed(crm_files):
        match = re.fullmatch(
            r"(\d{4}-\d{2}-\d{2})_(CHAM_PHIEN_(\d{2}(?:_\d{2}){1,2})|BAO_CAO_TUAN_BOT)\.md",
            name,
        )
        if match is None:
            continue
        day = _day(match[1])
        if not day:
            continue
        path = f"{crm_notes}/{name}"
        note = vault.read(path)
        recorded = _metadata(note, "status")
        session = match[3].split("_") if match[3] else []
        fallback = "Báo cáo tuần chất lượng bot"
        if session:
            fallback = f"Chấm phiên bot {'–'.join(session[:-1])}/{session[-1]}"
        target = quality if session else weekly
        if len(target) < 8:
            target.append(vault.item(path, _heading(note, fallback), status=recorded, day=day))
        if len(quality) == 8 and len(weekly) == 8:
            break
    reports: list[str] = []
    projects = (
        ["AI_CRM"] if ai_crm_only else vault.names("20_PROJECTS", directories=True)[:MAX_ROWS]
    )
    for project in projects:
        directory = f"20_PROJECTS/{project}/TASK_NOTES"
        try:
            reports.extend(
                f"{directory}/{name}"
                for name in vault.names(directory)
                if re.match(r"\d{4}-\d{2}-\d{2}_(RUN_TEST|TEST_TONG)[_\.]", name)
            )
        except FileNotFoundError:
            continue
    results = []
    for path in sorted(reports, key=lambda path: PurePosixPath(path).name, reverse=True)[:12]:
        note = vault.read(path)
        summary = next(
            (line.strip() for line in note.splitlines() if line.startswith("## Kết quả")), ""
        )
        detail = _section(note, summary[3:]) if summary else ""
        results.append(
            vault.item(
                path,
                _heading(note, "Kết quả kiểm thử"),
                detail=detail,
                day=_day(PurePosixPath(path).name[:10]),
            )
        )
    return {
        "Theo dõi chất lượng bot AI CRM": quality,
        "Báo cáo tuần": weekly,
        "Báo cáo kiểm thử": results,
    }


def _work_knowledge(
    vault: Vault, *, include_food: bool = True
) -> dict[str, list[dict[str, str]]]:
    work = []
    notes_read = 0
    for category in vault.names("10-Cong-viec", directories=True)[:MAX_ROWS]:
        directory = f"10-Cong-viec/{category}"
        for name in vault.names(directory):
            if not re.fullmatch(r"(?:BK|TR|PB|EX)-\d{4}-\d+\.md", name):
                continue
            if not include_food and category == "Food" and name.startswith("BK-"):
                continue
            notes_read += 1
            if notes_read > MAX_WORK_NOTES:
                raise ValueError("work_note_limit")
            path = f"{directory}/{name}"
            note = vault.read(path)
            fields = _frontmatter(note)
            status = fields.get("trang_thai", "")
            if status in {"Hoàn tất", "Hủy", "Dừng"}:
                continue
            if not status:
                raise ValueError("missing_status")
            day = _day(fields.get("han", ""))
            detail = fields.get("buoc_tiep_theo", "")
            if fields.get("cho_ai"):
                detail += f" · Chờ: {fields['cho_ai']}"
            item = vault.item(path, _heading(note, name), status=status, detail=detail, day=day)
            if day:
                item["reminder_key"] = item["note_id"]
                tailnet_title = _plain(fields.get("tailnet_title", ""), 120)
                if tailnet_title:
                    item["tailnet_title"] = tailnet_title
            work.append(item)
            if len(work) >= MAX_ROWS:
                break
        if len(work) >= MAX_ROWS:
            break
    return {
        "Đang làm": [item for item in work if item["status"] == "Đang làm"],
        "Đang chờ": [item for item in work if item["status"] == "Đang chờ"],
        "Hạn theo dõi": sorted(
            (item for item in work if item["date"]), key=lambda item: item["date"]
        ),
    }


def _learning_overview(vault: Vault, curriculum: str, note: str) -> list[dict[str, str]]:
    units = []
    for stage in re.findall(r"^## (Giai đoạn \d+[^\r\n]*)", note, re.M)[:8]:
        for row in _table(_section(note, stage), "LU", 7):
            identity = _plain(row[0])
            if re.fullmatch(r"(?:LU|CAP)-\d+", identity) is None:
                continue
            path = _link(row[0], "10_LEARN/LU-")
            status = row[6]
            item = vault.item(
                path or curriculum,
                f"{identity} · {row[1]}",
                status=(
                    "Đã học xong"
                    if status.startswith("DONE")
                    else "Đang học"
                    if status.startswith("IN_PROGRESS")
                    else "Trong lộ trình"
                    if status in {"", "—", "-"}
                    else status
                ),
                detail=row[5],
            )
            item["curriculum_stage"] = stage
            item["unit_kind"] = "capstone" if identity.startswith("CAP-") else "lesson"
            if not path:
                item.pop("note_id")
                item["url"] = ""
            units.append(item)
            if len(units) >= MAX_ROWS:
                break
        if len(units) >= MAX_ROWS:
            break
    if not units:
        return []
    lessons = [item for item in units if item["unit_kind"] == "lesson"]
    completed = sum(item["status"] == "Đã học xong" for item in lessons)
    status = f"{completed}/{len(lessons)} bài đã học · {len(units) - len(lessons)} bài tổng hợp"
    current = next((item["title"] for item in lessons if item["status"] == "Đang học"), "")
    if current:
        status += f" · Đang học {current.split(' · ', 1)[0]}"
    try:
        home = vault.read("00_HOME/HOME.md")
        goal_section = _section(home, "Mục đích (một câu)").strip()
        goal = re.split(r"\r?\n[ \t]*\r?\n", goal_section, maxsplit=1)[0]
    except (OSError, ValueError):
        goal = "Phát triển năng lực AI Strategist qua từng bài, câu hỏi ôn và bài áp dụng."
    return [
        vault.item(curriculum, "Phát triển năng lực AI Strategist", status=status, detail=goal),
        *units,
    ]


def _strategist(vault: Vault) -> dict[str, list[dict[str, str]]]:
    curriculum = "10_LEARN/CURRICULUM.md"
    study: list[dict[str, str]] = []
    reviews: list[dict[str, str]] = []
    samples: list[dict[str, str]] = []
    material_groups: dict[str, list[dict[str, str]]] = {}
    sample_index: dict[tuple[str, str], list[dict[str, str]]] = {}
    for name in vault.names("50_WORK_SAMPLES"):
        if re.fullmatch(r"WS-\d+_.+\.md", name):
            sample_path = f"50_WORK_SAMPLES/{name}"
            sample = vault.read(sample_path)
            item = vault.item(
                sample_path, _heading(sample, name), status=_metadata(sample, "document_state")
            )
            samples.append(item)
            sample_index.setdefault(
                (_metadata(sample, "lu_id"), _metadata(sample, "ws_id")), []
            ).append(item)
        if len(samples) >= MAX_ROWS:
            break
    note = vault.read(curriculum)
    overview = _learning_overview(vault, curriculum, note)
    for row in _table(note, "LU", 7, multiple=True):
        if len(study) >= MAX_ROWS:
            break
        if not row[6].startswith("IN_PROGRESS"):
            continue
        path = _link(row[0], "10_LEARN/LU-")
        study.append(vault.item(path or curriculum, row[1], status=row[6], detail=row[5]))
        if path:
            unit = _plain(row[0])
            parent = PurePosixPath(path).parent
            materials: list[dict[str, str]] | None = None
            if (
                re.fullmatch(r"LU-\d+", unit)
                and parent.parent == PurePosixPath("10_LEARN")
                and PurePosixPath(path).name == f"{unit}.md"
            ):
                materials = material_groups.setdefault(f"Tài liệu · {unit}", [])
                sample_id = re.match(r"WS-\d+\b", row[5])
                if sample_id:
                    related = sample_index.get((unit, sample_id[0]), [])
                    if len(related) == 1:
                        materials.append({**related[0], "detail": "Bài áp dụng theo lộ trình"})
                summary = str(parent / "TOM_TAT.md")
                try:
                    summary_note = vault.read(summary)
                except (OSError, ValueError):
                    pass
                else:
                    materials.append(vault.item(summary, _heading(summary_note, "Tóm tắt bài học")))
            review = str(parent / "RETRIEVAL.md")
            try:
                review_note = vault.read(review)
            except FileNotFoundError:
                continue
            if materials is not None:
                materials.insert(
                    0,
                    {
                        **vault.item(review, f"{unit} · Câu hỏi tự ôn"),
                        "learning_kind": "retrieval",
                    },
                )
            schedule = _section(review_note, "Lịch")
            tailnet_title = _plain(_metadata(review_note, "tailnet_title"), 120)
            for mark, _, day, result in _table(schedule, "Mốc", 4):
                item = vault.item(
                    review, f"{_plain(row[0])} · Ôn {mark}", detail=result, day=_day(day)
                )
                item["lesson_title"] = _plain(row[1], 120)
                if item["date"] and not result and mark in {"+1", "+5", "+30"}:
                    item["reminder_key"] = sha256(f"{review}:{mark}".encode()).hexdigest()
                    if tailnet_title:
                        item["tailnet_title"] = tailnet_title
                reviews.append(item)
    return {
        **({"Lộ trình học": overview} if overview else {}),
        "Đang học": study,
        **{name: rows for name, rows in material_groups.items() if rows},
        "Lịch ôn": reviews[:MAX_ROWS],
        "Bài áp dụng": samples,
    }


def _rd_lab(vault: Vault) -> dict[str, list[dict[str, str]]]:
    register = "00_HOME/RESEARCH_REGISTER.md"
    rows = _table(_section(vault.read(register), "Thread"), "ID", 8)
    items = []
    for identity, title, question, stage, confidence, uncertainty, _, day in rows:
        items.append(
            vault.item(
                _link(identity, "20_THREADS/R-") or register,
                f"{_plain(identity)} · {title}",
                status=stage,
                detail=f"{question} · Tin cậy: {confidence} · Bất định: {uncertainty}",
                day=_day(day),
            )
        )
        if len(items) >= MAX_ROWS:
            break
    return {"Đề tài nghiên cứu": items}


Reader = Callable[[Vault], dict[str, list[dict[str, str]]]]
READERS: dict[str, Reader] = {
    "personal_os": _personal_os,
    "work_knowledge": _work_knowledge,
    "strategist_lab": _strategist,
    "rd_lab": _rd_lab,
}


@contextmanager
def _open_vault(root: Path) -> Iterator[Vault]:
    if not root.is_absolute() or not root.name or ".." in root.parts:
        raise ValueError("invalid_root")
    base = os.open(root.anchor, DIRECTORY_FLAGS)
    try:
        with _directory(base, root.parts[1:]) as fd:
            yield Vault(fd, root.name)
    finally:
        os.close(base)


def _snapshot(root: Path | None, reader: Reader) -> dict[str, object]:
    if root is None:
        return {"status": "not_configured"}
    try:
        with _open_vault(root) as vault:
            groups = reader(vault)
    except OSError:
        return {"status": "unavailable"}
    except ValueError:
        return {"status": "invalid_source"}
    return {"status": "ready", "read_at": datetime.now(UTC).isoformat(), "groups": groups}


def read_workspace_note(root: Path | None, source: str, note_id: str) -> str | None:
    reader = READERS.get(source)
    if root is None or reader is None or re.fullmatch(r"[0-9a-f]{64}", note_id) is None:
        return None
    try:
        with _open_vault(root) as vault:
            for group in reader(vault).values():
                for item in group:
                    if item.get("note_id") != note_id:
                        continue
                    return _note_body(vault.read(_item_path(item)))
    except (OSError, ValueError):
        return None
    return None


def _item_path(item: dict[str, str]) -> str:
    return parse_qs(urlsplit(item["url"]).query)["file"][0]


def _note_body(note: str) -> str:
    return re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", "", note, count=1, flags=re.S).strip()


def read_connected_note_content(root: Path | None, source: str, note_id: str) -> str | None:
    body = read_workspace_note(root, source, note_id)
    if body is None or source != "personal_os":
        return body
    return _personal_os_result_sections(body)


def _personal_os_result_sections(body: str) -> str:
    # Personal OS connects report results, independent of any adjacent runbook or transcript.
    sections = re.split(r"(?m)(?=^##[ \t]+)", body)
    return "\n\n".join(
        section.strip()
        for section in sections
        if re.match(r"^##[ \t]+(?:Kết quả|Tổng kết|Kết luận|Điểm số)\b", section, re.IGNORECASE)
    )


def _metadata(note: str, key: str) -> str:
    header = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", note, re.S)
    if header is None:
        return ""
    values = re.findall(rf"^{re.escape(key)}:[ \t]*([^\r\n]*)", header[1], re.M)
    return values[0].strip().strip("\"'") if len(values) == 1 else ""


def _linked_research(personal: Vault, research: Vault) -> dict[str, list[dict[str, str]]]:
    candidates: dict[str, dict[str, str]] = {}
    ambiguous = set()
    for group in _rd_lab(research).values():
        for item in group:
            path = _item_path(item)
            match = re.fullmatch(r"20_THREADS/(R-\d{3})_[^/]+/(R-\d{3}-KC\d+)_[^/]+\.md", path)
            if match is None or not match[2].startswith(f"{match[1]}-"):
                continue
            try:
                note = research.read(path)
            except (OSError, ValueError):
                continue
            if (
                _metadata(note, "candidate_id") != match[2]
                or _metadata(note, "promotion_status") != "APPROVED"
            ):
                continue
            if match[2] in candidates:
                ambiguous.add(match[2])
            candidates[match[2]] = research.item(
                path, _heading(note, match[2]), status="Hồ sơ duyệt nghiên cứu"
            )

    adopted, evidence = [], {}
    if not candidates:
        return {"personal_os": [], "rd_lab": []}
    for project in personal.names("20_PROJECTS", directories=True)[:16]:
        directory = f"20_PROJECTS/{project}/TEST"
        try:
            packages = personal.names(directory, directories=True)[:16]
        except FileNotFoundError:
            continue
        for package in packages:
            path = f"{directory}/{package}/00_RUNBOOK_HOME.md"
            try:
                note = personal.read(path)
            except (OSError, ValueError):
                continue
            identity = _metadata(note, "promoted_from")
            if (
                identity not in candidates
                or identity in ambiguous
                or _metadata(note, "canonical") != "true"
            ):
                continue
            candidate = candidates[identity]
            adopted.append(
                {
                    **personal.item(
                        path, _heading(note, package), status="Runbook Personal OS", detail=identity
                    ),
                    "note_source": "personal_os",
                }
            )
            evidence[candidate["note_id"]] = {**candidate, "note_source": "rd_lab"}
            thread = str(PurePosixPath(_item_path(candidate)).parent)
            for reference in dict.fromkeys(
                re.findall(r"`RD_LAB/(20_THREADS/[^`\r\n]+\.md)`", note)
            ):
                if not reference.startswith(f"{thread}/") or len(evidence) >= MAX_ROWS:
                    continue
                try:
                    evidence_note = research.read(reference)
                except (OSError, ValueError):
                    continue
                if reference == _item_path(candidate):
                    continue
                evidence_item = research.item(
                    reference,
                    _heading(evidence_note, PurePosixPath(reference).stem),
                    status="Bằng chứng tham chiếu",
                    detail=identity,
                )
                evidence[evidence_item["note_id"]] = {**evidence_item, "note_source": "rd_lab"}
            if len(adopted) >= 12:
                return {"personal_os": list(evidence.values()), "rd_lab": adopted}
    return {"personal_os": list(evidence.values()), "rd_lab": adopted}


def _research_links(
    personal_os: Path | None, rd_lab: Path | None
) -> dict[str, list[dict[str, str]]]:
    if personal_os is None or rd_lab is None:
        return {}
    try:
        with _open_vault(personal_os) as personal, _open_vault(rd_lab) as research:
            return _linked_research(personal, research)
    except (OSError, ValueError):
        return {}


def read_linked_workspace_note(
    personal_os: Path | None, rd_lab: Path | None, source: str, note_id: str
) -> str | None:
    if source not in {"personal_os", "rd_lab"} or re.fullmatch(r"[0-9a-f]{64}", note_id) is None:
        return None
    root = personal_os if source == "personal_os" else rd_lab
    if root is None:
        return None
    for rows in _research_links(personal_os, rd_lab).values():
        for row in rows:
            if row["note_source"] != source or row["note_id"] != note_id:
                continue
            try:
                with _open_vault(root) as vault:
                    return _note_body(vault.read(_item_path(row)))
            except (OSError, ValueError):
                return None
    return None


def read_reminder_source(root: Path | None, source: str, key: str) -> dict[str, str] | None:
    if root is None or source not in {"work_knowledge", "strategist_lab"}:
        return None
    try:
        with _open_vault(root) as vault:
            for rows in READERS[source](vault).values():
                for row in rows:
                    if row.get("reminder_key") == key:
                        return row
    except (OSError, ValueError):
        return None
    return None


def read_workspace_vaults(
    *,
    personal_os: Path | None,
    work_knowledge: Path | None,
    strategist_lab: Path | None,
    rd_lab: Path | None,
) -> dict[str, dict[str, object]]:
    snapshots = {
        "personal_os": _snapshot(personal_os, _personal_os),
        "work_knowledge": _snapshot(work_knowledge, _work_knowledge),
        "strategist_lab": _snapshot(strategist_lab, _strategist),
        "rd_lab": _snapshot(rd_lab, _rd_lab),
    }
    if all(snapshots[source]["status"] == "ready" for source in ("personal_os", "rd_lab")):
        relations = _research_links(personal_os, rd_lab)
        for source, title in (
            ("personal_os", "Bằng chứng từ RD_LAB"),
            ("rd_lab", "Đã áp dụng trong Personal OS"),
        ):
            groups = snapshots[source].get("groups")
            if isinstance(groups, dict) and relations.get(source):
                groups[title] = relations[source]
    return snapshots


def read_workspace_calendar_events(
    *,
    work_knowledge: Path | None,
    strategist_lab: Path | None,
    timezone_name: str,
    days_ahead: int,
    tailnet: bool = False,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    """Project dated vault rows as read-only, all-day Calendar items."""
    if type(days_ahead) is not int or days_ahead < 1:
        raise ValueError("workspace_calendar_days_invalid")
    try:
        zone = ZoneInfo(timezone_name)
    except (TypeError, ZoneInfoNotFoundError) as error:
        raise ValueError("workspace_calendar_timezone_invalid") from error
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("workspace_calendar_now_invalid")
    first_day = instant.astimezone(zone).date()
    last_day = first_day + timedelta(days=days_ahead)
    snapshots = {
        "work_knowledge": _snapshot(work_knowledge, _work_knowledge),
        "strategist_lab": _snapshot(strategist_lab, _strategist),
    }
    selected = (
        ("work_knowledge", "Hạn theo dõi"),
        ("strategist_lab", "Lịch ôn"),
    )
    events: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for source, group_name in selected:
        snapshot = snapshots[source]
        groups = snapshot.get("groups")
        if snapshot.get("status") != "ready" or not isinstance(groups, dict):
            continue
        rows = groups.get(group_name)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            identity = row.get("reminder_key")
            raw_day = row.get("date")
            title = _tailnet_calendar_title(source, row) if tailnet else row.get("title")
            if (
                not isinstance(identity, str)
                or re.fullmatch(r"[0-9a-f]{64}", identity) is None
                or not isinstance(raw_day, str)
                or not isinstance(title, str)
                or not title.strip()
            ):
                continue
            try:
                event_day = date.fromisoformat(raw_day)
            except ValueError:
                continue
            key = (source, identity)
            if key in seen or not first_day <= event_day <= last_day:
                continue
            seen.add(key)
            start = datetime.combine(event_day, time.min, zone)
            digest = sha256(f"{source}:{identity}".encode()).digest()
            # Keep the ID exact in browser JavaScript (53-bit safe integers).
            stable_id = -(int.from_bytes(digest[:8], "big") >> 11 or 1)
            events.append(
                {
                    "id": stable_id,
                    "title": _plain(title),
                    "start_at": start.isoformat(),
                    "end_at": (start + timedelta(days=1)).isoformat(),
                    "source": f"vault:{source}",
                    "all_day": True,
                }
            )
    events.sort(
        key=lambda event: (
            str(event["start_at"]),
            str(event["source"]),
            str(event["id"]),
        )
    )
    return events


def _projection_id(source: str, identity: str) -> int:
    digest = sha256(f"{source}:{identity}".encode()).digest()
    return -(int.from_bytes(digest[:8], "big") >> 11 or 1)


def _projection_timestamp(day: str) -> str:
    return f"{day}T00:00:00+07:00" if _day(day) else "1970-01-01T00:00:00+07:00"


def read_workspace_todo_projections(
    root: Path | None, *, include_food: bool = True
) -> list[dict[str, object]]:
    """Project actionable Work Knowledge identities as immutable Todo-shaped rows."""
    snapshot = _snapshot(root, lambda vault: _work_knowledge(vault, include_food=include_food))
    groups = snapshot.get("groups")
    if snapshot.get("status") != "ready" or not isinstance(groups, dict):
        return []
    projected: list[dict[str, object]] = []
    seen: set[str] = set()
    for group_name in ("Đang làm",):
        rows = groups.get(group_name)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            note_id = row.get("note_id")
            try:
                path = PurePosixPath(_item_path(row))
                identity = path.stem
            except (KeyError, ValueError):
                continue
            if (
                not isinstance(note_id, str)
                or re.fullmatch(r"[0-9a-f]{64}", note_id) is None
                or re.fullmatch(r"(?:BK|TR|PB|EX)-\d{4}-\d+", identity) is None
                or note_id in seen
            ):
                continue
            seen.add(note_id)
            work_title = row.get("title")
            display_title = (
                _plain(f"{identity} · {work_title}", 256)
                if isinstance(work_title, str) and work_title
                else identity
            )
            projected.append(
                {
                    "id": _projection_id("work_knowledge", note_id),
                    "title": display_title,
                    "description": f"Từ Work Knowledge · {group_name} · Chỉ đọc",
                    "due_at": row.get("date") or None,
                    "remind_at": None,
                    "completed": False,
                    "archived_at": None,
                    "status": "active",
                    "source": "vault:work_knowledge",
                    "read_only": True,
                }
            )
    return projected


def read_food_bookings(root: Path | None) -> list[FoodBooking]:
    """Read bounded booking snapshots, retaining invalid identities for reconciliation."""
    if root is None:
        return []
    result = []
    claimed_ids: dict[str, int] = {}
    try:
        with _open_vault(root) as vault:
            directory = "10-Cong-viec/Food"
            paths = [
                name for name in vault.names(directory)
                if FOOD_BOOKING_ID.fullmatch(name.removesuffix(".md"))
            ]
            if len(paths) > MAX_WORK_NOTES:
                return []
            for name in paths:
                booking = name.removesuffix(".md")
                path = f"{directory}/{name}"
                item = vault.item(path, booking)
                projection_id = _projection_id("work_knowledge", item["note_id"])
                try:
                    note = vault.read(path)
                    fields = _food_fields(note)
                except (OSError, ValueError):
                    result.append(FoodBooking(
                        booking, projection_id, booking, item["url"], issue="Không đọc được hồ sơ"
                    ))
                    continue
                kind = fields.get("loai", "")
                if kind and kind != "booking":
                    continue
                identity = fields.get("id", "")
                if FOOD_BOOKING_ID.fullmatch(identity):
                    claimed_ids[identity] = claimed_ids.get(identity, 0) + 1
                group = fields.get("nhom_todo", "")
                step = fields.get("buoc_id", "")
                status = fields.get("trang_thai", "")
                posting = fields.get("dang_bai", "")
                payment = fields.get("thanh_toan", "")
                due_raw = fields.get("han", "")
                due = _day(due_raw)
                previous_step, evidence = _food_journal(note, booking, step)
                issue = ""
                if kind != "booking" or identity != booking:
                    issue = "Loại hồ sơ hoặc mã booking không khớp"
                elif group and group not in FOOD_GROUPS:
                    issue = "Nhóm Todo chưa được hỗ trợ"
                elif status not in {"Đang làm", "Đang chờ", "Hoàn tất"}:
                    issue = "Trạng thái booking cần kiểm tra"
                elif posting not in FOOD_POSTING_LABELS or payment not in FOOD_PAYMENT_LABELS:
                    issue = "Mốc đăng bài hoặc thanh toán cần kiểm tra"
                elif status == "Hoàn tất" and (posting != "da_dang" or payment != "da_du"):
                    issue = "Hồ sơ ghi hoàn tất nhưng chưa xác nhận cả hai mốc"
                elif status != "Hoàn tất" and (
                    (group and not step) or (step and not _FOOD_STEP_ID.fullmatch(step))
                    or (due_raw and not due)
                ):
                    issue = "Mã bước hoặc hạn cần kiểm tra"
                result.append(FoodBooking(
                    booking=booking,
                    projection_id=projection_id,
                    title=_plain(
                        fields.get("tieu_de_tailnet") or fields.get("tailnet_title")
                        or _heading(note, booking), 160
                    ) or booking,
                    url=item["url"],
                    group=group if group in FOOD_GROUPS else "",
                    status=status if status in {
                        "Đang làm", "Đang chờ", "Hoàn tất", "Mới", "Hủy", "Dừng", "Cần đối soát",
                    } else "",
                    posting=posting if posting in FOOD_POSTING_LABELS else "",
                    payment=payment if payment in FOOD_PAYMENT_LABELS else "",
                    step=step if _FOOD_STEP_ID.fullmatch(step) else "",
                    detail=_plain(fields.get("buoc_tiep_theo", ""), 450),
                    waiting_for=_plain(fields.get("cho_ai", ""), 120) if status == "Đang chờ" else "",
                    due=due,
                    previous_step=previous_step,
                    evidence=evidence,
                    issue=issue,
                ))
    except (OSError, ValueError):
        return []
    return [
        replace(row, issue="Trùng mã booking") if claimed_ids.get(row.booking, 0) > 1 else row
        for row in result
    ]


def read_workspace_note_projections(
    root: Path | None,
    source: Literal["personal_os", "strategist_lab"],
    *,
    omit_ai_crm_reports: bool = False,
) -> list[dict[str, object]]:
    """List only notes selected by the vault's work or learning views."""
    label, slug_source = {
        "personal_os": ("Personal OS", "personal-os"),
        "strategist_lab": ("Strategist Lab", "strategist-lab"),
    }[source]
    snapshot = _snapshot(root, READERS[source])
    groups = snapshot.get("groups")
    if snapshot.get("status") != "ready" or not isinstance(groups, dict):
        return []
    projected: list[dict[str, object]] = []
    seen: set[str] = set()
    for group_name, rows in groups.items():
        if not isinstance(group_name, str) or not isinstance(rows, list):
            continue
        if source == "strategist_lab" and group_name == "Lịch ôn":
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            if (
                omit_ai_crm_reports
                and source == "personal_os"
                and _item_path(row).startswith(_AI_CRM_REPORT_DIR + "/")
            ):
                continue
            note_id = row.get("note_id")
            title = row.get("title")
            if (
                not isinstance(note_id, str)
                or re.fullmatch(r"[0-9a-f]{64}", note_id) is None
                or not isinstance(title, str)
                or not title.strip()
                or note_id in seen
            ):
                continue
            seen.add(note_id)
            raw_day, raw_status = row.get("date"), row.get("status")
            day = raw_day if isinstance(raw_day, str) else ""
            status = raw_status if isinstance(raw_status, str) else ""
            lines = [f"Nhóm: {group_name}"]
            if status:
                lines.append(f"Trạng thái: {status}")
            if day:
                lines.append(f"Ngày: {day}")
            lines.append(f"Nguồn: {label} · Chỉ đọc")
            timestamp = _projection_timestamp(day)
            projected.append(
                {
                    "id": _projection_id(source, note_id),
                    "title": _plain(title),
                    "slug": f"vault-{slug_source}-{note_id}",
                    "tags": [slug_source, "vault", "chỉ-đọc"],
                    "created_at": timestamp,
                    "updated_at": timestamp,
                    "content": "\n".join(lines),
                    "read_only": True,
                }
            )
    return projected


def read_workspace_personal_os_note_projections(root: Path | None) -> list[dict[str, object]]:
    return read_workspace_note_projections(root, "personal_os")


def read_ai_crm_project_reports(root: Path | None) -> list[dict[str, str]]:
    if root is None:
        return []
    try:
        with _open_vault(root) as vault:
            reports = []
            for group, rows in _personal_os(vault, ai_crm_only=True).items():
                for row in rows:
                    path = _item_path(row)
                    if not path.startswith(_AI_CRM_REPORT_DIR + "/"):
                        continue
                    body = _personal_os_result_sections(_note_body(vault.read(path)))
                    reports.append(
                        {
                            "title": row["title"],
                            "day": row["date"],
                            "group": group,
                            "content": body if len(body) <= 4000 else body[:4000] + "\n[…]",
                        }
                    )
            return reports
    except (OSError, ValueError):
        return []


def read_ai_crm_review_schedule(root: Path | None) -> list[tuple[date, date, str, str | None]]:
    """Read the bounded schedule and verify exact completion evidence locally."""
    if root is None:
        return []
    records: list[tuple[date, date, str, str | None]] = []
    seen = set()
    try:
        with _open_vault(root) as vault:
            section = _section(vault.read("20_PROJECTS/AI_CRM/LICH_CHAM_PHIEN.md"), "Bảng theo dõi")
            for key, raw_day, raw_due, status, reference in _table(section, "Mã việc", 5):
                if len(records) >= MAX_WORK_NOTES:
                    return []
                if _day(raw_day) != raw_day or _day(raw_due) != raw_due:
                    return []
                day, due = date.fromisoformat(raw_day), date.fromisoformat(raw_due)
                if (
                    key != f"ai-crm-review-{day}"
                    or day in seen
                    or due <= day
                    or (status not in {"can_cham", "dang_cham", "da_cham"})
                ):
                    return []
                seen.add(day)
                evidence = None
                if status == "da_cham":
                    link = re.fullmatch(
                        r"\[[^\[\]]+\]\((TASK_NOTES/\d{4}-\d{2}-\d{2}_CHAM_PHIEN_[0-9_-]+\.md)\)",
                        reference,
                    )
                    if link:
                        try:
                            report = vault.read(f"20_PROJECTS/AI_CRM/{link[1]}")
                        except (OSError, ValueError):
                            pass
                        else:
                            scope = _metadata(report, "scope")
                            state = _metadata(report, "status").casefold()
                            # The storage date in the filename is not the session date.
                            if (
                                re.search(rf"(?<!\d){day}(?!\d)", scope)
                                and "chính thức" in state
                                and "đã duyệt" in state
                                and "đã ghi" in state
                                and not any(
                                    word in state for word in ("dự thảo", "chưa ghi", "chờ duyệt")
                                )
                            ):
                                evidence = sha256(report.encode()).hexdigest()
                records.append((day, due, status, evidence))
    except (OSError, ValueError):
        return []
    return records


def read_workspace_research_projections(
    root: Path | None, *, detail_id: int | None = None
) -> list[dict[str, object]]:
    """List registered research and expand just the selected record on demand."""
    snapshot = _snapshot(root, _rd_lab)
    groups = snapshot.get("groups")
    if snapshot.get("status") != "ready" or not isinstance(groups, dict):
        return []
    rows = groups.get("Đề tài nghiên cứu")
    if not isinstance(rows, list):
        return []
    projected: list[dict[str, object]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        note_id = row.get("note_id")
        title = row.get("title")
        if (
            not isinstance(note_id, str)
            or re.fullmatch(r"[0-9a-f]{64}", note_id) is None
            or not isinstance(title, str)
            or not title.strip()
            or note_id in seen
        ):
            continue
        seen.add(note_id)
        raw_day, raw_status = row.get("date"), row.get("status")
        day = raw_day if isinstance(raw_day, str) else ""
        status = raw_status if isinstance(raw_status, str) else ""
        identity = title.split(" · ", 1)[0]
        if re.fullmatch(r"R-\d{3,}", identity) is None:
            continue
        timestamp = _projection_timestamp(day)
        content = [f"Mã nguồn: {identity}"]
        if status:
            content.append(f"Giai đoạn: {status}")
        if day:
            content.append(f"Cập nhật: {day}")
        content.append("Nguồn: RD Lab · Chỉ đọc")
        projected_id = _projection_id("rd_lab", note_id)
        if detail_id == projected_id:
            if row.get("detail"):
                content.append(str(row["detail"]))
            path = _item_path(row)
            if path.startswith(f"20_THREADS/{identity}_"):
                body = read_workspace_note(root, "rd_lab", note_id)
                if body:
                    content.extend(("", body))
        projected.append(
            {
                "id": projected_id,
                "title": _plain(title),
                "tags": ["rd-lab", "vault", "chỉ-đọc", *([status] if status else [])],
                "created_at": timestamp,
                "updated_at": timestamp,
                "content": "\n".join(content),
                "sources": [],
                "read_only": True,
            }
        )
    return projected


def _tailnet_calendar_title(source: str, row: dict[str, str]) -> str:
    explicit = _plain(row.get("tailnet_title", ""), 120)
    if explicit:
        return explicit
    if source == "work_knowledge":
        try:
            identity = PurePosixPath(_item_path(row)).stem
        except (KeyError, ValueError):
            return ""
        if re.fullmatch(r"(?:BK|TR|PB|EX)-\d{4}-\d+", identity):
            return f"{identity} · Hạn theo dõi"
        return ""
    if source == "strategist_lab":
        match = re.fullmatch(r"((?:LU|CAP)-\d+) · Ôn (\+(?:1|5|30))", row.get("title", ""))
        if match is not None:
            lesson = row.get("lesson_title")
            if lesson:
                return f"{match[1]} · {lesson} · Ôn {match[2]}"
            return f"{match[1]} · Ôn {match[2]}"
    return ""
