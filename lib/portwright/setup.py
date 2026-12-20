"""`portwright setup`: detect installed agents, declare them for this host, wire them, enable Hub lookup."""
from __future__ import annotations

import argparse
import json
import os
import shlex
import socket
import sys
import tempfile
from pathlib import Path

from .clients import CLIENTS, ClientManager
from .compat import shown_command, write_text
from .config import CONFIG_FILE, load_config, resolve_host
from .contracts import PACKAGE_ROOT
from .hub_sync import PUBLIC_HUB_URL

# Agent config directories under the user's home. Only an existing directory counts: executable names
# collide with unrelated tools. vscode and cursor are never detected (editor-bound, set up by hand).
DETECT = (
    ("claude-code", ".claude"),
    ("codex", ".codex"),
    ("gemini-cli", ".gemini"),
    ("grok", ".grok"),
    ("opencode", ".config/opencode"),
    ("oh-my-pi", ".omp/agent"),
    ("hermes", ".hermes"),
)
HUB_CONFIG = Path("_local/hub/config.json")
NO_AGENT = ("No supported agent found. Install one of: Claude Code, Codex, Gemini CLI, Grok Build, "
            "OpenCode, Oh My Pi, Hermes \u2014 then run: portwright setup")
DEEPSEEK = "DeepSeek: use OpenCode or Claude Code (see install/adapters/deepseek.md)"


def detect_clients(user_home: Path) -> list[str]:
    return [client_id for client_id, directory in DETECT if client_id in CLIENTS and (user_home / directory).is_dir()]


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        # mkstemp creates 0600; keep an existing file's mode, give a new one the usual 0644.
        os.chmod(temp, (path.stat().st_mode & 0o7777) if path.exists() else 0o644)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def merge_config(root: Path, host: str, detected: list[str]) -> list[str]:
    """Append newly detected ids to this host's clients (create file or host entry as needed); return the added ids.

    Existing entries, their order, other hosts and unknown keys are preserved; ids are never removed.
    """
    path = root / CONFIG_FILE
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        existed = True
    else:
        data = {"version": 1, "hosts": {}}
        existed = False
    hosts = data["hosts"]
    entry = hosts.get(host)
    if entry is None:
        short = socket.gethostname().split(".")[0].lower()
        claimed = {name.lower() for other in hosts.values() for name in other.get("hostnames", [])}
        hosts[host] = {"clients": list(detected), "hostnames": [short] if short and short not in claimed else []}
        added = list(detected)
    else:
        added = [client_id for client_id in detected if client_id not in entry["clients"]]
        entry["clients"].extend(added)
    if added or not existed:
        _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return added


def ensure_hub_config(root: Path) -> tuple[str, Path]:
    """Create the public Hub lookup config unless one exists. Returns ('configured'|'kept', path)."""
    path = root / HUB_CONFIG
    if os.path.lexists(path):
        return "kept", path
    config = {"schema_version": 1, "active": "public", "hubs": {"public": {"url": PUBLIC_HUB_URL, "include_trial": False}}}
    _atomic_write(path, json.dumps(config, indent=2) + "\n")
    return "configured", path


def _confirm(detected: list[str]) -> bool:
    print("Detected agents: " + ", ".join(detected))
    try:
        answer = input("Connect these agents? [Y/n] ")
    except EOFError:
        return False
    return answer.strip().lower() not in {"n", "no"}


def run_setup(args: argparse.Namespace) -> int:
    from . import cli  # deferred: cli imports this module only when `setup` runs

    root = cli._root(args.home)
    user_home = Path(args.user_home).expanduser().resolve() if args.user_home else Path.home()
    detected = detect_clients(user_home)
    if not detected:
        print(NO_AGENT, file=sys.stderr)
        return 1
    try:
        config = load_config(root)
    except ValueError as error:
        print(f"portwright: {error}", file=sys.stderr)
        return 1
    host = resolve_host(config)
    if not args.yes and sys.stdin.isatty() and not _confirm(detected):
        print("Cancelled; nothing changed.")
        return 0

    added = merge_config(root, host, detected)
    pointer_written = cli._write_content_home_pointer(root, user_home)
    _, _, declared = cli._declared_clients(root)
    manager = ClientManager(root, user_home)
    sync_rows = cli._sync_clients(manager, declared or (), False)
    # A failed or action-required install keeps its own detail (e.g. the manual `opencode mcp add` commands).
    outcome = {row["client"]: row for row in sync_rows if row["status"] in ("failed", "action-required")}
    failures = [client_id for client_id, row in outcome.items() if row["status"] == "failed"]

    clients = []
    for client_id in declared or ():
        if client_id in outcome:
            clients.append({"id": client_id, "state": outcome[client_id]["status"], "detail": outcome[client_id]["detail"]})
        else:
            health = manager.inspect(client_id)
            clients.append({"id": client_id, "state": health.state, "detail": health.detail})

    hub = "skipped"
    hub_path = root / HUB_CONFIG
    if not args.no_hub:
        hub, hub_path = ensure_hub_config(root)

    if args.json:
        print(json.dumps({"host": host, "detected": detected, "added": added, "clients": clients, "hub": hub}, ensure_ascii=False))
    else:
        print(f"host: {host}")
        if pointer_written:
            print(f"content-home: {root} recorded in ~/.config/portwright/content-home")
        for row in clients:
            print(f"[{row['state'].upper()}] {row['id']}: {row['detail']}")
        if hub == "configured":
            print("Shared lessons: on. When a tool fails, the one-line error is screened for secrets and sent to the "
                  "public Portwright Hub to look up verified lessons. "
                  f"Turn off: delete {hub_path} (pass --no-hub on fresh setup).")
        executable = shown_command(PACKAGE_ROOT)
        print(f"Next: use your agent as usual. See what it learned: {executable} report --open")
        print(DEEPSEEK)
    return 1 if failures else 0
