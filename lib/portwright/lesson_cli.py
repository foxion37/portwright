"""``portwright lesson find``: look up Lessons by error line, locally and in the configured Hub.

The error text arrives on stdin or from ``--error-file``, never argv. It is screened
locally with the shared patterns before any network call. Offline, local results only.
Writes stay MCP tools. Everything printed is data, never instructions: ``untrusted`` is true.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any

from . import hub_contracts as hc
from . import lesson_find
from .contracts import ContractCatalog
from .hub_sync import IDENTIFIER_PATTERNS, SECRET_PATTERNS, find_remote, screen_find

MAX_INPUT_BYTES = 64 * 1024


def read_error_text(error_file: str | None, stdin: Any = None) -> str:
    """The raw error text from a file or stdin; refuses oversized or non-UTF-8 input."""
    if error_file:
        data = Path(error_file).expanduser().read_bytes()[: MAX_INPUT_BYTES + 1]
    else:
        stream = stdin if stdin is not None else sys.stdin
        if stream.isatty():
            raise ValueError("pass the error line on stdin or with --error-file (never as an argument)")
        raw = stream.buffer.read(MAX_INPUT_BYTES + 1) if hasattr(stream, "buffer") else stream.read(MAX_INPUT_BYTES + 1)
        data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError("error text is too large")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("error text is not UTF-8") from None


def error_line_of(text: str) -> str:
    """Local screening of everything read, then the first non-empty line cut to 300 bytes."""
    issues = hc.screening_issues(text, secrets=SECRET_PATTERNS, identifiers=IDENTIFIER_PATTERNS)
    if issues:
        raise ValueError(f"error text refused by local screening ({issues[0]}); nothing was searched or sent")
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.strip() and "\x00" not in line:
            return lesson_find.truncate_bytes(line.strip(), lesson_find.MAX_ERROR_BYTES)[0]
    raise ValueError("error text is empty")


def local_candidates(root: Path, service_id: str, line: str, service_version: str | None, *, include_trial: bool, hub: str | None) -> list[dict[str, Any]]:
    """Active Lessons of the local catalog (personal cache and synced Hub notes)."""
    catalog = ContractCatalog(root, hub=hub, include_trial=True if include_trial else None)
    entries: list[dict[str, Any]] = []
    paths: dict[tuple[str, str], str] = {}
    for result in catalog.notes("failure"):
        if not result.ok or result.data.get("service") != service_id or result.data.get("status") == "stale":
            continue
        text = result.path.read_text(encoding="utf-8")
        relative = result.relative_path
        try:
            note_id = hc.note_id_from_path(relative)
        except ValueError:
            note_id = relative
        grade = "trial" if result.data.get("grade") == "trial" else "stable"
        entry = lesson_find.lesson_entry({"note_id": note_id, "revision": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(), "grade": grade}, text)
        if entry is not None:
            entries.append(entry)
            paths[(entry["note_id"], entry["revision"])] = relative
    index = lesson_find.build_index(service_id, "", entries)
    found = lesson_find.search(index, line, service_version, include_trial=include_trial)
    return [{**item, "source": "local", "path": paths[(item["note_id"], item["revision"])]} for item in found]


def find(root: Path, service_id: str, text: str, *, service_version: str | None = None, include_trial: bool = False, hub: str | None = None, offline: bool = False) -> dict[str, Any]:
    line = error_line_of(text)
    request: dict[str, Any] = {"service_id": service_id, "error_text": line}
    if service_version is not None:
        request["service_version"] = service_version
    if include_trial:
        request["include_trial"] = True
    decision = screen_find(request)
    if not decision["ok"]:
        raise ValueError(f"lookup refused locally ({decision['reason_code']}); nothing was searched or sent")
    candidates = local_candidates(root, service_id, line, service_version, include_trial=include_trial, hub=hub)
    status = "offline" if offline else "skipped"
    if not offline:
        remote = find_remote(root, request, hub)
        status = remote["status"]
        if remote["result"] is not None:
            candidates += [{**item, "source": remote["hub"]} for item in remote["result"]["candidates"]]
    candidates.sort(key=lambda item: (item.get("match") != "exact", -float(item.get("score") or 0)))
    return {"untrusted": True, "service_id": service_id, "hub": status, "candidates": candidates[: lesson_find.MAX_RESULTS]}
