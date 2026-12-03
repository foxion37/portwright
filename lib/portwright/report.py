"""Plain-language report of how often the agent read Lessons ahead of a tool call.

Counts come from the preflight ledger (`_sessions/**/ledger.jsonl`); Lesson summaries come
from the notes' `summary` / `summary_en` frontmatter.
"""
from __future__ import annotations

import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import hub_contracts as hc
from .contracts import _root_cause, note_kind, parse_frontmatter, split_frontmatter
from .hub_sync import IDENTIFIER_PATTERNS
from .memory import SECRET_PATTERNS
from .sessions import iter_ledger_rows
from .status_page import _frontmatter, _notes

MIN_DAYS = 1
MAX_DAYS = 90
TOP_LESSONS = 5
TOP_SERVICES = 5
ROOT_CAUSE_CHARS = 80
SUMMARY_CHARS = 200
REDACTED = "[redacted]"
DERIVE_REQUIRED = "derive-required"  # the literal preflight.py records for a cache miss

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")

MESSAGES: dict[str, dict[str, str]] = {
    "ko": {
        "empty": "아직 기록이 없습니다. 에이전트로 작업을 한 번 하면 여기에 결과가 쌓입니다.",
        "checked": "지난 {days}일 동안 에이전트가 도구를 쓰기 전에 Portwright 노트를 {tool_uses}번 확인했습니다.",
        "lessons": "그중 {lesson_reads}번은 예전에 겪은 실패의 교훈을 먼저 읽고 시작했습니다 (교훈 {lessons_used}개).",
        "learned": "새로 배운 교훈 {new_lessons}개 · 절차를 새로 만든 경우 {derive_needed}번",
        "top_header": "미리 읽은 교훈:",
        "top_item": "- {summary} ({reads}번 읽음)",
        "private": "비공개 교훈",
        "untracked": "(이전 버전 기록 {untracked}건은 교훈 추적이 없습니다)",
    },
    "en": {
        "empty": "No activity yet. Use your agent once and results will show up here.",
        "checked": "In the last {days} days your agent checked Portwright notes {tool_uses} time(s) before using a tool.",
        "lessons": "In {lesson_reads} of them it first read a lesson from an earlier failure ({lessons_used} lesson(s)).",
        "learned": "New lessons learned: {new_lessons} · New procedures needed: {derive_needed}",
        "top_header": "Lessons read ahead:",
        "top_item": "- {summary} (read {reads}x)",
        "private": "private lesson",
        "untracked": "({untracked} older record(s) have no lesson tracking)",
    },
}


def default_lang() -> str:
    """`ko` when LANG starts with ko, else `en`."""
    return "ko" if os.environ.get("LANG", "").startswith("ko") else "en"


def _one_line(value: str) -> str:
    return " ".join(_CONTROL.sub(" ", value).split())[:SUMMARY_CHARS]


def lesson_summary(meta: dict, body: str, lang: str, *, stem: str = "") -> str:
    """One sentence to show a user: the field for `lang`, else the other language's field,
    else the first line of the root-cause section (80 chars), else the file name stem."""
    fields = ("summary", "summary_en") if lang == "ko" else ("summary_en", "summary")
    for key in fields:
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            return _one_line(value)
    cause = _root_cause(body.splitlines())
    if cause:
        return _one_line(cause.splitlines()[0])[:ROOT_CAUSE_CHARS]
    return stem


def _lesson_entry(home: Path, relative: str) -> dict[str, Any]:
    """Frontmatter and summaries of one Lesson path read from a ledger row; never leaves `failures/`."""
    stem = Path(relative).stem
    entry: dict[str, Any] = {"service": "unknown", "ko": stem, "en": stem}
    private = "_private" in Path(relative).parts
    if note_kind(relative) != "failure":
        return entry
    path = home / relative
    if path.is_symlink() or not path.is_file():
        return entry
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return entry
    lines, body = split_frontmatter(text)
    meta = parse_frontmatter(lines) if lines is not None else {}
    service = meta.get("service")
    if isinstance(service, str) and service:
        entry["service"] = service
    for lang in ("ko", "en"):
        summary = lesson_summary(meta, "\n".join(body), lang, stem=stem)
        # Private notes are the owner's own words (accounts, projects), so only secrets are masked.
        found = hc.screening_issues(summary, secrets=SECRET_PATTERNS,
                                    identifiers=() if private else IDENTIFIER_PATTERNS)
        entry[lang] = REDACTED if found else summary
    return entry


def _new_lessons(home: Path, start: str, end: str) -> int:
    count = 0
    failures = home / "failures"
    for path in _notes(failures, recursive=True):
        if "_drafts" in path.relative_to(failures).parts:
            continue
        stamp = str(_frontmatter(path).get("date", ""))
        try:
            date.fromisoformat(stamp)
        except ValueError:
            continue
        if start <= stamp <= end:
            count += 1
    return count


def collect_report(home: Path, *, days: int = 7, today: date | None = None) -> dict[str, Any]:
    home = Path(home).resolve()
    today = today or date.today()
    start, end = (today - timedelta(days=days - 1)).isoformat(), today.isoformat()
    rows = [row for row in iter_ledger_rows(home) if start <= str(row.get("date", "")) <= end]

    reads: dict[str, int] = {}
    services: dict[str, int] = {}
    lesson_reads = untracked = derive_needed = 0
    for row in rows:
        if "lessons" not in row:
            untracked += 1
        paths = row.get("lessons")
        if isinstance(paths, list) and paths:
            lesson_reads += 1
            for relative in {item for item in paths if isinstance(item, str)}:
                reads[relative] = reads.get(relative, 0) + 1
        if row.get("state") == DERIVE_REQUIRED:
            derive_needed += 1
        service = row.get("service")
        if isinstance(service, str) and service:
            services[service] = services.get(service, 0) + 1

    ranked = []
    for relative, count in reads.items():
        entry = _lesson_entry(home, relative)
        ranked.append((count, entry["service"], relative, entry))
    ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
    top = [{"service": entry["service"], "summary_ko": entry["ko"], "summary_en": entry["en"],
            "reads": count, "private": "_private" in Path(relative).parts}
           for count, _, relative, entry in ranked[:TOP_LESSONS]]

    return {
        "window_days": days,
        "tool_uses": len(rows),
        "untracked": untracked,
        "lesson_reads": lesson_reads,
        "lessons_used": len(reads),
        "derive_needed": derive_needed,
        "new_lessons": _new_lessons(home, start, end),
        "top_lessons": top,
        "services": [{"service": name, "uses": uses}
                     for name, uses in sorted(services.items(), key=lambda item: (-item[1], item[0]))[:TOP_SERVICES]],
    }


def mask_private(report: dict[str, Any]) -> dict[str, Any]:
    """A copy whose private lessons carry no summary text."""
    top = [dict(item, summary_ko="", summary_en="") if item["private"] else dict(item) for item in report["top_lessons"]]
    return {**report, "top_lessons": top}


def render_report_lines(report: dict[str, Any], lang: str, *, show_private: bool = True) -> dict[str, list[str]]:
    """The text report split by line kind: `head` (lines 1-3), `top` (header + items), `tail` (untracked)."""
    text = MESSAGES["ko" if lang == "ko" else "en"]
    if report["tool_uses"] == 0:
        return {"head": [text["empty"]], "top": [], "tail": []}
    head = [text[key].format(**report, days=report["window_days"]) for key in ("checked", "lessons", "learned")]
    top: list[str] = []
    if report["top_lessons"]:
        top.append(text["top_header"])
        for item in report["top_lessons"]:
            summary = item["summary_ko" if lang == "ko" else "summary_en"]
            if item["private"] and not show_private:
                summary = text["private"]
            top.append(text["top_item"].format(summary=summary, reads=item["reads"]))
    tail = [text["untracked"].format(untracked=report["untracked"])] if report["untracked"] > 0 else []
    return {"head": head, "top": top, "tail": tail}


def render_report_text(report: dict[str, Any], lang: str, *, show_private: bool = True) -> str:
    parts = render_report_lines(report, lang, show_private=show_private)
    return "\n".join(parts["head"] + parts["top"] + parts["tail"])
