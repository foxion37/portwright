"""Lesson lookup core shared by the CLI, the commons pipeline and the release builder.

The Hub Worker (``hub/src/lesson-find.ts``) implements the same rules; both are held
to ``tests/fixtures/hub/error-signature-vectors.json``. Everything here is
deterministic and offline: no model call, no budget.

``sig1`` (applied in this order, then whitespace collapse): NFKC; ``str.lower()``;
strip backticks; URLs, UUIDs, the home prefix, whole 4+ digit tokens and hex tokens
become placeholders. Everything else (status codes, short numbers, error codes, API
paths, quoted names, flags) stays.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any, Iterable

from . import hub_contracts
from .contracts import _clean_scalar

MAX_ERROR_BYTES = 300
MAX_REASON_BYTES = 200
MAX_RESULTS = 5
SCAN_CAP = 2000
FLOOR = 0.6
MIN_TOKENS = 3
ROOT_CAUSE_BYTES = 400
FIX_BYTES = 600
SIGNATURE_RE = re.compile(r"^sig1:[0-9a-f]{16}$")

_URL = re.compile(r"[a-z][a-z0-9+.\-]*://[^\s<>\"']*[^\s<>\"'.,;:!?)\]}]")
_UUID = re.compile(r"(?<!\w)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?!\w)")
_HOME_TILDE = re.compile(r"(?<![\w~])~(?![^\s/\\])")
_HOME_POSIX = re.compile(r"(?<![\w.~/\\\-])/(?:users|home)/[^\s/\\'\"`:;,)\]]+")
_HOME_WINDOWS = re.compile(r"(?<!\w)[a-z]:[\\/]users[\\/][^\s/\\'\"`:;,)\]]+")
_DIGITS = re.compile(r"(?<!\w)[0-9]{4,}(?!\w)")
_HEX = re.compile(r"(?<!\w)(?:0x[0-9a-f]+|(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{8,})(?!\w)")
_SPACE = re.compile(r"[ \t\r\n\f\v]+")
_PLACEHOLDER = re.compile(r"<(?:url|uuid|home|n|hex)>")
_WORD = re.compile(r"\w+")
_HEADING = re.compile(r"^#{1,6}[ \t]+(.*?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
_ERROR_HEADING = re.compile(r"에러|error", re.IGNORECASE)
_ROOT_HEADING = re.compile(r"진짜 원인|root cause", re.IGNORECASE)
_FIX_HEADING = re.compile(r"고친 방법|fix|resolution|solution", re.IGNORECASE)


def utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def truncate_bytes(text: str, limit: int) -> tuple[str, bool]:
    """Cut on a code-point boundary; returns (text, was_cut)."""
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text, False
    end = limit
    while end > 0 and (data[end] & 0xC0) == 0x80:
        end -= 1
    return data[:end].decode("utf-8"), True


def normalize(line: str) -> str:
    text = unicodedata.normalize("NFKC", line).lower().replace("`", "")
    text = _URL.sub("<url>", text)
    text = _UUID.sub("<uuid>", text)
    text = _HOME_TILDE.sub("<home>", text)
    text = _HOME_POSIX.sub("<home>", text)
    text = _HOME_WINDOWS.sub("<home>", text)
    text = _DIGITS.sub("<n>", text)
    text = _HEX.sub("<hex>", text)
    return _SPACE.sub(" ", text).strip(" ")


def signature(line: str) -> str | None:
    """``sig1:`` + 16 hex chars, or None when nothing but placeholders remains."""
    normalized = normalize(line)
    if not _PLACEHOLDER.sub("", normalized).strip(" "):
        return None
    return "sig1:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def tokens(line: str) -> list[str]:
    return _WORD.findall(_PLACEHOLDER.sub(" ", normalize(line)))


def terms(line: str) -> list[str]:
    """Sorted unigram and bigram set of a line."""
    words = tokens(line)
    return sorted(set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])})


def containment(query_terms: Iterable[str], entry_terms: Iterable[str]) -> float:
    """Query-side containment ``|Q ∩ L| / |Q|`` rounded half-up to four places."""
    query = set(query_terms)
    if not query:
        return 0.0
    ratio = len(query & set(entry_terms)) / len(query)
    return int(ratio * 10000 + 0.5) / 10000


def input_line_issue(value: Any, limit: int = MAX_ERROR_BYTES) -> str | None:
    """Shared one-line check for ``error_text``, ``error_line`` and reasons."""
    if not isinstance(value, str) or not value.strip():
        return "invalid"
    if "\n" in value or "\r" in value or "\x00" in value or utf8_len(value) > limit:
        return "invalid"
    return None


def _sections(markdown: str) -> list[tuple[str, list[str]]]:
    """(heading text, lines) pairs; fenced ``#`` lines are not headings."""
    sections: list[tuple[str, list[str]]] = []
    fenced = False
    for line in markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING.match(line)
        if heading:
            sections.append((heading.group(1), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def _first_line(lines: list[str]) -> str:
    fenced = False
    inside = ""
    seen_fence = False
    for line in lines:
        if _FENCE.match(line):
            if fenced:
                fenced = False
            else:
                fenced = True
                seen_fence = True
            continue
        text = line.strip()
        if not text:
            continue
        if fenced:
            if seen_fence and not inside:
                inside = text
            continue
        return text
    return inside


def frontmatter_value(meta_lines: list[str] | None, key: str) -> str | None:
    """One top-level frontmatter scalar. A double-quoted value is the JSON string the
    shared note renderer writes; anything else follows the note parser's cleaning."""
    for raw in meta_lines or []:
        if raw[:1] in (" ", "\t") or ":" not in raw:
            continue
        name, _, value = raw.partition(":")
        if name.strip() != key:
            continue
        value = value.strip()
        if value.startswith('"'):
            try:
                decoded = json.loads(value)
            except ValueError:
                decoded = None
            if isinstance(decoded, str):
                return decoded
        return _clean_scalar(value)
    return None


def split_note_text(text: str) -> tuple[list[str] | None, str]:
    meta_lines, body_lines = hub_contracts.split_note(text)
    return meta_lines, "\n".join(body_lines)


def extract_error_line(text: str) -> str | None:
    """Frontmatter ``error_line``, else the error section's first line outside code
    fences, else the first line inside its first fence; cut to 300 bytes."""
    meta_lines, body = split_note_text(text)
    declared = frontmatter_value(meta_lines, "error_line")
    if declared and declared.strip():
        return truncate_bytes(re.split(r"\r\n|\r|\n", declared.strip())[0], MAX_ERROR_BYTES)[0]
    for heading, lines in _sections(body):
        if _ERROR_HEADING.search(heading) and not _ROOT_HEADING.search(heading):
            line = _first_line(lines)
            return truncate_bytes(line, MAX_ERROR_BYTES)[0] if line else None
    return None


def note_service_version(text: str) -> str | None:
    value = frontmatter_value(split_note_text(text)[0], "service_version")
    return value if value else None


def _excerpt(body: str, pattern: re.Pattern[str], limit: int) -> tuple[str, bool]:
    for heading, lines in _sections(body):
        if pattern.search(heading):
            return truncate_bytes("\n".join(lines).strip(), limit)
    return "", False


def fix_section(text: str) -> str:
    """The whole fix section of a Lesson (no excerpt cut), '' when it has none."""
    return _excerpt(split_note_text(text)[1], _FIX_HEADING, 1 << 30)[0]


def text_overlap(a: str, b: str) -> float:
    """Symmetric term overlap of two free texts: the smaller of the two containments."""
    left, right = terms(a), terms(b)
    return min(containment(left, right), containment(right, left))


def lesson_entry(note: dict[str, Any], text: str) -> dict[str, Any] | None:
    """Index entry of one live Lesson revision; None when it has no usable error line."""
    line = extract_error_line(text)
    sig = signature(line) if line else None
    if not line or sig is None:
        return None
    meta_lines, body = split_note_text(text)
    root_cause, cut_root = _excerpt(body, _ROOT_HEADING, ROOT_CAUSE_BYTES)
    fix, cut_fix = _excerpt(body, _FIX_HEADING, FIX_BYTES)
    date = frontmatter_value(meta_lines, "last_verified") or frontmatter_value(meta_lines, "date")
    return {
        "note_id": note["note_id"],
        "revision": note["revision"],
        "grade": note["grade"],
        "service_version": note_service_version(text),
        "error_signature": sig,
        "error_terms": terms(line),
        "error_line": line,
        "root_cause": root_cause,
        "fix": fix,
        "truncated": cut_root or cut_fix,
        "revision_date": date or "",
    }


def build_index(service_id: str, commit: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-service snapshot file: exact map (no cap) and similarity list (cap 2,000)."""
    ordered = sorted(entries, key=lambda e: (e["grade"] != "stable", _negate(e["revision_date"]), e["note_id"], e["revision"]))
    by_signature: dict[str, list[dict[str, Any]]] = {}
    for entry in ordered:
        by_signature.setdefault(entry["error_signature"], []).append({k: v for k, v in entry.items() if k != "error_terms"})
    return {"schema_version": 1, "service_id": service_id, "commit": commit, "by_signature": dict(sorted(by_signature.items())), "entries": ordered[:SCAN_CAP]}


def _negate(text: str) -> tuple[int, ...]:
    """Sort key for newest-first dates; a missing date ranks last."""
    return tuple(-ord(ch) for ch in text) if text else (1,)


def _rank(entry: dict[str, Any], service_version: str | None, *, version_first: bool = False) -> tuple:
    grade, same = entry["grade"] != "stable", entry.get("service_version") != service_version
    head = (same, grade) if version_first else (grade, same)
    return (*head, _negate(entry.get("revision_date") or ""), entry["note_id"], entry["revision"])


def search(index: dict[str, Any] | None, error_line: str, service_version: str | None = None, *, include_trial: bool = False, recalled: frozenset[tuple[str, str]] = frozenset()) -> list[dict[str, Any]]:
    """At most five candidates: exact first, then similar by score. Recalled revisions
    never appear; trial only on opt-in. An index without matches answers ``[]``."""
    sig = signature(error_line)
    if not index or sig is None:
        return []

    def visible(entry: dict[str, Any]) -> bool:
        return (include_trial or entry["grade"] == "stable") and (entry["note_id"], entry["revision"]) not in recalled

    def view(entry: dict[str, Any], match: str, score: float) -> dict[str, Any]:
        return {"note_id": entry["note_id"], "revision": entry["revision"], "grade": entry["grade"], "match": match, "score": score,
                "service_version": entry.get("service_version"), "error_line": entry["error_line"],
                "root_cause": entry["root_cause"], "fix": entry["fix"], "truncated": bool(entry["truncated"])}

    exact = sorted((e for e in (index.get("by_signature") or {}).get(sig, []) if visible(e)), key=lambda e: _rank(e, service_version, version_first=True))
    result = [view(e, "exact", 1.0) for e in exact]
    words = tokens(error_line)
    if len(words) >= MIN_TOKENS and len(result) < MAX_RESULTS:
        taken = {(e["note_id"], e["revision"]) for e in exact}
        query = terms(error_line)
        scored = []
        for entry in (index.get("entries") or [])[:SCAN_CAP]:
            if (entry["note_id"], entry["revision"]) in taken or not visible(entry):
                continue
            score = containment(query, entry["error_terms"])
            if score >= FLOOR:
                scored.append((entry, score))
        scored.sort(key=lambda pair: (-pair[1], *_rank(pair[0], service_version)))
        result += [view(e, "similar", s) for e, s in scored]
    return result[:MAX_RESULTS]
