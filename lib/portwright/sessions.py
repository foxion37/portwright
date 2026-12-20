"""Session provenance: which host, Client and model produced a ledger row or a draft.

One stdio MCP server process is one Client session. It mints a session id and records
there; a CLI process joins the session of the MCP server that shares its Client
ancestor process, else the id in ``PORTWRIGHT_SESSION``, else a per-day ``cli`` bucket.

Layout (inside the content home, git-synced)::

    _sessions/<YYYY-MM-DD>/<host>_<client>_<id>/session.json
                                               ledger.jsonl   one preflight row per line
                                               drafts.jsonl   one memory draft per line
    _sessions/legacy/<host>/ledger.jsonl                      rows moved from this host's _local/usage.jsonl

A session directory exists only once something was recorded: the first preflight row or draft
writes ``session.json`` and the directory. A session that never records leaves nothing behind.

Directory dates are the host's local calendar date; ``ts``, ``started`` and MCP ids are UTC.
Only judgment metadata is stored: service id, profile id, freshness state, tier, intent,
Procedure path, draft path and evidence links. Never arguments, results, transcripts or
credentials. The machine-local pointer ``_local/active-sessions/<client_pid>.json`` (gitignored)
carries the whole session context and is what lets a CLI process join the MCP session of its own Client.
"""
from __future__ import annotations

import atexit
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .compat import write_text
from .config import load_config, resolve_host
from .contracts import PACKAGE_ROOT

SESSIONS_DIR = "_sessions"
LEGACY_DIR = "legacy"
SESSION_FILE = "session.json"
LEDGER_FILE = "ledger.jsonl"
DRAFTS_FILE = "drafts.jsonl"
LOCAL_DIR = "_local"
ACTIVE_DIR = "active-sessions"
LEGACY_SOURCE = "usage.jsonl"
MAX_HOPS = 32
LEDGER_KEYS = ("service", "profile", "freshness", "tier", "intent", "procedure", "state", "lessons")

_DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXIT_HOOKS: dict[str, Callable[[], None]] = {}


@dataclass(frozen=True)
class SessionContext:
    id: str
    host: str
    client: str
    client_version: str | None
    model: str | None
    started: str
    directory: Path


@dataclass(frozen=True)
class SessionSummary:
    date: str
    host: str
    client: str
    id: str
    client_version: str | None
    model: str | None
    started: str | None
    directory: Path
    preflights: int
    drafts: int


@dataclass(frozen=True)
class CommitResult:
    ok: bool
    lines: tuple[str, ...]


# --- small helpers -------------------------------------------------------------------------

def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(value: str | None, *, limit: int = 40, default: str = "unknown") -> str:
    text = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")[:limit].strip("-")
    return text or default


def _clean(value: object, limit: int) -> str | None:
    """Untrusted text that ends up in file names and frontmatter: plain tokens only."""
    if not isinstance(value, str):
        return None
    text = re.sub(r"[^A-Za-z0-9._:/+-]+", "-", value.strip())[:limit].strip("-.:/")
    return text or None


def _model() -> str | None:
    return _clean(os.environ.get("PORTWRIGHT_MODEL"), 80)


def _host(home: Path) -> str:
    try:
        try:
            config = load_config(home)
        except ValueError:
            config = None  # a broken portwright.json must not stop session recording
        return _slug(resolve_host(config), default="host")
    except OSError:
        return "host"


def _session_dir(home: Path, day: str, host: str, client: str, session_id: str) -> Path:
    return home / SESSIONS_DIR / day / f"{host}_{client}_{session_id}"


def _home_of(session: SessionContext) -> Path | None:
    directory = session.directory
    if directory.parent.parent.name == SESSIONS_DIR:
        return directory.parent.parent.parent
    return None


def _append_line(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(row, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(line)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(2)}")
    try:
        write_text(temporary, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    rows: list[dict[str, Any]] = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue  # a truncated write must not poison a reader
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _session_record(context: SessionContext, home: Path, extra: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": context.id,
        "host": context.host,
        "client": context.client,
        "client_version": context.client_version,
        "model": context.model,
        "started": context.started,
        "directory": context.directory.relative_to(home).as_posix(),
        **extra,
        "home": str(home),
    }


def _load_context(directory: Path) -> SessionContext | None:
    try:
        data = json.loads((directory / SESSION_FILE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    fields = [data.get(key) for key in ("id", "host", "client", "started")]
    if not all(isinstance(item, str) and item for item in fields):
        return None
    version = data.get("client_version")
    model = data.get("model")
    return SessionContext(
        id=fields[0], host=fields[1], client=fields[2],
        client_version=version if isinstance(version, str) else None,
        model=model if isinstance(model, str) and model else _model(),
        started=fields[3], directory=directory,
    )


def _context_from_pointer(data: dict[str, Any]) -> SessionContext | None:
    fields = [data.get(key) for key in ("id", "host", "client", "started", "directory")]
    if not all(isinstance(item, str) and item for item in fields):
        return None
    version = data.get("client_version")
    model = data.get("model")
    return SessionContext(
        id=fields[0], host=fields[1], client=fields[2],
        client_version=version if isinstance(version, str) else None,
        model=model if isinstance(model, str) and model else _model(),
        started=fields[3], directory=Path(fields[4]),
    )


def _pointer_extras(home: Path, session_id: str) -> dict[str, Any]:
    """``pid``/``client_pid`` of a still-registered MCP session, for its ``session.json``."""
    try:
        entries = sorted(_pointer_dir(home).iterdir())
    except OSError:
        return {}
    for entry in entries:
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("id") == session_id:
            return {key: data[key] for key in ("pid", "client_pid") if isinstance(data.get(key), int)}
    return {}


def _ensure_session_file(session: SessionContext) -> None:
    """Create the session directory and ``session.json`` on first record; later calls change nothing."""
    path = session.directory / SESSION_FILE
    home = _home_of(session)
    if home is None or path.exists():
        return
    payload = json.dumps(_session_record(session, home, _pointer_extras(home, session.id)),
                         ensure_ascii=False, indent=2) + "\n"
    session.directory.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    except FileExistsError:
        return  # a concurrent recorder won


# --- MCP sessions --------------------------------------------------------------------------

def _pointer_dir(home: Path) -> Path:
    return home / LOCAL_DIR / ACTIVE_DIR


def _remove_pointer(path: Path, pid: int, session_id: str) -> None:
    """Remove only our own pointer: a later server of the same Client may have replaced it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("pid") == pid and data.get("id") == session_id:
            path.unlink()
    except (OSError, UnicodeDecodeError, ValueError):
        return


def start_mcp_session(home: Path, *, client: str, client_version: str | None) -> SessionContext:
    home = Path(home).resolve()
    now = _utc_now()
    host = _host(home)
    client_slug = _slug(client)
    session_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
    context = SessionContext(
        id=session_id,
        host=host,
        client=client_slug,
        client_version=_clean(client_version, 64),
        model=_model(),
        started=_stamp(now),
        directory=_session_dir(home, date.today().isoformat(), host, client_slug, session_id),
    )
    if os.name in ("posix", "nt"):
        pid, client_pid = os.getpid(), os.getppid()
        pointer = _pointer_dir(home) / f"{client_pid}-{pid}.json"
        try:
            _write_json(pointer, {
                "id": context.id, "host": host, "client": client_slug, "client_version": context.client_version,
                "model": context.model, "started": context.started, "directory": str(context.directory),
                "pid": pid, "client_pid": client_pid,
            })
        except OSError:
            return context

        def remove() -> None:
            _remove_pointer(pointer, pid, session_id)

        _EXIT_HOOKS[session_id] = remove
        atexit.register(remove)
    return context


def end_mcp_session(session: SessionContext) -> None:
    """Drop the pointer now (clean server exit) instead of waiting for interpreter shutdown."""
    remove = _EXIT_HOOKS.pop(session.id, None)
    if remove is not None:
        atexit.unregister(remove)
        remove()


# --- joining a session from a CLI process --------------------------------------------------

def _alive(pid: object) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        return False  # 0 and negatives would signal process groups
    if os.name == "nt":
        return _win_alive(pid)  # os.kill(pid, 0) would terminate the process on Windows
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (ProcessLookupError, OverflowError, ValueError, OSError):
        return False
    return True


def _win_alive(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: it exists
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _win_parent_pid(pid: int) -> int | None:
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return None
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            if entry.th32ProcessID == pid:
                return int(entry.th32ParentProcessID) or None
            found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snapshot)


def _parent_pid(pid: int) -> int | None:
    if pid == os.getpid():
        return os.getppid()
    if os.name == "nt":
        try:
            return _win_parent_pid(pid)
        except (OSError, AttributeError, ValueError):
            return None
    try:
        done = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        return int(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _live_pointers(home: Path) -> list[tuple[int, SessionContext]]:
    """(client pid, session) for pointers whose MCP server still runs; stale ones are deleted.

    One Client may run several MCP servers, so pointers are keyed ``<client_pid>-<mcp_pid>``.
    """
    directory = _pointer_dir(home)
    found: list[tuple[int, SessionContext]] = []
    sessions_root = (home / SESSIONS_DIR).resolve()
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return found
    for entry in entries:
        name = re.fullmatch(r"(\d+)-(\d+)", entry.stem) if entry.suffix == ".json" else None
        if name is None:
            continue
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if not _alive(data.get("pid")):
            try:
                entry.unlink()
            except OSError:
                pass
            continue
        context = _context_from_pointer(data)
        if context is None:
            continue
        try:
            inside = context.directory.resolve().is_relative_to(sessions_root)
        except OSError:
            inside = False
        if inside:
            found.append((int(name.group(1)), context))
    return found


def _joined_mcp_session(home: Path, pid: int | None, parent_of: Callable[[int], int | None] | None) -> SessionContext | None:
    """The nearest ancestor that is a Client with a live MCP server; of several servers, the newest."""
    if os.name not in ("posix", "nt"):
        return None
    pointers = _live_pointers(home)
    if not pointers:
        return None  # nothing to join: skip the ancestor walk entirely
    by_client: dict[int, list[SessionContext]] = {}
    for client_pid, context in pointers:
        by_client.setdefault(client_pid, []).append(context)
    lookup = parent_of or _parent_pid
    current = os.getpid() if pid is None else pid
    seen = {current}
    for _ in range(MAX_HOPS):
        parent = lookup(current)
        if parent is None or parent <= 1 or parent in seen:
            return None
        if parent in by_client:
            return max(by_client[parent], key=lambda context: (context.started, context.id))
        seen.add(parent)
        current = parent
    return None


def _env_session_id() -> str | None:
    raw = os.environ.get("PORTWRIGHT_SESSION", "")
    text = re.sub(r"[^A-Za-z0-9.-]+", "-", raw.strip())[:64].strip("-.")
    return text or None


def _find_session(home: Path, host: str, session_id: str) -> SessionContext | None:
    for _, context in _live_pointers(home):  # a started MCP session has no directory until it records
        if context.host == host and context.id == session_id:
            return context
    base = home / SESSIONS_DIR
    try:
        days = sorted((entry for entry in base.iterdir() if _DATE_DIR.match(entry.name) and entry.is_dir()), reverse=True)
        for day in days:
            for entry in sorted(day.iterdir()):
                parts = entry.name.split("_")
                if len(parts) == 3 and parts[0] == host and parts[2] == session_id and entry.is_dir():
                    context = _load_context(entry)
                    if context is not None:
                        return context
    except OSError:
        return None
    return None


def current_session(home: Path, *, pid: int | None = None,
                    parent_of: Callable[[int], int | None] | None = None) -> SessionContext:
    """The session a CLI process records into. Never raises; recording stays best effort.

    `pid` and `parent_of` exist so tests can supply a fake process tree.
    """
    home = Path(home).resolve()
    joined = _joined_mcp_session(home, pid, parent_of)
    if joined is not None:
        return joined
    host = _host(home)
    today = date.today().isoformat()
    now = _stamp(_utc_now())
    env_id = _env_session_id()
    if env_id is not None:
        existing = _find_session(home, host, env_id)
        if existing is not None:
            return existing
        client = _slug(os.environ.get("PORTWRIGHT_CLIENT"), default="cli")
        session_id = env_id
    else:
        client, session_id = "cli", f"cli-{today}"
    context = SessionContext(
        id=session_id, host=host, client=client, client_version=None, model=_model(), started=now,
        directory=_session_dir(home, today, host, client, session_id),
    )
    return _load_context(context.directory) or context  # a session recorded earlier keeps its own `started`


# --- ledger and drafts ---------------------------------------------------------------------

def migrate_legacy_ledger(home: Path) -> None:
    """Move ``_local/usage.jsonl`` into ``_sessions/legacy/<host>/ledger.jsonl`` exactly once.

    The rename is the claim: of several processes only one gets the file, so rows are never copied twice.
    The host segment keeps two hosts' migrations from colliding on one git-synced path.
    """
    home = Path(home)
    source = home / LOCAL_DIR / LEGACY_SOURCE
    if not source.is_file():
        return
    claim = source.with_name(f"{LEGACY_SOURCE}.migrating-{os.getpid()}-{secrets.token_hex(3)}")
    try:
        os.replace(source, claim)
    except OSError:
        return
    try:
        data = claim.read_bytes()
        if data and not data.endswith(b"\n"):
            data += b"\n"
        target = home / SESSIONS_DIR / LEGACY_DIR / _host(home) / LEDGER_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and target.stat().st_size:
            with target.open("rb") as handle:
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":
                    data = b"\n" + data
        with target.open("ab") as handle:
            handle.write(data)
    except OSError:
        try:
            os.replace(claim, source)  # put it back so a later call retries
        except OSError:
            pass
        return
    try:
        claim.unlink()
    except OSError:
        pass


def record_preflight(session: SessionContext, row: dict) -> None:
    """Append one preflight row. Only judgment metadata is kept; best effort, never raises."""
    try:
        home = _home_of(session)
        if home is not None:
            migrate_legacy_ledger(home)
        entry: dict[str, Any] = {
            "date": row.get("date") or date.today().isoformat(),
            "ts": row.get("ts") or _stamp(_utc_now()),
        }
        for key in LEDGER_KEYS:
            entry[key] = row.get(key)
        _ensure_session_file(session)
        _append_line(session.directory / LEDGER_FILE, entry)
    except (OSError, TypeError, ValueError):
        return


def record_draft(session: SessionContext, *, path: str, kind: str, evidence: list[str]) -> None:
    try:
        _ensure_session_file(session)
        _append_line(session.directory / DRAFTS_FILE, {
            "ts": _stamp(_utc_now()),
            "path": path,
            "kind": kind,
            "evidence": [str(item) for item in evidence],
        })
    except (OSError, TypeError, ValueError):
        return


def provenance_for(session: SessionContext, evidence: list[str]) -> dict:
    return {
        "session": session.id,
        "host": session.host,
        "client": session.client,
        "model": session.model,
        "evidence": [str(item) for item in evidence],
    }


def _ledger_files(base: Path) -> list[Path]:
    found: list[Path] = []
    for current, dirs, names in os.walk(base, followlinks=False):
        dirs[:] = sorted(name for name in dirs if not (Path(current) / name).is_symlink())
        path = Path(current) / LEDGER_FILE
        if LEDGER_FILE in names and not path.is_symlink():
            found.append(path)
    # legacy rows are the oldest: first, so a "last N rows" cap keeps the newest
    found.sort(key=lambda path: (path.relative_to(base).parts[0] != LEGACY_DIR, path.as_posix()))
    return found


def iter_ledger_rows(home: Path) -> Iterator[dict]:
    """Every preflight row in ``_sessions/**/ledger.jsonl``, oldest first; truncated lines are skipped."""
    home = Path(home).resolve()
    migrate_legacy_ledger(home)
    base = home / SESSIONS_DIR
    if not base.is_dir():
        return
    for path in _ledger_files(base):
        yield from _read_jsonl(path)


# --- listing and showing -------------------------------------------------------------------

def _count(path: Path) -> int:
    try:
        return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    except (OSError, UnicodeDecodeError):
        return 0


def list_sessions(home: Path, *, days: int | None = None, today: date | None = None) -> list[SessionSummary]:
    home = Path(home).resolve()
    base = home / SESSIONS_DIR
    cutoff = ((today or date.today()) - timedelta(days=days)).isoformat() if days is not None else None
    summaries: list[SessionSummary] = []
    try:
        day_dirs = [entry for entry in base.iterdir() if _DATE_DIR.match(entry.name) and entry.is_dir() and not entry.is_symlink()]
    except OSError:
        return summaries
    for day in day_dirs:
        if cutoff is not None and day.name < cutoff:
            continue
        for entry in day.iterdir():
            if not entry.is_dir() or entry.is_symlink():
                continue
            context = _load_context(entry)
            if context is None:
                parts = entry.name.split("_")
                if len(parts) != 3:
                    continue
                context = SessionContext(id=parts[2], host=parts[0], client=parts[1], client_version=None,
                                         model=None, started="", directory=entry)
            summaries.append(SessionSummary(
                date=day.name, host=context.host, client=context.client, id=context.id,
                client_version=context.client_version, model=context.model, started=context.started or None,
                directory=entry, preflights=_count(entry / LEDGER_FILE), drafts=_count(entry / DRAFTS_FILE),
            ))
    summaries.sort(key=lambda item: (item.date, item.started or "", item.directory.name), reverse=True)
    return summaries


def find_sessions(home: Path, key: str) -> list[SessionSummary]:
    """Sessions whose id or ``<host>_<client>_<id>`` directory name equals `key` (ids repeat across hosts for `cli-<date>`)."""
    return [item for item in list_sessions(home) if key in (item.id, item.directory.name)]


def session_json(summary: SessionSummary, home: Path) -> dict[str, Any]:
    return {
        "date": summary.date, "host": summary.host, "client": summary.client, "id": summary.id,
        "client_version": summary.client_version, "model": summary.model, "started": summary.started,
        "directory": summary.directory.relative_to(Path(home).resolve()).as_posix(),
        "preflights": summary.preflights, "drafts": summary.drafts,
    }


def render_list(summaries: list[SessionSummary], days: int) -> str:
    if not summaries:
        return f"no sessions in the last {days} days"
    header = ("DATE", "HOST", "CLIENT", "ID", "PREFLIGHTS", "DRAFTS")
    table = [header] + [(s.date, s.host, s.client, s.id, str(s.preflights), str(s.drafts)) for s in summaries]
    widths = [max(len(row[column]) for row in table) for column in range(len(header))]
    return "\n".join("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in table)


def render_show(summary: SessionSummary) -> str:
    lines = [
        f"session {summary.id}",
        f"  date: {summary.date}",
        f"  host: {summary.host}",
        f"  client: {summary.client}" + (f" {summary.client_version}" if summary.client_version else ""),
        f"  model: {summary.model or '-'}",
        f"  started: {summary.started or '-'}",
        f"  directory: {summary.directory.parent.parent.name}/{summary.directory.parent.name}/{summary.directory.name}",
    ]
    rows = _read_jsonl(summary.directory / LEDGER_FILE)
    lines.append(f"  preflights: {len(rows)}")
    for row in rows:
        lines.append(f"    {row.get('ts') or row.get('date') or '-'}  {row.get('service') or '-'}  "
                     f"intent={row.get('intent') or '-'} tier={row.get('tier') or '-'} "
                     f"freshness={row.get('freshness') or '-'} procedure={row.get('procedure') or '-'}")
    drafts = _read_jsonl(summary.directory / DRAFTS_FILE)
    lines.append(f"  drafts: {len(drafts)}")
    for row in drafts:
        evidence = row.get("evidence") if isinstance(row.get("evidence"), list) else []
        lines.append(f"    {row.get('ts') or '-'}  {row.get('kind') or '-'}  {row.get('path') or '-'}"
                     + (f"  evidence: {', '.join(str(item) for item in evidence)}" if evidence else ""))
    return "\n".join(lines)


# --- git sync ------------------------------------------------------------------------------

LOCK_FILE = "sessions-commit.lock"
LOCK_STALE_SECONDS = 600
PUSH_ATTEMPTS = 3
# `git push --porcelain` rejection reasons that mean another push got there first.
UPSTREAM_MOVED = ("(fetch first)", "(non-fast-forward)", "cannot lock ref", "incorrect old value")
LOCK_LOST = "push skipped: another sessions commit took over the lock; nothing was changed"
BRANCH_CHANGED = "push skipped: the branch changed during the rebase; nothing was changed"
IN_PROGRESS = {
    "rebase-merge": "rebase in progress",
    "rebase-apply": "rebase in progress",
    "MERGE_HEAD": "merge in progress",
    "BISECT_LOG": "bisect in progress",
    "CHERRY_PICK_HEAD": "cherry-pick in progress",
}


def _git(home: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run git without ever prompting: no stdin, no controlling terminal, no credential or ssh prompt."""
    env = {key: value for key, value in os.environ.items()
           if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX"}}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return subprocess.run(["git", "-C", str(home), *args], capture_output=True, text=True, timeout=timeout, env=env,
                          stdin=subprocess.DEVNULL, start_new_session=True)


def _problem(step: str, done: subprocess.CompletedProcess) -> CommitResult:
    detail = (done.stderr or done.stdout or "").strip().splitlines()
    return CommitResult(False, (f"{step} failed: {detail[-1] if detail else f'exit {done.returncode}'}",))


def _git_dir(home: Path) -> Path | None:
    done = _git(home, "rev-parse", "--git-dir")
    text = done.stdout.strip()
    if done.returncode != 0 or not text:
        return None
    path = Path(text)
    return path if path.is_absolute() else home / path


def _unsafe_state(home: Path) -> str | None:
    """Why a commit now could be lost or corrupt something: detached HEAD or an operation in progress."""
    if _git(home, "symbolic-ref", "-q", "HEAD").returncode != 0:
        return "detached HEAD (check out a branch first)"
    git_dir = _git_dir(home)
    if git_dir is None:
        return "could not locate the git directory"
    for marker, reason in IN_PROGRESS.items():
        if (git_dir / marker).exists():
            return reason
    return None


def _rebase_running(home: Path) -> bool:
    git_dir = _git_dir(home)
    return bool(git_dir and any((git_dir / name).exists() for name in ("rebase-merge", "rebase-apply")))


@dataclass(frozen=True)
class _Lock:
    """The held commit lock. `token` is written into the file, so a lock taken over as stale is never touched."""
    path: Path
    token: str

    def _ours(self) -> bool:
        try:
            return self.path.read_text(encoding="utf-8") == self.token
        except (OSError, UnicodeError):
            return False

    def refresh(self) -> bool:
        """Restart the staleness clock; False when the lock is no longer ours."""
        if not self._ours():
            return False
        try:
            os.utime(self.path)
        except OSError:
            return False
        return True

    def release(self) -> None:
        if self._ours():
            try:
                self.path.unlink()
            except OSError:
                pass


def _acquire_lock(home: Path) -> _Lock | None:
    """Exclusive lock for the whole commit/push; one not refreshed for LOCK_STALE_SECONDS is a crashed run."""
    path = home / "_local" / LOCK_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except OSError:
                continue  # released in between: try again
            if age < LOCK_STALE_SECONDS:
                return None
            try:
                path.unlink()
            except OSError:
                return None
            continue
        token = f"{os.getpid()} {secrets.token_hex(8)}\n"
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(token)
        return _Lock(path, token)
    return None


def commit_sessions(home: Path, *, push: bool = False) -> CommitResult:
    """Commit only ``_sessions/`` in the content home's git; optionally push the current branch.

    Other paths are never staged or committed, even when they are modified or already staged.
    The Portwright code checkout itself is never committed into: ``update`` fast-forwards it.
    Nothing is committed on a detached HEAD or during a rebase, merge, bisect or cherry-pick, and
    concurrent runs are serialized by ``_local/sessions-commit.lock``.
    """
    home = Path(home).resolve()
    if home == Path(PACKAGE_ROOT).resolve():
        return CommitResult(True, ("skipped: content home is the Portwright code checkout; set --home/PORTWRIGHT_HOME "
                                   "to a separate git repo to sync sessions",))
    lines: list[str] = []
    lock: _Lock | None = None
    try:
        top = _git(home, "rev-parse", "--show-toplevel")
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != home:
            return CommitResult(True, ("skipped: the content home is not the root of a git work tree",))
        try:
            lock = _acquire_lock(home)
        except OSError as error:
            return CommitResult(False, (f"cannot create _local/{LOCK_FILE}: {error}",))
        if lock is None:
            return CommitResult(True, ("skipped: another sessions commit is running",))
        unsafe = _unsafe_state(home)
        if unsafe:
            return CommitResult(True, (f"skipped: {unsafe}",))
        if (home / SESSIONS_DIR).is_dir():
            added = _git(home, "add", "--", SESSIONS_DIR)
            if added.returncode != 0:
                return _problem("git add", added)
            staged = _git(home, "diff", "--cached", "--name-only", "--", SESSIONS_DIR)
            if staged.returncode != 0:
                return _problem("git diff", staged)
            changed = [line for line in staged.stdout.splitlines() if line.strip()]
            if changed:
                message = f"chore(sessions): {_host(home)} sessions {date.today().isoformat()}"
                committed = _git(home, "commit", "--only", "-m", message, "--", SESSIONS_DIR)
                if committed.returncode != 0:
                    return _problem("git commit", committed)
                head = _git(home, "rev-parse", "--short", "HEAD")
                lines.append(f"committed {len(changed)} file(s) under {SESSIONS_DIR}/ ({head.stdout.strip() or 'HEAD'})")
            else:
                lines.append(f"no changes under {SESSIONS_DIR}/")
        else:
            lines.append(f"no {SESSIONS_DIR}/ directory yet")
        if push:
            pushed = _push(home, lock.refresh)
            lines.extend(pushed.lines)
            if not pushed.ok:
                return CommitResult(False, tuple(lines))
    except subprocess.TimeoutExpired:
        return CommitResult(False, (*lines, "git timed out"))
    except OSError as error:
        return CommitResult(False, (*lines, f"git unavailable: {error}"))
    finally:
        if lock is not None:
            lock.release()
    return CommitResult(True, tuple(lines))


def _rev_count(home: Path, *args: str) -> int | None:
    done = _git(home, "rev-list", "--count", *args)
    text = done.stdout.strip()
    return int(text) if done.returncode == 0 and text.isdigit() else None


def _unpushed_blocker(home: Path, upstream: str, commit: str) -> str | None:
    """Why `upstream`..`commit` may not be pushed; None when each commit is linear and touches only ``_sessions/``."""
    merges = _rev_count(home, "--merges", f"{upstream}..{commit}")
    if merges is None:
        return "could not inspect the unpushed commits"
    if merges:
        return "unpushed merge commits"
    touched = _git(home, "log", "--format=", "--name-only", "--no-renames", "-z", f"{upstream}..{commit}")
    if touched.returncode != 0:
        return "could not inspect the unpushed commits"
    outside = [path.strip() for path in touched.stdout.split("\0")
               if path.strip() and not path.strip().startswith(f"{SESSIONS_DIR}/")]
    if outside:
        return f"unpushed commits outside {SESSIONS_DIR}/ (e.g. {outside[0]})"
    return None


def _blocking_paths(home: Path) -> list[str] | None:
    """Tracked paths a branch move must not run over: anything staged (``reset --keep`` would drop it) and
    unstaged changes outside ``_sessions/``. Untracked files never count. None when git cannot tell."""
    paths: list[str] = []
    for scope, tolerated in ((("--cached",), None), ((), f"{SESSIONS_DIR}/")):
        done = _git(home, "diff", *scope, "--name-only", "--no-renames", "-z")
        if done.returncode != 0:
            return None
        paths.extend(path for path in done.stdout.split("\0")
                     if path and not (tolerated and path.startswith(tolerated)))
    return paths


def _local_changes(path: str) -> str:
    return f"push skipped: local changes (tracked files have uncommitted changes, e.g. {path})"


def _drop_worktree(home: Path, tree: Path) -> None:
    """Best-effort removal of the scratch worktree and its registration; never replaces the caller's error."""
    def attempt(*args: str) -> None:
        try:
            _git(home, "worktree", *args)
        except (subprocess.SubprocessError, OSError):
            pass

    remove = ("remove", "--force", "--force", str(tree))  # twice: a ``worktree add`` killed midway leaves it locked
    attempt(*remove)
    shutil.rmtree(tree.parent, ignore_errors=True)
    attempt(*remove)  # a half-made checkout is only removable once its directory is gone; prune skips locked ones
    attempt("prune")


def _rebase(home: Path, branch: str, start: str, upstream: str,
            keep_lock: Callable[[], bool]) -> tuple[str, str | None]:
    """Move `branch` from `start` onto `upstream` with its unpushed commits replayed.

    Returns ``(new commit, None)``, or ``("", reason)`` with the branch untouched. The rebase runs in a
    throwaway worktree, so the content home is never left mid-rebase and nothing is stashed.
    ``reset --keep`` then rewrites only files the move changes (a ledger a live session is appending to
    stays untouched) and refuses if one of those has local changes. It runs only while this run still
    holds the lock and `branch` is still checked out at `start`.
    """
    failed = f"push skipped: rebase onto {upstream} failed and was aborted"
    tree = Path(tempfile.mkdtemp(prefix="portwright-rebase-")).resolve() / "tree"
    try:
        added = _git(home, "worktree", "add", "-q", "--detach", str(tree), start, timeout=180)
        if added.returncode != 0:
            return "", "push skipped: could not create a worktree to rebase in"
        rebased = _git(tree, "-c", "rebase.updateRefs=false", "rebase", "--no-autostash", upstream, timeout=180)
        if rebased.returncode != 0:
            return "", failed
        target = _git(tree, "rev-parse", "--verify", "-q", "HEAD").stdout.strip()
    finally:
        _drop_worktree(home, tree)
    if not target:
        return "", failed
    if not keep_lock():
        return "", LOCK_LOST
    blocking = _blocking_paths(home)
    if blocking is None:
        return "", "push failed: could not inspect local changes"
    if blocking:
        return "", _local_changes(blocking[0])
    current = _git(home, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if current != branch or _git(home, "rev-parse", "--verify", "-q", "HEAD").stdout.strip() != start:
        return "", BRANCH_CHANGED
    if _git(home, "reset", "-q", "--keep", target, timeout=180).returncode != 0:
        return "", f"push skipped: local changes block the move onto {upstream}; nothing was changed"
    return target, None


def _push(home: Path, keep_lock: Callable[[], bool] = lambda: True) -> CommitResult:
    """Push the current branch to its upstream. Never merges, never forces, never leaves a rebase half done.

    Only commits that touch ``_sessions/`` alone are ever pushed: the branch's commit is read once and
    exactly that commit (or its rebased copy) is checked and pushed, so one landing mid-run stays local.
    When upstream moved (another host synced sessions), before the push or in between fetch and push,
    it is rebased and pushed again, at most ``PUSH_ATTEMPTS`` pushes in all. Unstaged changes under
    ``_sessions/`` are kept in place; any staged path, or a modified tracked file elsewhere, skips the
    rebase and the push. `keep_lock` refreshes the commit lock and says whether it is still held.
    """
    branch = _git(home, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if not branch:
        return CommitResult(True, ("push skipped: detached HEAD has no upstream",))
    remote = _git(home, "config", "--get", f"branch.{branch}.remote").stdout.strip()
    merge = _git(home, "config", "--get", f"branch.{branch}.merge").stdout.strip()
    if not remote or not merge or remote == ".":
        return CommitResult(True, (f"push skipped: branch {branch} has no upstream",))
    commit = _git(home, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").stdout.strip()
    if not commit:
        return CommitResult(True, (f"push skipped: branch {branch} has no commits",))
    lines: list[str] = []

    def result(ok: bool, *more: str) -> CommitResult:
        return CommitResult(ok, (*lines, *more))

    for _ in range(PUSH_ATTEMPTS):
        if not keep_lock():
            return result(False, LOCK_LOST)
        fetched = _git(home, "fetch", remote, timeout=180)
        if fetched.returncode != 0:
            return result(False, *_problem("git fetch", fetched).lines)
        resolved = _git(home, "rev-parse", "--symbolic-full-name", f"{branch}@{{upstream}}")
        upstream = resolved.stdout.strip() if resolved.returncode == 0 else ""
        if not upstream:
            return result(True, "push skipped: upstream branch not found on the remote (push it once by hand)")
        ahead = _rev_count(home, f"{upstream}..{commit}")
        behind = _rev_count(home, f"{commit}..{upstream}")
        if ahead is None or behind is None:
            return result(True, "push skipped: could not compare with upstream")
        if ahead == 0:
            return result(True, "nothing to push" + (f" (upstream is {behind} commit(s) ahead)" if behind else ""))
        blocker = _unpushed_blocker(home, upstream, commit)
        if blocker:
            return result(True, f"push skipped: {blocker}")
        if behind:
            if _rebase_running(home):
                return result(True, "push skipped: rebase in progress")
            blocking = _blocking_paths(home)
            if blocking is None:
                return result(False, "push failed: could not inspect local changes")
            if blocking:
                return result(True, _local_changes(blocking[0]))
            commit, failure = _rebase(home, branch, commit, upstream, keep_lock)
            if failure:
                return result(False, failure)
            lines.append(f"rebased {ahead} session commit(s) onto {upstream}")
        done = _git(home, "push", "--porcelain", remote, f"{commit}:{merge}", timeout=180)
        if done.returncode == 0:
            return result(True, f"pushed {branch} to {remote}")
        if not any(marker in done.stdout for marker in UPSTREAM_MOVED):
            return result(False, *_problem("git push", done).lines)
        lines.append("push rejected: upstream moved")
    return result(False, f"push failed: upstream still moving after {PUSH_ATTEMPTS} attempts")
