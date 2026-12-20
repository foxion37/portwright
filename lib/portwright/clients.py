from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Sequence

from .compat import IS_WINDOWS, is_dir_link, launcher, launcher_text, make_dir_link, quote, remove_dir_link, shown_command
from .contracts import PACKAGE_ROOT, resource_path

try:
    import tomllib
except ImportError:  # Python < 3.11: only the marker scan guards config.toml
    tomllib = None


START = "<!-- portwright:start"
END = "<!-- portwright:end -->"
MCP_START = "# portwright:mcp:start"
MCP_END = "# portwright:mcp:end"
MCP_SERVERS = ("portwright", "portwright-skills")


def mcp_launch() -> tuple[str, list[str]]:
    """Command and leading args a Client uses to start a Portwright MCP server.

    POSIX Clients run the shell launcher. On Windows, Clients spawn programs without a shell,
    and Node-based ones cannot start a .cmd that way, so they run this Python on the launcher
    script directly, in UTF-8 mode like `bin/portwright.cmd`."""
    if IS_WINDOWS:
        import sys

        return sys.executable, ["-I", "-X", "utf8", str(PACKAGE_ROOT / "bin" / "portwright.py")]
    return str(PACKAGE_ROOT / "bin" / "portwright"), []
OPENCODE_SCHEMA = "https://opencode.ai/config.json"
_JSONC_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)
OMP_EXTENSION_MARKER = "// @portwright-managed"
OMP_EXTENSION_TARGET = ".omp/agent/extensions/portwright.ts"

_TOML_PART = r"""(?:"(?:[^"\\]|\\.)*"|'[^']*'|[A-Za-z0-9_-]+)"""
_TOML_KEY = rf"{_TOML_PART}(?:\s*\.\s*{_TOML_PART})*"
_TOML_TABLE = re.compile(rf"^\[\[?\s*({_TOML_KEY})\s*\]\]?\s*(?:#.*)?$")
_TOML_ASSIGN = re.compile(rf"^({_TOML_KEY})\s*=")
_TOML_PART_RE = re.compile(_TOML_PART)
_TOML_INT = re.compile(r"[+-]?(?:0|[1-9][0-9_]*)(?![0-9A-Za-z_.])")
_TOML_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


class _UnsupportedToml(Exception):
    """A value shape the tomllib-free reader does not understand."""


def _owned_table(parts: Sequence[str]) -> bool:
    return len(parts) >= 2 and parts[0] == "mcp_servers" and parts[1] in MCP_SERVERS


def _toml_skip(text: str, i: int, *, lines: bool) -> int:
    """Skip blanks (and, inside arrays, newlines and comments)."""
    while i < len(text):
        char = text[i]
        if char in " \t" or (lines and char in "\r\n"):
            i += 1
        elif lines and char == "#":
            while i < len(text) and text[i] != "\n":
                i += 1
        else:
            break
    return i


def _toml_value(text: str, i: int) -> tuple[object, int]:
    """Parse a string, boolean, integer or array of those at text[i]; anything else is unsupported."""
    i = _toml_skip(text, i, lines=False)
    if i >= len(text):
        raise _UnsupportedToml
    char = text[i]
    if char == '"':
        if text.startswith('"""', i):
            raise _UnsupportedToml
        out: list[str] = []
        i += 1
        while True:
            if i >= len(text) or text[i] in "\r\n":
                raise _UnsupportedToml
            char = text[i]
            if char == '"':
                return "".join(out), i + 1
            if char != "\\":
                out.append(char)
                i += 1
                continue
            code = text[i + 1:i + 2]
            if code in _TOML_ESCAPES:
                out.append(_TOML_ESCAPES[code])
                i += 2
            elif code in ("u", "U"):
                size = 4 if code == "u" else 8
                digits = text[i + 2:i + 2 + size]
                if len(digits) != size or not re.fullmatch("[0-9A-Fa-f]+", digits):
                    raise _UnsupportedToml
                try:
                    out.append(chr(int(digits, 16)))
                except ValueError as error:
                    raise _UnsupportedToml from error
                i += 2 + size
            else:
                raise _UnsupportedToml
    if char == "'":
        if text.startswith("'''", i):
            raise _UnsupportedToml
        close = text.find("'", i + 1)
        if close < 0 or "\n" in text[i:close] or "\r" in text[i:close]:
            raise _UnsupportedToml
        return text[i + 1:close], close + 1
    if char == "[":
        items: list[object] = []
        i += 1
        while True:
            i = _toml_skip(text, i, lines=True)
            if text[i:i + 1] == "]":
                return items, i + 1
            value, i = _toml_value(text, i)
            items.append(value)
            i = _toml_skip(text, i, lines=True)
            if text[i:i + 1] == ",":
                i += 1
            elif text[i:i + 1] != "]":
                raise _UnsupportedToml
    for word, value in (("true", True), ("false", False)):
        if text.startswith(word, i) and not re.match("[0-9A-Za-z_.-]", text[i + len(word):i + len(word) + 1] or " "):
            return value, i + len(word)
    match = _TOML_INT.match(text, i)
    if match:
        return int(match.group().replace("_", "")), match.end()
    raise _UnsupportedToml


def _toml_line_value(text: str) -> object:
    """Parse the value that starts `text` and require only blanks or a comment after it on its last line."""
    value, i = _toml_value(text, 0)
    i = _toml_skip(text, i, lines=False)
    if i < len(text) and text[i] not in "#\r\n":
        raise _UnsupportedToml
    return value


@dataclass(frozen=True)
class ClientHealth:
    client_id: str
    state: str
    detail: str


@dataclass(frozen=True)
class McpSpec:
    target: str
    format: str  # "json", "toml" or "opencode"
    typed: bool = False  # JSON entries carry "type": "stdio"


@dataclass(frozen=True)
class _TomlScan:
    lines: list[str]
    start: int | None
    end: int | None
    outside: tuple[str, ...]
    headers: tuple[tuple[int, tuple[str, ...], bool], ...] = ()  # (line, key parts, is [[array]]) outside the region
    assigns: tuple[tuple[int, tuple[str, ...], tuple[str, ...], int], ...] = ()  # owned (line, table, key, value offset)
    loose: frozenset[str] = frozenset()  # owned servers defined by dotted keys or inline tables, not by a header
    inline: bool = False  # `mcp_servers = { ... }`
    escaped: bool = False  # a quoted key with an escape the scanner cannot decode
    first_fence: int | None = None  # first line that opens a multi-line string
    orphan: int | None = None  # line of a lone start/end marker (no complete region)

    @property
    def region(self) -> list[str]:
        if self.start is None or self.end is None:
            return []
        return [line.rstrip("\r\n") for line in self.lines[self.start:self.end + 1]]


@dataclass(frozen=True)
class ClientSpec:
    client_id: str
    mode: str
    target: str | None = None
    skills: bool = False
    preamble: str | None = None
    mcp: McpSpec | None = None
    omp_extension: bool = False


CLIENTS = {
    "claude-code": ClientSpec("claude-code", "hook", ".claude/settings.json", skills=True,
                              mcp=McpSpec(".claude.json", "json", typed=True)),
    "codex": ClientSpec("codex", "managed", ".codex/AGENTS.md", skills=True,
                        mcp=McpSpec(".codex/config.toml", "toml")),
    "cursor": ClientSpec("cursor", "manual"),
    "gemini-cli": ClientSpec("gemini-cli", "managed", ".gemini/GEMINI.md",
                             mcp=McpSpec(".gemini/settings.json", "json")),
    "grok": ClientSpec("grok", "managed", ".grok/AGENTS.md", mcp=McpSpec(".grok/config.toml", "toml")),
    "hermes": ClientSpec("hermes", "managed", ".hermes/SOUL.md"),
    "oh-my-pi": ClientSpec("oh-my-pi", "managed", ".omp/agent/AGENTS.md",
                           mcp=McpSpec(".omp/agent/mcp.json", "json"), omp_extension=True),
    "opencode": ClientSpec("opencode", "managed", ".config/opencode/AGENTS.md",
                           mcp=McpSpec(".config/opencode/opencode.json", "opencode")),
    "vscode": ClientSpec(
        "vscode",
        "managed",
        ".copilot/instructions/portwright.instructions.md",
        preamble='---\napplyTo: "**"\n---',
    ),
}


class ClientManager:
    def __init__(self, root: Path, user_home: Path):
        self.root = root.resolve()
        self.user_home = user_home.resolve()

    def install(self, client_id: str) -> ClientHealth:
        spec = self._spec(client_id)
        if spec.mode == "manual":
            return ClientHealth(client_id, "action-required", self._cursor_instructions())
        target = self._target(spec)
        if spec.mode == "hook":
            self._read_json_object(target)
        elif target.is_file():
            target.read_text(encoding="utf-8")
        if spec.skills:
            self._preflight_skill_links(client_id)
        if spec.omp_extension:
            self._preflight_omp_extension()
        if spec.mcp:
            self._plan_mcp(spec.mcp, remove=False)
        if spec.mode == "managed":
            self._install_managed_block(target, preamble=spec.preamble)
        elif spec.mode == "hook":
            self._install_claude_hook(target)
        if spec.mcp:
            plan = self._plan_mcp(spec.mcp, remove=False)
            if plan:
                self._write_mcp(*plan)
        if spec.skills:
            self._install_skill_links(client_id)
        if spec.omp_extension:
            self._install_omp_extension()
        return self._manual_mcp_hint(spec, self.inspect(client_id), remove=False)

    def remove(self, client_id: str) -> ClientHealth:
        spec = self._spec(client_id)
        if spec.mode == "manual":
            return ClientHealth(client_id, "action-required", "Delete the portwright managed block from Cursor User Rules.")
        if spec.mcp:
            self._plan_mcp(spec.mcp, remove=True)
        if spec.mode == "managed":
            self._remove_managed_block(self._target(spec))
        elif spec.mode == "hook":
            self._remove_claude_hook(self._target(spec))
        if spec.mcp:
            plan = self._plan_mcp(spec.mcp, remove=True)
            if plan:
                self._write_mcp(*plan)
        if spec.skills:
            self._remove_skill_links(client_id)
        if spec.omp_extension:
            self._remove_omp_extension()
        return self._manual_mcp_hint(spec, self.inspect(client_id), remove=True)

    def inspect(self, client_id: str) -> ClientHealth:
        spec = self._spec(client_id)
        if spec.mode == "manual":
            return ClientHealth(client_id, "manual", "Cursor User Rules cannot be verified from a file.")
        checks: list[bool] = []
        details: list[str] = []
        if spec.skills:
            skill_root = self._skill_root(client_id)
            for skill in ("portwright-tool-use", "portwright-tool-memory"):
                present = (skill_root / skill / "SKILL.md").is_file()
                checks.append(present)
                details.append(f"{skill}={'ok' if present else 'missing'}")
        if spec.mode == "managed":
            target = self._target(spec)
            text = target.read_text(encoding="utf-8").replace("\r\n", "\n") if target.is_file() else ""
            count = text.count(START)
            # One block whose text is not the current snippet is stale, so `sync` rewrites it.
            current = count == 1 and self._managed_block_text(text) == self._canonical_block()
            checks.append(current)
            details.append("managed-blocks=stale" if count == 1 and not current else f"managed-blocks={count}")
        elif spec.mode == "hook":
            target = self._target(spec)
            present = self._claude_hook_present(target)
            checks.append(present)
            details.append(f"SessionStart-hook={'ok' if present else 'missing'}")
        if spec.mcp:
            mcp_state = self._mcp_state(spec.mcp)
            checks.append(mcp_state == "ok")
            details.append(f"mcp={mcp_state}")
        if spec.omp_extension:
            extension_state = self._omp_extension_state()
            checks.append(extension_state == "ok")
            details.append(f"omp-extension={extension_state}")
        if checks and all(checks):
            state = "ok"
        elif any(checks):
            state = "partial"
        else:
            state = "not-installed"
        return ClientHealth(client_id, state, ", ".join(details))

    def inspect_all(self) -> list[ClientHealth]:
        return [self.inspect(client_id) for client_id in CLIENTS]

    def _spec(self, client_id: str) -> ClientSpec:
        try:
            return CLIENTS[client_id]
        except KeyError as error:
            raise ValueError(f"unknown client {client_id!r}; choose one of: {', '.join(CLIENTS)}") from error

    def _skill_root(self, client_id: str) -> Path:
        if client_id == "claude-code":
            skill_root = self.user_home / ".claude" / "skills"
        else:
            skill_root = self.user_home / ".codex" / "skills"
        if skill_root.is_symlink() or not skill_root.parent.resolve().is_relative_to(self.user_home):
            raise RuntimeError(f"refusing symlink skill root: {skill_root}")
        return skill_root

    def _target(self, spec: ClientSpec) -> Path:
        return self._safe_path(str(spec.target))

    def _safe_path(self, relative: str) -> Path:
        target = self.user_home / relative
        resolved_parent = target.parent.resolve()
        if not resolved_parent.is_relative_to(self.user_home):
            raise RuntimeError(f"refusing Client path outside user home: {target}")
        if target.is_symlink():
            raise RuntimeError(f"refusing symlink Client target: {target}")
        return target

    def _install_skill_links(self, client_id: str) -> None:
        destination_root = self._skill_root(client_id)
        destination_root.mkdir(parents=True, exist_ok=True)
        for skill in ("portwright-tool-use", "portwright-tool-memory"):
            source = PACKAGE_ROOT / "skills" / skill
            destination = destination_root / skill
            if is_dir_link(destination) and destination.resolve() == source.resolve():
                continue
            if destination.exists() or is_dir_link(destination):
                raise RuntimeError(f"refusing to replace existing skill path: {destination}")
            make_dir_link(source, destination)

    def _preflight_skill_links(self, client_id: str) -> None:
        destination_root = self._skill_root(client_id)
        for skill in ("portwright-tool-use", "portwright-tool-memory"):
            source = PACKAGE_ROOT / "skills" / skill
            destination = destination_root / skill
            if is_dir_link(destination) and destination.resolve() == source.resolve():
                continue
            if destination.exists() or is_dir_link(destination):
                raise RuntimeError(f"refusing to replace existing skill path: {destination}")

    def _remove_skill_links(self, client_id: str) -> None:
        destination_root = self._skill_root(client_id)
        for skill in ("portwright-tool-use", "portwright-tool-memory"):
            destination = destination_root / skill
            source = PACKAGE_ROOT / "skills" / skill
            if is_dir_link(destination) and destination.resolve() == source.resolve():
                remove_dir_link(destination)

    def _omp_extension_source(self) -> Path:
        return resource_path(self.root, "install/omp-plugin/extensions/portwright.ts")

    def _omp_extension_target(self) -> Path:
        return self._safe_path(OMP_EXTENSION_TARGET)

    @staticmethod
    def _has_omp_marker(path: Path) -> bool:
        """True when a `//` comment line within the first three lines carries the portwright marker."""
        try:
            with open(path, encoding="utf-8", newline="") as handle:
                for _ in range(3):
                    line = handle.readline()
                    if line == "":
                        break
                    if line.lstrip().startswith("//") and OMP_EXTENSION_MARKER in line:
                        return True
        except (OSError, UnicodeDecodeError):
            return False
        return False

    def _omp_extension_bytes(self) -> bytes:
        """Shipped extension with the runtime CLI path of THIS install substituted in."""
        raw = self._omp_extension_source().read_bytes()
        binary = launcher(PACKAGE_ROOT).as_posix().encode("utf-8")
        return raw.replace(b"__PORTWRIGHT_BIN__", binary)

    def _preflight_omp_extension(self) -> None:
        target = self._omp_extension_target()
        if not target.is_file():
            return
        if target.read_bytes() == self._omp_extension_bytes():
            return
        if not self._has_omp_marker(target):
            raise RuntimeError(f"refusing to overwrite user-modified {OMP_EXTENSION_TARGET}")

    def _install_omp_extension(self) -> None:
        target = self._omp_extension_target()
        shipped = self._omp_extension_bytes()
        if target.is_file() and target.read_bytes() == shipped:
            return
        if target.is_file() and not self._has_omp_marker(target):
            raise RuntimeError(f"refusing to overwrite user-modified {OMP_EXTENSION_TARGET}")
        target.parent.mkdir(parents=True, exist_ok=True)
        self._backup(target)
        self._atomic_write(target, shipped.decode("utf-8"))

    def _remove_omp_extension(self) -> None:
        try:
            target = self._omp_extension_target()
        except RuntimeError:
            return  # symlinked target is unmanaged; leave it for the user
        if not target.is_file():
            return
        try:
            current = target.read_bytes()
        except OSError:
            return
        if current == self._omp_extension_bytes() or self._has_omp_marker(target):
            if current != self._omp_extension_bytes():
                self._backup(target)  # user edits under a managed marker are preserved, never silently lost
            target.unlink()

    def _omp_extension_state(self) -> str:
        """`ok`, `missing`, `stale` (managed but differing), or `unmanaged` (no marker)."""
        try:
            target = self._omp_extension_target()
        except RuntimeError:
            return "unmanaged"
        if not target.is_file():
            return "missing"
        try:
            if target.read_bytes() == self._omp_extension_bytes():
                return "ok"
        except OSError:
            return "stale"
        return "stale" if self._has_omp_marker(target) else "unmanaged"

    def _canonical_block(self) -> str:
        template = resource_path(self.root, "install/snippets/portwright.block.md").read_text(encoding="utf-8")
        option = f" --home {quote(str(self.root))}" if self.root != PACKAGE_ROOT else ""
        if IS_WINDOWS:
            template = template.replace("{{PORTWRIGHT_HOME}}/bin/portwright", shown_command(PACKAGE_ROOT))
        return (template.replace("{{PORTWRIGHT_HOME}}", quote(str(PACKAGE_ROOT)))
                .replace("{{CONTENT_HOME_FLAG}}", option).strip())

    def _install_managed_block(self, target: Path, *, preamble: str | None = None) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if preamble and current.strip() and not current.startswith(f"{preamble.rstrip()}\n"):
            raise ValueError(f"required preamble missing in {target}; refusing to modify existing file")
        cleaned = self._without_managed_block(current).rstrip()
        if preamble and not cleaned:
            cleaned = preamble.rstrip()
        updated = f"{cleaned}\n\n{self._canonical_block()}\n" if cleaned else f"{self._canonical_block()}\n"
        if current == updated:
            return
        self._backup(target)
        self._atomic_write(target, updated)

    def _remove_managed_block(self, target: Path) -> None:
        if not target.is_file():
            return
        current = target.read_text(encoding="utf-8")
        updated = self._without_managed_block(current).rstrip()
        updated = f"{updated}\n" if updated else ""
        if current == updated:
            return
        self._backup(target)
        self._atomic_write(target, updated)

    @staticmethod
    def _without_managed_block(text: str) -> str:
        pattern = re.compile(r"(?ms)^<!-- portwright:start.*?^<!-- portwright:end -->\s*")
        return pattern.sub("", text)

    @staticmethod
    def _managed_block_text(text: str) -> str | None:
        match = re.search(r"(?ms)^<!-- portwright:start.*?^<!-- portwright:end -->", text)
        return match.group(0).strip() if match else None

    def _hook_command(self) -> str:
        # Claude Code runs hooks with bash (Git Bash on Windows), so POSIX quoting and forward slashes.
        script = PACKAGE_ROOT / "install" / "portwright-reminder.sh"
        command = f"bash {shlex.quote(script.as_posix() if IS_WINDOWS else str(script))}"
        if self.root != PACKAGE_ROOT:
            home = self.root.as_posix() if IS_WINDOWS else str(self.root)
            command = f"PORTWRIGHT_HOME={shlex.quote(home)} {command}"
        return command

    def _install_claude_hook(self, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = self._read_json_object(target)
        sessions = self._session_hooks(data, target, create=True)
        command = self._hook_command()
        if not self._hook_in(sessions, command):
            sessions.append({"hooks": [{"type": "command", "command": command, "timeout": 5}]})
        serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current == serialized:
            return
        self._backup(target)
        self._atomic_write(target, serialized)

    def _remove_claude_hook(self, target: Path) -> None:
        if not target.is_file():
            return
        data = self._read_json_object(target)
        command = self._hook_command()
        sessions = self._session_hooks(data, target, create=False)
        filtered = [entry for entry in sessions if not self._hook_in([entry], command)]
        if filtered == sessions:
            return
        self._backup(target)
        data["hooks"]["SessionStart"] = filtered
        self._atomic_write(target, json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    def _claude_hook_present(self, target: Path) -> bool:
        if not target.is_file():
            return False
        try:
            data = self._read_json_object(target)
            sessions = self._session_hooks(data, target, create=False)
        except ValueError:
            return False
        command = self._hook_command()
        return self._hook_in(sessions, command)

    @staticmethod
    def _session_hooks(data: dict[str, object], target: Path, *, create: bool) -> list[object]:
        hooks = data.get("hooks")
        if hooks is None:
            if not create:
                return []
            hooks = {}
            data["hooks"] = hooks
        if not isinstance(hooks, dict):
            raise ValueError(f"expected 'hooks' to be a JSON object in {target}")
        sessions = hooks.get("SessionStart")
        if sessions is None:
            if not create:
                return []
            sessions = []
            hooks["SessionStart"] = sessions
        if not isinstance(sessions, list):
            raise ValueError(f"expected 'hooks.SessionStart' to be a JSON array in {target}")
        return sessions

    @staticmethod
    def _hook_in(entries: list[object], command: str) -> bool:
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            for hook in entry.get("hooks", []):
                if isinstance(hook, dict) and hook.get("command") == command:
                    return True
        return False

    def _mcp_entries(self, mcp: McpSpec) -> dict[str, dict[str, object]]:
        command, prefix = mcp_launch()
        home = str(self.root)
        launches = {
            "portwright": [*prefix, "mcp", "--home", home],
            "portwright-skills": [*prefix, "skills", "serve", "--home", home],
        }
        entries: dict[str, dict[str, object]] = {}
        for name in MCP_SERVERS:
            if mcp.format == "opencode":
                entries[name] = {"type": "local", "command": [command, *launches[name]], "enabled": True}
                continue
            entry: dict[str, object] = {"type": "stdio"} if mcp.typed else {}
            entry["command"] = command
            entry["args"] = launches[name]
            entries[name] = entry
        return entries

    def _mcp_state(self, mcp: McpSpec) -> str:
        """`ok`, `missing`, or `stale` (differing, hand-made outside the managed region, or unreadable)."""
        try:
            path = self._safe_path(mcp.target)
            entries = self._mcp_entries(mcp)
            if mcp.format == "opencode":
                servers = self._opencode_state_servers(mcp)
                current = {name: self._opencode_entry_current(servers.get(name), entry) for name, entry in entries.items()}
                if all(current.values()):
                    return "ok"
                if any(name in servers and not ok for name, ok in current.items()):
                    return "stale"
                return "missing"
            if mcp.format == "json":
                servers = self._json_servers(path, self._read_json_object(path))
                current = {name: self._json_entry_current(servers.get(name), entry) for name, entry in entries.items()}
                if all(current.values()):
                    return "ok"
                if any(name in servers and not ok for name, ok in current.items()):
                    return "stale"
                return "missing"
            scan = self._scan_toml(path, self._read_raw(path) if path.is_file() else "")
            if scan.outside:
                return "ok" if self._unmarked_current(scan, entries) else "stale"
            if scan.start is None:
                return "missing"
            return "ok" if scan.region == self._toml_region(entries) else "stale"
        except (ValueError, RuntimeError):
            return "stale"

    def _plan_mcp(self, mcp: McpSpec, *, remove: bool) -> tuple[Path, str] | None:
        """Validate the MCP target and return (path, new text), or None when nothing needs to change."""
        path = self._safe_path(mcp.target)
        entries = self._mcp_entries(mcp)
        if mcp.format == "json":
            updated = self._plan_mcp_json(path, entries, remove=remove)
        elif mcp.format == "opencode":
            updated = self._plan_mcp_opencode(path, entries, remove=remove)
        else:
            text = self._read_raw(path) if path.is_file() else ""
            updated = self._plan_mcp_toml(path, text, entries, remove=remove)
        return (path, updated) if updated is not None else None

    def _write_mcp(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._backup(path)
        if text == "":
            self._assert_safe_client_path(path)
            path.unlink()
            return
        self._atomic_write(path, text)

    def _plan_mcp_json(self, path: Path, entries: dict[str, dict[str, object]], *, remove: bool) -> str | None:
        data = self._read_json_object(path)
        servers = self._json_servers(path, data)
        if remove:
            names = [name for name in MCP_SERVERS if name in servers]
            if not names:
                return None
            for name in names:
                del servers[name]
            if not servers:
                data.pop("mcpServers", None)
            if not data:
                return ""
        else:
            stale = {name: entry for name, entry in entries.items()
                     if not self._json_entry_current(servers.get(name), entry)}
            if not stale:
                return None
            servers.update(stale)
            data["mcpServers"] = servers
        eol = self._eol(self._read_raw(path)) if path.exists() else "\n"
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        text = re.sub("[\ud800-\udfff]", lambda m: "\\u%04x" % ord(m.group()), text)
        text.encode("utf-8")
        return text.replace("\n", eol) if eol != "\n" else text

    @staticmethod
    def _opencode_jsonc(path: Path) -> Path:
        sibling = path.with_suffix(".jsonc")
        if sibling.is_symlink():
            raise RuntimeError(f"refusing symlink Client target: {sibling}")
        return sibling

    @staticmethod
    def _opencode_entry_current(existing: object, desired: dict[str, object]) -> bool:
        return (isinstance(existing, dict)
                and existing.get("type") == "local"
                and existing.get("command") == desired["command"]
                and existing.get("enabled", True) is True)

    def _opencode_document(self, path: Path) -> dict[str, object] | None:
        """Strictly parsed opencode.json (`{}` when absent or blank); None when it cannot be edited safely."""
        if not path.is_file():
            return {}
        raw = self._read_raw(path)
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict) or not isinstance(data.get("mcp", {}), dict):
            return None
        return data

    def _opencode_lenient_servers(self, path: Path) -> dict[str, object]:
        """The `mcp` object of a file read for judging only: comments are blanked, nothing is ever written back."""
        try:
            text = _JSONC_TOKEN.sub(lambda m: m.group() if m.group().startswith('"') else "", self._read_raw(path))
            data = json.loads(text)
        except (OSError, ValueError):
            return {}
        servers = data.get("mcp") if isinstance(data, dict) else None
        return servers if isinstance(servers, dict) else {}

    def _opencode_state_servers(self, mcp: McpSpec) -> dict[str, object]:
        path = self._safe_path(mcp.target)
        for candidate in (path, self._opencode_jsonc(path)):
            if candidate.is_file():
                return self._opencode_lenient_servers(candidate)
        return {}

    def _plan_mcp_opencode(self, path: Path, entries: dict[str, dict[str, object]], *, remove: bool) -> str | None:
        """New opencode.json text, or None when nothing changes or the file is not ours to edit (see _manual_mcp_hint)."""
        if not remove and self._opencode_jsonc(path).exists():
            return None
        data = self._opencode_document(path)
        if data is None:
            return None
        servers = data.get("mcp", {})
        assert isinstance(servers, dict)
        if remove:
            names = [name for name in MCP_SERVERS if name in servers]
            if not names:
                return None
            for name in names:
                del servers[name]
            if not servers:
                data.pop("mcp", None)
            if not data:
                return ""
        else:
            stale = {name: entry for name, entry in entries.items()
                     if not self._opencode_entry_current(servers.get(name), entry)}
            if not stale:
                return None
            servers.update(stale)
            if not data:
                data["$schema"] = OPENCODE_SCHEMA
            data["mcp"] = servers
        eol = self._eol(self._read_raw(path)) if path.exists() else "\n"
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        text = re.sub("[\ud800-\udfff]", lambda m: "\\u%04x" % ord(m.group()), text)
        text.encode("utf-8")
        return text.replace("\n", eol) if eol != "\n" else text

    def _manual_mcp_hint(self, spec: ClientSpec, health: ClientHealth, *, remove: bool) -> ClientHealth:
        """OpenCode config the adapter must not rewrite (comments, .jsonc, odd shapes): say what to run instead."""
        if not spec.mcp or spec.mcp.format != "opencode":
            return health
        path = self._safe_path(spec.mcp.target)
        exe = launcher_text(PACKAGE_ROOT)
        home = str(self.root)
        if remove:
            present = [candidate for candidate in (path, self._opencode_jsonc(path))
                       if candidate.is_file()
                       and any(name in self._opencode_lenient_servers(candidate) for name in MCP_SERVERS)]
            if not present:
                return health
            commands = [f"opencode mcp remove {name}" for name in MCP_SERVERS]
        else:
            if self._mcp_state(spec.mcp) == "ok":
                return health
            if not self._opencode_jsonc(path).exists() and self._opencode_document(path) is not None:
                return health
            commands = [
                f"opencode mcp add portwright --global -- {quote(exe)} mcp --home {quote(home)}",
                f"opencode mcp add portwright-skills --global -- {quote(exe)} skills serve --home {quote(home)}",
            ]
        return ClientHealth(health.client_id, "action-required",
                            f"{health.detail}; {path.name} left unchanged, run: {'; '.join(commands)}")

    @staticmethod
    def _json_servers(path: Path, data: dict[str, object]) -> dict[str, object]:
        servers = data.get("mcpServers")
        if servers is None:
            return {}
        if not isinstance(servers, dict):
            raise ValueError(f"expected 'mcpServers' to be a JSON object in {path}")
        return servers

    @staticmethod
    def _json_entry_current(existing: object, desired: dict[str, object]) -> bool:
        return (isinstance(existing, dict)
                and existing.get("command") == desired["command"]
                and existing.get("args") == desired["args"]
                and existing.get("type", "stdio") == "stdio")

    def _plan_mcp_toml(self, path: Path, text: str, entries: dict[str, dict[str, object]], *, remove: bool) -> str | None:
        scan = self._scan_toml(path, text)
        lines = scan.lines
        if remove:
            if scan.start is None:
                return self._remove_unmarked_toml(scan, entries) if scan.outside else None
            before, after = lines[:scan.start], lines[scan.end + 1:]
            if before and not before[-1].strip() and (not after or not after[0].strip()):
                before = before[:-1]
            result = "".join(before + after)
            return result if result.strip() else ""
        if scan.outside:
            if self._unmarked_current(scan, entries):
                return None
            raise ValueError(
                f"refusing to modify {path}: {', '.join(scan.outside)} defined outside the "
                f"{MCP_START} / {MCP_END} region; delete it (portwright manages these two servers) and rerun"
            )
        region = self._toml_region(entries)
        if scan.start is not None and scan.region == region:
            return None
        eol = self._eol(text)
        block = "".join(f"{line}{eol}" for line in region)
        if scan.start is not None:
            updated = "".join(lines[:scan.start]) + block + "".join(lines[scan.end + 1:])
        else:
            base = text.rstrip()
            updated = f"{base}{eol}{eol}{block}" if base else block
        self._check_toml_result(path, updated, entries)
        return updated

    def _unmarked_servers(self, scan: _TomlScan) -> dict[str, object] | None:
        """Parsed portwright server tables outside any region, or None when they cannot be read reliably.

        tomllib decides when available (3.11+); otherwise a reader for strings, booleans, integers and
        arrays of those, which returns None (caller falls back to "different") for any other shape.
        """
        if tomllib is not None:
            servers = tomllib.loads("".join(scan.lines)).get("mcp_servers")
            servers = servers if isinstance(servers, dict) else {}
            return {name: servers[name] for name in MCP_SERVERS if name in servers}
        if scan.inline or scan.escaped:
            return None
        values: dict[str, object] = {}

        def descend(parts: Sequence[str]) -> dict[str, object]:
            node = values
            for part in parts:
                child = node.setdefault(part, {})
                if not isinstance(child, dict):
                    raise _UnsupportedToml
                node = child
            return node

        try:
            seen: set[tuple[str, ...]] = set()
            for _, parts, is_array in scan.headers:
                if not _owned_table(parts):
                    continue
                if is_array or parts in seen:
                    return None
                seen.add(parts)
                descend(parts[1:])
            for index, table, key, offset in scan.assigns:
                full = table + key
                node = descend(full[1:-1])
                if full[-1] in node:
                    return None
                node[full[-1]] = _toml_line_value(scan.lines[index].strip()[offset:] + "\n" + "".join(scan.lines[index + 1:]))
        except _UnsupportedToml:
            return None
        return values

    def _unmarked_current(self, scan: _TomlScan, entries: dict[str, dict[str, object]]) -> bool:
        """True when both portwright servers sit outside any region with exactly the expected parsed values."""
        if scan.start is not None or scan.inline or scan.loose & set(entries):
            return False
        values = self._unmarked_servers(scan)
        return values is not None and all(
            values.get(name) == {"command": entry["command"], "args": entry["args"]}
            for name, entry in entries.items())

    def _remove_unmarked_toml(self, scan: _TomlScan, entries: dict[str, dict[str, object]]) -> str | None:
        """Delete the unmarked portwright tables whose values equal the expected entries; None when none qualify."""
        values = self._unmarked_servers(scan)
        if values is None or scan.inline:
            return None
        names = {name for name, entry in entries.items()
                 if name not in scan.loose and values.get(name) == {"command": entry["command"], "args": entry["args"]}}
        if not names:
            return None
        if tomllib is None and scan.first_fence is not None and (
                (scan.orphan is not None and scan.orphan > scan.first_fence)
                or any(_owned_table(parts) and index > scan.first_fence for index, parts, _ in scan.headers)):
            return None  # without a parser, a header or marker after a multi-line string might sit inside that string
        lines = scan.lines
        starts = [index for index, _, _ in scan.headers]
        spans: list[tuple[int, int]] = []
        for index, parts, _ in scan.headers:
            if _owned_table(parts) and parts[1] in names:
                following = [other for other in starts if other > index]
                end = (following[0] if following else len(lines)) - 1
                while end > index and (not lines[end].strip() or lines[end].lstrip().startswith("#")):
                    end -= 1
                spans.append((index, end))
        if scan.orphan is not None and not any(a <= scan.orphan <= b for a, b in spans):
            spans.append((scan.orphan, scan.orphan))
        for start, end in sorted(spans, reverse=True):
            before, after = lines[:start], lines[end + 1:]
            if before and not before[-1].strip() and (not after or not after[0].strip()):
                before = before[:-1]
            elif not before:
                while after and not after[0].strip():
                    after = after[1:]
            lines = before + after
        result = "".join(lines)
        if tomllib is not None:
            try:
                original = tomllib.loads("".join(scan.lines))
                updated = tomllib.loads(result)
            except tomllib.TOMLDecodeError:
                return None
            expected = dict(original)
            servers = {name: value for name, value in dict(original.get("mcp_servers", {})).items() if name not in names}
            if servers:
                expected["mcp_servers"] = servers
            else:
                expected.pop("mcp_servers", None)
            if updated.get("mcp_servers") == {}:
                updated.pop("mcp_servers")
            if updated != expected:
                return None
        return result if result.strip() else ""

    @staticmethod
    def _toml_region(entries: dict[str, dict[str, object]]) -> list[str]:
        def string(value: object) -> str:
            return json.dumps(value, ensure_ascii=False)

        region = [MCP_START]
        for index, (name, entry) in enumerate(entries.items()):
            if index:
                region.append("")
            region.append(f"[mcp_servers.{name}]")
            region.append(f"command = {string(entry['command'])}")
            region.append(f"args = [{', '.join(string(arg) for arg in entry['args'])}]")  # type: ignore[union-attr]
        region.append(MCP_END)
        return region

    @staticmethod
    def _check_toml_result(path: Path, updated: str, entries: dict[str, dict[str, object]]) -> None:
        if tomllib is None:
            return
        try:
            data = tomllib.loads(updated)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"refusing to modify {path}: the result would not be valid TOML ({error})") from error
        servers = data.get("mcp_servers")
        servers = servers if isinstance(servers, dict) else {}
        for name, entry in entries.items():
            if servers.get(name) != {"command": entry["command"], "args": entry["args"]}:
                raise ValueError(f"refusing to modify {path}: [mcp_servers.{name}] would not parse as portwright's entry")

    def _scan_toml(self, path: Path, text: str) -> _TomlScan:
        """Locate the managed region and any portwright server tables outside it, without a TOML parser."""
        if tomllib is not None:
            try:
                tomllib.loads(text)
            except tomllib.TOMLDecodeError as error:
                raise ValueError(f"invalid TOML; refusing to modify {path}: {error}") from error
        lines = text.splitlines(keepends=True)
        unbalanced = ValueError(f"unbalanced {MCP_START} / {MCP_END} markers; refusing to modify {path}")
        start: int | None = None
        end: int | None = None
        outside: list[str] = []
        table: list[str] = []
        fence = ""

        headers: list[tuple[int, tuple[str, ...], bool]] = []
        assigns: list[tuple[int, tuple[str, ...], tuple[str, ...], int]] = []
        loose: set[str] = set()
        inline = False

        escaped = False
        first_fence: int | None = None

        def key_parts(key: str) -> list[str]:
            nonlocal escaped
            parts: list[str] = []
            for part in _TOML_PART_RE.findall(key):
                if part[0] == '"' and "\\" in part:
                    try:
                        parts.append(json.loads(part))
                    except ValueError:  # an escape JSON cannot decode (e.g. \U): the name stays unknown
                        escaped = True
                        parts.append(part[1:-1])
                else:
                    parts.append(part[1:-1] if part[0] in "\"'" else part)
            return parts

        starts: list[int] = []
        ends: list[int] = []
        marker_fence = ""
        for index, raw in enumerate(lines):
            line = raw.strip()
            if marker_fence:
                marker_fence = self._fence_after(line, marker_fence)
                continue
            if line == MCP_START:
                starts.append(index)
            elif line == MCP_END:
                ends.append(index)
            else:
                marker_fence = self._fence_after(line, marker_fence)
        orphan: int | None = None
        if len(starts) > 1 or len(ends) > 1 or (starts and ends and ends[0] < starts[0]):
            raise unbalanced
        if starts and ends:
            start, end = starts[0], ends[0]
        elif starts or ends:
            orphan = (starts or ends)[0]  # Codex dropped half the region's markers; judge the tables by value

        for index, raw in enumerate(lines):
            line = raw.strip()
            if fence:
                fence = self._fence_after(line, fence)
                continue
            if start is not None and end is not None and start <= index <= end:
                continue
            if not line or line.startswith("#"):
                continue
            header = _TOML_TABLE.match(line)
            assign = None if header else _TOML_ASSIGN.match(line)
            if header:
                table = key_parts(header.group(1))
                headers.append((index, tuple(table), line.startswith("[[")))
                if _owned_table(table):
                    outside.append(f"[{'.'.join(table)}]")
            elif assign:
                full = table + key_parts(assign.group(1))
                if _owned_table(full):
                    outside.append(".".join(full))
                    assigns.append((index, tuple(table), tuple(key_parts(assign.group(1))), assign.end()))
                    if not _owned_table(table):
                        loose.add(full[1])
                elif full == ["mcp_servers"]:
                    outside.append("inline mcp_servers table")
                    inline = True
            fence = self._fence_after(line, fence)
            if fence and first_fence is None:
                first_fence = index
        if orphan is not None and not outside:
            raise unbalanced  # a lone marker with no tables to explain it: nothing to adopt, appending a region would duplicate it
        return _TomlScan(lines, start, end, tuple(outside), tuple(headers), tuple(assigns),
                         frozenset(loose), inline, escaped, first_fence, orphan)

    @staticmethod
    def _read_raw(path: Path) -> str:
        """Read a text file without newline translation, so CRLF survives a round trip."""
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()

    @staticmethod
    def _eol(text: str) -> str:
        return "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"

    @staticmethod
    def _fence_after(line: str, fence: str) -> str:
        """Return the multi-line string delimiter still open after `line` ('' when none)."""
        i = 0
        if fence:
            close = ClientManager._multiline_close(line, 0, fence)
            if close < 0:
                return fence
            i = close
        size = len(line)
        while i < size:
            char = line[i]
            if char == "#":
                break
            if line.startswith('"""', i) or line.startswith("'''", i):
                delimiter = line[i:i + 3]
                close = ClientManager._multiline_close(line, i + 3, delimiter)
                if close < 0:
                    return delimiter
                i = close
            elif char == '"':
                i += 1
                while i < size and line[i] != '"':
                    i += 2 if line[i] == "\\" else 1
                i += 1
            elif char == "'":
                close = line.find("'", i + 1)
                i = size if close < 0 else close + 1
            else:
                i += 1
        return ""

    @staticmethod
    def _multiline_close(line: str, start: int, delimiter: str) -> int:
        """Index just past the closing delimiter found from `start`, or -1; backslashes escape only in basic strings."""
        i = start
        while i < len(line):
            if delimiter == '"""' and line[i] == "\\":
                i += 2
            elif line.startswith(delimiter, i):
                i += 3
                extra = 0
                while extra < 2 and line[i:i + 1] == delimiter[0]:
                    i += 1
                    extra += 1
                return i
            else:
                i += 1
        return -1

    def _read_json_object(self, path: Path) -> dict[str, object]:
        if not path.exists() or not self._read_raw(path).strip():
            return {}
        try:
            data = json.loads(self._read_raw(path))
        except json.JSONDecodeError as error:
            raise ValueError(f"invalid JSON; refusing to modify {path}: {error}") from error
        if not isinstance(data, dict):
            raise ValueError(f"expected a JSON object in {path}")
        return data

    @staticmethod
    def _backup(path: Path) -> None:
        if not path.exists():
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, backup)

    def _cursor_instructions(self) -> str:
        return (
            "Cursor User Rules cannot be edited safely through a file. "
            "Paste the text below once into Cursor Settings > Rules > User Rules.\n\n"
            f"{self._canonical_block()}"
        )

    def _atomic_write(self, path: Path, text: str) -> None:
        self._assert_safe_client_path(path)
        descriptor, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            self._assert_safe_client_path(path)
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def _assert_safe_client_path(self, path: Path) -> None:
        if path.is_symlink() or not path.parent.resolve().is_relative_to(self.user_home):
            raise RuntimeError(f"refusing unsafe Client target: {path}")
