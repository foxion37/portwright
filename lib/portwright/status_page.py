"""Static, self-contained HTML status page rendered from the content home (no server, no network)."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any

from .compat import write_text
from .clients import CLIENTS, ClientManager
from .config import load_config, resolve_host
from .contracts import PACKAGE_ROOT, parse_frontmatter, resource_path, split_frontmatter
from .sessions import DRAFTS_FILE, SESSIONS_DIR, _read_jsonl, iter_ledger_rows, list_sessions

STALE_DAYS = 90
TOP_SERVICES = 15
RECENT_DRAFTS = 20
RECENT_SESSIONS = 50
UNKNOWN_FLAG = 2

TEXT: dict[str, dict[str, str]] = {
    "en": {
        "title": "Portwright status",
        "generated": "Generated {generated} · last {days} days · {home}",
        "days_suffix": "{days} days",
        "no_config": "No portwright.json yet. Declare each host's Clients in your content home and they will show up here.",
        "current": " (this host)",
        "undeclared_host": "This host {host} is not declared in portwright.json.",
        "col_host": "Host", "col_client": "Client", "col_state": "State", "col_detail": "Detail",
        "no_hosts": "No hosts declared.",
        "col_lesson": "Lesson", "col_service": "Service", "col_reads": "Reads",
        "no_lessons_read": "No lessons were read ahead in this window.",
        "card_procedures": "Procedures", "card_lessons": "Lessons", "card_private": "Private", "card_drafts": "Draft notes",
        "card_sessions": "Sessions ({days}d)", "card_preflight": "preflight ({days}d)", "card_learning": "Learning drafts ({days}d)",
        "unknown_flag": "unknown {count}x repeated",
        "sec_lessons": "Lessons read ahead", "sec_summary": "Summary", "sec_clients": "Hosts and Clients",
        "sec_sessions": "Recent sessions", "sec_services": "Most-used services", "sec_stale": "Freshness warnings",
        "sec_learning": "Recent learning evidence",
        "col_date": "Date", "col_session": "Session id", "col_preflight": "preflight", "col_drafts": "Drafts",
        "no_sessions": "No sessions in this window.",
        "col_freshness": "Freshness mix", "col_flag": "Warning", "no_preflights": "No preflight records in this window.",
        "col_note": "Note", "col_age": "Age", "no_stale": "No notes with last_verified older than {days} days.",
        "col_time": "Time", "col_path": "Path", "col_kind": "Kind", "col_evidence": "Evidence",
        "no_drafts": "No learning draft records.",
        "missing": "missing {names}", "host_undeclared": "host not declared", "no_clients": "no Clients declared",
        "counts_line": "procedures {procedures} · lessons {lessons} · private {private} · draft notes {drafts} · stale notes {stale}",
        "clients_line": "Clients ({host}): {line}",
        "window_line": "Last {days} days: sessions {sessions} · preflight {preflights} · learning drafts {learning}",
        "full_line": "Full status: portwright status --open",
    },
    "ko": {
        "title": "Portwright 현황",
        "generated": "생성 {generated} · 최근 {days}일 · {home}",
        "days_suffix": "{days}일",
        "no_config": "portwright.json 이 없습니다. 콘텐츠 홈에 호스트별 Client 선언을 만들면 여기에 표시됩니다.",
        "current": " (현재)",
        "undeclared_host": "현재 호스트 {host} 는 portwright.json 에 선언되어 있지 않습니다.",
        "col_host": "호스트", "col_client": "Client", "col_state": "상태", "col_detail": "상세",
        "no_hosts": "선언된 호스트가 없습니다.",
        "col_lesson": "교훈", "col_service": "서비스", "col_reads": "읽은 횟수",
        "no_lessons_read": "기간 안에 미리 읽은 교훈이 없습니다.",
        "card_procedures": "절차", "card_lessons": "교훈", "card_private": "비공개", "card_drafts": "초안 노트",
        "card_sessions": "세션 ({days}일)", "card_preflight": "preflight ({days}일)", "card_learning": "학습 초안 ({days}일)",
        "unknown_flag": "unknown {count}회 반복",
        "sec_lessons": "미리 읽은 교훈", "sec_summary": "요약", "sec_clients": "호스트·Client 연결",
        "sec_sessions": "최근 세션", "sec_services": "많이 쓴 서비스", "sec_stale": "신선도 주의",
        "sec_learning": "최근 학습 근거",
        "col_date": "날짜", "col_session": "세션 id", "col_preflight": "preflight", "col_drafts": "초안",
        "no_sessions": "기간 안에 세션이 없습니다.",
        "col_freshness": "신선도 분포", "col_flag": "주의", "no_preflights": "기간 안에 preflight 기록이 없습니다.",
        "col_note": "노트", "col_age": "경과", "no_stale": "last_verified 가 {days}일 넘은 노트가 없습니다.",
        "col_time": "시각", "col_path": "경로", "col_kind": "종류", "col_evidence": "근거",
        "no_drafts": "학습 초안 기록이 없습니다.",
        "missing": "누락 {names}", "host_undeclared": "호스트 미선언", "no_clients": "선언된 Client 없음",
        "counts_line": "절차 {procedures} · 교훈 {lessons} · 비공개 {private} · 초안 노트 {drafts} · 오래된 노트 {stale}",
        "clients_line": "Client 연결 ({host}): {line}",
        "window_line": "최근 {days}일: 세션 {sessions} · preflight {preflights} · 학습 초안 {learning}",
        "full_line": "전체 현황: portwright status --open",
    },
}


def _text(lang: str) -> dict[str, str]:
    return TEXT["ko" if lang == "ko" else "en"]

CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1c1c1e;--mut:#6b6b70;--line:#d9d9de;--card:#f5f5f7;--warn:#b25b00}
@media (prefers-color-scheme:dark){:root{--bg:#161618;--fg:#ececf0;--mut:#9a9aa2;--line:#35353a;--card:#202024;--warn:#ffb24d}}
body{margin:0;padding:24px;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,system-ui,sans-serif}
main{max-width:980px;margin:0 auto}h1{font-size:22px}h2{font-size:17px;margin-top:32px;border-bottom:1px solid var(--line);padding-bottom:4px}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top;word-break:break-word}
th{color:var(--mut);font-weight:600}.mut{color:var(--mut)}.warn{color:var(--warn);font-weight:600}
.cards{display:flex;flex-wrap:wrap;gap:10px}.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px;min-width:120px}
.card b{display:block;font-size:22px}code{font-family:ui-monospace,Menlo,monospace;font-size:13px}
"""


def _e(value: object) -> str:
    return escape("" if value is None else str(value))


def _table(headers: list[str], rows: list[list[object]], empty: str) -> str:
    if not rows:
        return f'<p class="mut">{_e(empty)}</p>'
    head = "".join(f"<th>{_e(item)}</th>" for item in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell if isinstance(cell, _Raw) else _e(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


class _Raw(str):
    """Already-escaped markup."""


def _notes(directory: Path, *, recursive: bool = False) -> list[Path]:
    if not directory.is_dir():
        return []
    pattern = directory.rglob("*.md") if recursive else directory.glob("*.md")
    return sorted(path for path in pattern if path.is_file() and not path.is_symlink() and not path.name.startswith("_"))


def _frontmatter(path: Path) -> dict[str, Any]:
    try:
        lines, _ = split_frontmatter(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return {}
    return parse_frontmatter(lines) if lines is not None else {}


def _counts(home: Path) -> dict[str, int]:
    services, failures = home / "services", home / "failures"
    return {
        "procedures": len(_notes(services)),
        "lessons": len(_notes(failures)),
        "private": len(_notes(services / "_private")) + len(_notes(failures / "_private")),
        "drafts": len(_notes(services / "_drafts")) + len(_notes(failures / "_drafts")),
    }


def _version(root: Path) -> str:
    path = resource_path(root, "VERSION")
    return path.read_text(encoding="utf-8").strip() if path.is_file() else "unknown"


def _stale_entries(home: Path, today: date) -> list[dict[str, Any]]:
    cutoff = today - timedelta(days=STALE_DAYS)
    found: list[dict[str, Any]] = []
    for directory in (home / "services", home / "services" / "_private"):
        for path in _notes(directory):
            raw = _frontmatter(path).get("last_verified")
            try:
                verified = date.fromisoformat(str(raw))
            except ValueError:
                continue
            if verified < cutoff:
                found.append({"path": path.relative_to(home).as_posix(),
                              "last_verified": verified.isoformat(),
                              "days": (today - verified).days})
    return sorted(found, key=lambda item: (item["last_verified"], item["path"]))


def _stale_notes(home: Path, today: date, lang: str = "en") -> list[list[object]]:
    suffix = _text(lang)["days_suffix"]
    return [[entry["path"], entry["last_verified"], suffix.format(days=entry["days"])] for entry in _stale_entries(home, today)]


def _draft_rows(home: Path) -> list[dict[str, Any]]:
    base = home / SESSIONS_DIR
    rows: list[dict[str, Any]] = []
    if not base.is_dir():
        return rows
    for current, dirs, names in os.walk(base, followlinks=False):
        dirs[:] = sorted(name for name in dirs if not (Path(current) / name).is_symlink())
        path = Path(current) / DRAFTS_FILE
        if DRAFTS_FILE in names and not path.is_symlink():
            rows.extend(_read_jsonl(path))
    rows.sort(key=lambda row: str(row.get("ts", "")))
    return rows


def _clients_section(home: Path, user_home: Path, lang: str = "en") -> str:
    t = _text(lang)
    try:
        config = load_config(home)
    except ValueError as error:
        return f'<p class="warn">portwright.json: {_e(error)}</p>'
    if config is None:
        return f'<p class="mut">{_e(t["no_config"])}</p>'
    current = resolve_host(config)
    manager = ClientManager(home, user_home)
    rows: list[list[object]] = []
    for name, host in config.hosts.items():
        here = name == current
        for client_id in host.clients or ("-",):
            state, detail = "", ""
            if here and client_id != "-":
                try:
                    health = manager.inspect(client_id)
                    state, detail = health.state, health.detail
                except (OSError, RuntimeError, ValueError) as error:
                    state, detail = "error", str(error)
            rows.append([name + (t["current"] if here else ""), client_id, state or "-", detail or "-"])
    note = "" if current in config.hosts else f'<p class="mut">{_e(t["undeclared_host"].format(host=current))}</p>'
    return note + _table([t["col_host"], t["col_client"], t["col_state"], t["col_detail"]], rows, t["no_hosts"])


def _clients_state(home: Path, user_home: Path) -> dict[str, Any]:
    """Current host's Client states and drift, mirroring `client doctor`'s ok-vs-drift decision."""
    config = load_config(home)
    host = resolve_host(config)
    if config is None:
        return {"host": host, "clients": [], "drift": {"count": 0, "clients": []},
                "no_config": True, "host_undeclared": False}
    manager = ClientManager(home, user_home)
    entry = config.hosts.get(host)
    declared = entry.clients if entry else None
    host_undeclared = declared is None
    clients: list[dict[str, str]] = []
    if declared is not None:
        for client_id in declared:
            try:
                health = manager.inspect(client_id)
                state, detail = health.state, health.detail
            except (OSError, RuntimeError, ValueError) as error:
                state, detail = "error", str(error)
            clients.append({"client": client_id, "state": state, "detail": detail})
    drift_clients: list[str] = []
    if declared is not None:
        for client_id in CLIENTS:
            if CLIENTS[client_id].mode == "manual":
                continue
            try:
                state = manager.inspect(client_id).state
            except (OSError, RuntimeError, ValueError):
                state = "not-installed"
            if client_id in declared and state != "ok":
                drift_clients.append(client_id)
            elif client_id not in declared and state in {"ok", "partial"}:
                drift_clients.append(client_id)
    count = len(drift_clients) + (1 if host_undeclared else 0)
    return {"host": host, "clients": clients,
            "drift": {"count": count, "clients": drift_clients},
            "no_config": False, "host_undeclared": host_undeclared}


def _lessons_section(home: Path, days: int, today: date, lang: str = "en") -> str:
    from .report import collect_report, render_report_lines

    t = _text(lang)
    report = collect_report(home, days=days, today=today)
    parts = render_report_lines(report, lang)
    paragraphs = "".join(f"<p>{_e(line)}</p>" for line in parts["head"] + parts["tail"])
    key = "summary_ko" if lang == "ko" else "summary_en"
    rows = [[item[key], item["service"], item["reads"]] for item in report["top_lessons"]]
    return paragraphs + _table([t["col_lesson"], t["col_service"], t["col_reads"]], rows, t["no_lessons_read"])


def render_status(home: Path, *, days: int = 30, user_home: Path | None = None, today: date | None = None,
                  lang: str = "en") -> str:
    t = _text(lang)
    lang = "ko" if lang == "ko" else "en"
    home = Path(home).resolve()
    today = today or date.today()
    user_home = user_home or Path.home()
    cutoff = (today - timedelta(days=days)).isoformat()

    counts = _counts(home)
    sessions = list_sessions(home, days=days, today=today)
    ledger = [row for row in iter_ledger_rows(home) if str(row.get("date", "")) >= cutoff]
    drafts_all = _draft_rows(home)
    drafts_window = [row for row in drafts_all if str(row.get("ts", ""))[:10] >= cutoff]

    cards = [(t["card_procedures"], counts["procedures"]), (t["card_lessons"], counts["lessons"]),
             (t["card_private"], counts["private"]), (t["card_drafts"], counts["drafts"]),
             (t["card_sessions"].format(days=days), len(sessions)), (t["card_preflight"].format(days=days), len(ledger)),
             (t["card_learning"].format(days=days), len(drafts_window))]
    summary = '<div class="cards">' + "".join(f'<div class="card"><b>{_e(n)}</b>{_e(label)}</div>' for label, n in cards) + "</div>"

    session_rows = [[s.date, s.host, s.client, s.id, s.preflights, s.drafts] for s in sessions[:RECENT_SESSIONS]]

    usage: dict[str, dict[str, int]] = {}
    for row in ledger:
        service = str(row.get("service") or "")
        if service:
            stats = usage.setdefault(service, {"total": 0})
            stats["total"] += 1
            key = str(row.get("freshness") or "unknown")
            stats[key] = stats.get(key, 0) + 1
    service_rows: list[list[object]] = []
    for service, stats in sorted(usage.items(), key=lambda item: (-item[1]["total"], item[0]))[:TOP_SERVICES]:
        mix = ", ".join(f"{k} {v}" for k, v in sorted(stats.items()) if k != "total")
        unknown = stats.get("unknown", 0)
        flag = _Raw(f'<span class="warn">{_e(t["unknown_flag"].format(count=unknown))}</span>') if unknown >= UNKNOWN_FLAG else "-"
        service_rows.append([service, stats["total"], mix, flag])

    draft_rows = [[row.get("ts", ""), row.get("path", ""), row.get("kind", ""),
                   "; ".join(str(item) for item in row["evidence"]) if isinstance(row.get("evidence"), list) else row.get("evidence", "")]
                  for row in reversed(drafts_all[-RECENT_DRAFTS:])]

    stale = _stale_notes(home, today, lang)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    sections = [
        (t["sec_lessons"], _lessons_section(home, days, today, lang)),
        (t["sec_summary"], summary),
        (t["sec_clients"], _clients_section(home, user_home, lang)),
        (t["sec_sessions"], _table([t["col_date"], t["col_host"], t["col_client"], t["col_session"], t["col_preflight"],
                                    t["col_drafts"]], session_rows, t["no_sessions"])),
        (t["sec_services"], _table([t["col_service"], t["col_preflight"], t["col_freshness"], t["col_flag"]],
                                   service_rows, t["no_preflights"])),
        (t["sec_stale"], _table([t["col_note"], "last_verified", t["col_age"]], stale, t["no_stale"].format(days=STALE_DAYS))),
        (t["sec_learning"], _table([t["col_time"], t["col_path"], t["col_kind"], t["col_evidence"]], draft_rows, t["no_drafts"])),
    ]
    body = "".join(f"<section><h2>{_e(title)}</h2>{content}</section>" for title, content in sections)
    return (
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(t["title"])}</title>'
        f"<style>{CSS}</style></head><body><main><h1>{_e(t['title'])}</h1>"
        f'<p class="mut">{_e(t["generated"].format(generated=generated, days=days, home=home))}</p>{body}</main></body></html>\n'
    )


def write_status(home: Path, out: Path | None, *, days: int = 30, user_home: Path | None = None,
                 lang: str = "en") -> Path:
    home = Path(home).resolve()
    target = Path(out).expanduser().resolve() if out else home / "_local" / "status.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    write_text(target, render_status(home, days=days, user_home=user_home, lang=lang))
    return target


def collect_status(home: Path, *, days: int = 30, user_home: Path | None = None, today: date | None = None) -> dict[str, Any]:
    home = Path(home).resolve()
    today = today or date.today()
    user_home = user_home or Path.home()
    cutoff = (today - timedelta(days=days)).isoformat()

    counts = _counts(home)
    sessions = list_sessions(home, days=days, today=today)
    ledger = [row for row in iter_ledger_rows(home) if str(row.get("date", "")) >= cutoff]
    drafts_window = [row for row in _draft_rows(home) if str(row.get("ts", ""))[:10] >= cutoff]
    stale = _stale_entries(home, today)
    clients_state = _clients_state(home, user_home)

    return {
        "version": _version(home),
        "home": str(home),
        "host": clients_state["host"],
        "counts": counts,
        "stale_count": len(stale),
        "stale": stale,
        "window_days": days,
        "sessions": len(sessions),
        "preflights": len(ledger),
        "learning_drafts": len(drafts_window),
        "clients": clients_state["clients"],
        "drift": clients_state["drift"],
        "no_config": clients_state["no_config"],
        "host_undeclared": clients_state["host_undeclared"],
    }


def render_text(status: dict[str, Any], lang: str = "en") -> str:
    t = _text(lang)
    counts = status["counts"]
    clients = status["clients"]
    ok = [client["client"] for client in clients if client["state"] == "ok"]
    missing = [client["client"] for client in clients if client["state"] != "ok"]
    if clients:
        parts = [f"{name} ok" for name in ok]
        if missing:
            parts.append(t["missing"].format(names=", ".join(missing)))
        client_line = " · ".join(parts)
    else:
        client_line = t["host_undeclared"] if status["host_undeclared"] else t["no_clients"]
    lines = [
        f"portwright {status['version']} — {status['home']}",
        t["counts_line"].format(procedures=counts["procedures"], lessons=counts["lessons"], private=counts["private"],
                                drafts=counts["drafts"], stale=status["stale_count"]),
        t["clients_line"].format(host=status["host"], line=client_line),
        t["window_line"].format(days=status["window_days"], sessions=status["sessions"],
                                preflights=status["preflights"], learning=status["learning_drafts"]),
        t["full_line"],
    ]
    return "\n".join(lines) + "\n"


def open_page(path: Path) -> None:
    """Best effort: open the page in the default browser."""
    if sys.platform == "win32":
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError:
            pass
        return
    command = "open" if sys.platform == "darwin" else "xdg-open"
    try:
        subprocess.run([command, str(path)], check=False, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
