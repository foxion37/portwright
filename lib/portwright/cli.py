from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from .browser import select_menu
from .clients import CLIENTS, ClientManager
from .compat import quote, shown_command, write_text
from .config import CONFIG_FILE, Config, load_config, resolve_host
from .contracts import ContractCatalog, PACKAGE_ROOT, render_report, resource_path
from .jev import JevClient
from .memory import MemoryLifecycle
from .preflight import render_decision, run_preflight
from .review import collect, ledger_rows, prioritize, render, write_report
from .sessions import commit_sessions, find_sessions, list_sessions, render_list, render_show, session_json


def _content_home_override() -> str | None:
    """One-line UTF-8 path in ~/.config/portwright/content-home, when it names an existing directory."""
    pointer = Path("~/.config/portwright/content-home").expanduser()
    try:
        configured = pointer.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not configured:
        return None
    candidate = Path(configured).expanduser()
    if not candidate.is_absolute():
        candidate = Path.home() / candidate  # relative entries resolve against the user's home, never the process cwd
    if candidate.is_dir():
        return str(candidate)
    return None


def _write_content_home_pointer(root: Path, user_home: Path) -> bool:
    """Point ~/.config/portwright/content-home at this content home. Returns True when written/changed."""
    pointer = user_home / ".config" / "portwright" / "content-home"
    line = str(root) + "\n"
    try:
        if pointer.is_file() and pointer.read_text(encoding="utf-8") == line:
            return False
        pointer.parent.mkdir(parents=True, exist_ok=True)
        write_text(pointer, line)
    except OSError:
        return False
    return True


def _root(value: str | None) -> Path:
    if not value:
        value = os.environ.get("PORTWRIGHT_HOME")
    if not value:
        value = _content_home_override()
    return Path(value or PACKAGE_ROOT).expanduser().resolve()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="portwright", description="Tool-use knowledge layer CLI")
    sub = parser.add_subparsers(dest="command")

    for name in ("check", "lint"):
        command = sub.add_parser(name, help="Validate Procedure, Lesson, and draft contracts")
        command.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
        command.add_argument("--strict", action="store_true", help="Reject stale notes")

    preflight = sub.add_parser("preflight", help="Resolve Profile, Procedure, Lesson, freshness, and advisory tier before tool use")
    preflight.add_argument("service", help="Service id, the Procedure file name without .md (for example github)")
    preflight.add_argument("--intent", choices=("call", "instruct", "recover"), default="call", help="call: the agent runs the tool; instruct: about to tell the user a manual step; recover: after a failure (default call)")
    preflight.add_argument("--profile", help="Profile id; default resolves from --cwd")
    preflight.add_argument("--cwd", help="Working directory to route (default: current)")
    preflight.add_argument("--evidence-version", help="Version string read from the current official docs")
    preflight.add_argument("--evidence-fetched-at", help="YYYY-MM-DD the evidence was fetched")
    preflight.add_argument("--evidence-file", help="Text file with the current official docs excerpt (supporting evidence for the optional JEV contradiction check)")
    preflight.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    preflight.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    preflight.add_argument("--hub", choices=("public", "company"), help="Shared Hub to use (default: the active one in _local/hub/config.json)")
    preflight.add_argument("--include-trial", action="store_true", help="Also include experimental trial Lessons (default: stable only)")

    hub = sub.add_parser("hub", help="Synchronize one shared Hub content snapshot")
    hub_sub = hub.add_subparsers(dest="hub_command", required=True)
    sync = hub_sub.add_parser("sync", help="Download the active Hub snapshot and apply recalls")
    sync.add_argument("--hub", choices=("public", "company"), help="Shared Hub to use (default: the active one in _local/hub/config.json)")
    sync.add_argument("--include-trial", action="store_true", help="Also include experimental trial Lessons (default: stable only)")
    sync.add_argument("--offline", action="store_true", help="Use only the cached snapshot; no network call")
    sync.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    lesson = sub.add_parser("lesson", help="Look up Lessons by error line (read-only; writes stay MCP tools)")
    lesson_sub = lesson.add_subparsers(dest="lesson_command", required=True)
    find = lesson_sub.add_parser("find", help="Read the error line from stdin or --error-file, screen it locally, search local Lessons and the configured Hub")
    find.add_argument("--service", required=True, help="Service id whose Lessons to search (for example vercel)")
    find.add_argument("--error-file", help="file holding the error text (stdin when omitted; never an argument)")
    find.add_argument("--service-version", help="Version of the tool that failed, to prefer matching Lessons")
    find.add_argument("--include-trial", action="store_true", help="Also include experimental trial Lessons (default: stable only)")
    find.add_argument("--hub", choices=("public", "company"), help="Shared Hub to use (default: the active one in _local/hub/config.json)")
    find.add_argument("--offline", action="store_true", help="local Lessons only; no network call")
    find.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    browser = sub.add_parser("browser", help="Select a browser menu candidate for a goal (extraction stays in the browser)")
    browser_sub = browser.add_subparsers(dest="browser_command", required=True)
    select = browser_sub.add_parser("select", help="Pick one candidate from a JSON list for a goal")
    select.add_argument("--candidates", required=True, help="JSON file: list of {ref, role, name, url?, snippet?}")
    select.add_argument("--goal", required=True, help="What the user wants to do, in plain words")
    select.add_argument("--json", action="store_true", help="Print machine-readable JSON")

    update = sub.add_parser("update", help="Fast-forward the shared pack and re-validate stale Procedures")
    update.add_argument("--dry-run", action="store_true", help="Show what would change; change nothing and download nothing")
    update.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    update.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    review = sub.add_parser("review", help="Propose improvements from repeated failures and repeated questions")
    review.add_argument("--days", type=int, default=90, help="Look back this many days (default 90)")
    review.add_argument("--no-jev", action="store_true", help="Skip the optional reordering judgment")
    review.add_argument("--no-write", action="store_true", help="Print only; do not save a report")
    review.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    review.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    sessions = sub.add_parser("sessions", help="List, show, or commit the per-session provenance records in _sessions/")
    sessions_sub = sessions.add_subparsers(dest="sessions_command", required=True)
    listing = sessions_sub.add_parser("list", help="One line per session: date, host, client, id, preflight and draft counts")
    listing.add_argument("--days", type=int, default=7, help="Only sessions of the last N days (default 7)")
    listing.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    listing.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    show = sessions_sub.add_parser("show", help="Print one session with its preflight rows and drafts")
    show.add_argument("id", help="Session id, or the <host>_<client>_<id> directory name")
    show.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    commit = sessions_sub.add_parser("commit", help="Commit only _sessions/ in the content home's git; --push also pushes")
    commit.add_argument("--push", action="store_true", help="Push the current branch if it has an upstream")
    commit.add_argument("--quiet", action="store_true", help="Print nothing and always exit 0 (for Client hooks)")
    commit.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    memory = sub.add_parser("memory", help="Create, review, or promote safe memory drafts")
    memory_sub = memory.add_subparsers(dest="memory_command", required=True)
    draft = memory_sub.add_parser("draft", help="Create a Procedure or Lesson draft from the template")
    draft.add_argument("kind", choices=("procedure", "lesson"), help="procedure (how to use a tool) or lesson (a confirmed failure and its fix)")
    draft.add_argument("service", help="Service id, for example github")
    draft.add_argument("slug", nargs="?", help="Short symptom name for a Lesson file, for example timeout")
    draft.add_argument("--evidence", action="append", default=[], metavar="URL_OR_SUMMARY",
                       help="Source URL or short summary recorded in provenance.evidence (repeatable)")
    draft.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    review = memory_sub.add_parser("review", help="Check whether a draft is ready to promote; never moves it")
    review.add_argument("path", help="Draft file under services/_drafts/ or failures/_drafts/")
    review.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    promote = memory_sub.add_parser("promote", help="Move a checked draft into your notes")
    promote.add_argument("path", help="Draft file under services/_drafts/ or failures/_drafts/")
    promote.add_argument("--replace", action="store_true", help="Overwrite an existing note after saving a timestamped .bak- copy")
    promote.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    client = sub.add_parser("client", help="Install, remove, or inspect Client adapters and their MCP server registration")
    client_sub = client.add_subparsers(dest="client_command", required=True)
    install_help = {
        "install": "Wire a Client: instructions, skills or hook, and the portwright and portwright-skills MCP servers",
        "remove": "Unwire a Client; removes only the portwright and portwright-skills MCP server entries",
    }
    for name in ("install", "remove"):
        action = client_sub.add_parser(name, help=install_help[name])
        action.add_argument("client", choices=tuple(CLIENTS), help="Client to wire or unwire")
        action.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
        action.add_argument("--user-home", help="Home directory whose Client settings are read or changed (default: your home)")
    sync = sub.add_parser("sync", help="Install the Clients portwright.json declares for this host and are not yet wired (MCP servers included)")
    sync.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    sync.add_argument("--user-home", help="Home directory whose Client settings are read or changed (default: your home)")
    sync.add_argument("--dry-run", action="store_true", help="Report what would be installed without changing anything")
    sync.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    setup_cmd = sub.add_parser("setup", help="Detect installed agents, wire them, and enable Hub lesson lookup")
    setup_cmd.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    setup_cmd.add_argument("--user-home", help="Home directory whose Client settings are read or changed (default: your home)")
    setup_cmd.add_argument("--yes", action="store_true", help="Do not ask for confirmation")
    setup_cmd.add_argument("--no-hub", action="store_true", help="Do not create the public Hub lookup config")
    setup_cmd.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    doctor = client_sub.add_parser("doctor", help="Report Client wiring, including mcp=ok|missing|stale, and drift from portwright.json")
    doctor.add_argument("client", nargs="?", choices=tuple(CLIENTS), help="Check only this Client (default: all)")
    doctor.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    doctor.add_argument("--user-home", help="Home directory whose Client settings are read or changed (default: your home)")
    doctor.add_argument("--quiet", action="store_true", help="Print one line only on drift between portwright.json and installed Clients; always exit 0")

    legacy_doctor = sub.add_parser("doctor", help="Compatibility alias for client doctor plus repository checks")
    legacy_doctor.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    legacy_doctor.add_argument("--user-home", help="Home directory whose Client settings are read or changed (default: your home)")
    legacy_doctor.add_argument("--quiet", action="store_true", help="Run only the quiet Client drift check")

    status_page = sub.add_parser("status", help="Render one self-contained static HTML status page from the content home")
    status_page.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    status_page.add_argument("--out", help="Output file (default: <home>/_local/status.html)")
    status_page.add_argument("--days", type=int, default=30, help="Window for sessions, preflights and drafts (default 30)")
    status_page.add_argument("--user-home", help="Home directory whose Client settings are read or changed (default: your home)")
    status_page.add_argument("--json", action="store_true", help="Print a single-line JSON summary; no HTML is written")
    status_page.add_argument("--text", action="store_true", help="Print a short text summary; no HTML is written")
    status_page.add_argument("--lang", choices=("ko", "en"), help="Page and summary language (default: ko when LANG starts with ko, else en)")
    status_page.add_argument("--open", action="store_true", help="Open the page in the default browser")

    report = sub.add_parser("report", help="Show in plain words how often your agent read Lessons before using a tool")
    report.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    report.add_argument("--days", type=int, default=7, choices=range(1, 91), metavar="N", help="Window in days, 1 to 90 (default 7)")
    report.add_argument("--lang", choices=("ko", "en"), help="Report language (default: ko when LANG starts with ko, else en)")
    report.add_argument("--json", action="store_true", help="Print the report as one JSON object")
    report.add_argument("--open", action="store_true", help="Also write the status page and open it in the default browser")

    notify = sub.add_parser("notify", help="Send the plain-language report to the chat webhooks in <home>/_local/notify.json")
    notify.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    notify.add_argument("--days", type=int, default=7, choices=range(1, 91), metavar="N", help="Window in days, 1 to 90 (default 7)")
    notify.add_argument("--lang", choices=("ko", "en"), help="Report language (default: ko when LANG starts with ko, else en)")
    notify.add_argument("--dry-run", action="store_true", help="Print the text that would be sent; send nothing")
    notify.add_argument("--json", action="store_true", help="Print one JSON array of {channel, status}")
    notify.add_argument("--print-schedule", action="store_true", help="Print one crontab line; Portwright installs no schedule")

    models = sub.add_parser("models", help="Show the task-class to model-tier routing table agents should follow")
    models.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    models.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")

    skills = sub.add_parser("skills", help="Packaged skill guides, and the portwright-skills MCP server for local and personal-Hub skills")
    skills_sub = skills.add_subparsers(dest="skills_command", required=True)
    skills_sub.add_parser("list", help="List the packaged skills")
    get = skills_sub.add_parser("get", help="Print one packaged skill")
    get.add_argument("name", help="Skill name from skills list")
    serve = skills_sub.add_parser("serve", help="Serve local skill folders and the personal Hub as the stdio MCP server portwright-skills")
    serve.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    status = skills_sub.add_parser("status", help="Compare approved personal skills with their local originals (changed, missing, unapproved)")
    status.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    status.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    stage = skills_sub.add_parser("stage", help="Screen one local original and open a pull request that updates its approved copy")
    stage.add_argument("name", help="Skill name to stage")
    stage.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    stage.add_argument("--no-pr", action="store_true", help="Commit and push the branch without opening a pull request")
    mcp = sub.add_parser("mcp", help="Serve preflight, get_note, and status as a stdio MCP server")
    mcp.add_argument("--home", help="Content home holding your notes (default: PORTWRIGHT_HOME, then the path setup saved in ~/.config/portwright/content-home, else the clone)")
    sub.add_parser("help", help="Show this help")
    return parser


def _check(args: argparse.Namespace) -> int:
    root = _root(args.home)
    report = ContractCatalog(root).validate_workspace(strict=args.strict, include_drafts=True)
    print(render_report(report))
    return 0 if report.ok else 1


def _routing_path(root: Path) -> Path:
    return resource_path(root, "install/model-routing.json")


def _models(args: argparse.Namespace) -> int:
    table = json.loads(_routing_path(_root(args.home)).read_text(encoding="utf-8"))
    if args.json:
        print(json.dumps(table, ensure_ascii=False, indent=2))
        return 0
    print(f"decision model: {table['decision_model']['id']} ({table['decision_model']['use_for']})")
    for entry in table["classes"]:
        tier = entry["tier"] or "-"
        effort = entry["effort"] or "-"
        print(f"{entry['class']:<20} decision={entry['decision']:<13} tier={tier:<9} effort={effort:<10} {entry['note']}")
    for rule in table["rules"]:
        print(f"- {rule}")
    return 0


def _skills(args: argparse.Namespace) -> int:
    if args.skills_command == "serve":
        from .skills_mcp import serve

        serve(_root(args.home))
        return 0
    if args.skills_command in ("status", "stage"):
        from .skills_local import load_config

        try:
            from .skills_publish import stage, status
        except ModuleNotFoundError:
            raise ValueError("skills status and stage need the private work repository checkout") from None

        config = load_config(_root(args.home))
        if args.skills_command == "stage":
            print(json.dumps(stage(config, args.name, open_pr=not args.no_pr), ensure_ascii=False))
            return 0
        rows = status(config)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False))
            return 0
        for row in rows:
            if row["state"] != "unapproved":
                print(f"{row['state']:<8} {row['name']}" + (f"  ({row['root_id']})" if row["root_id"] else ""))
        unapproved = sum(row["state"] == "unapproved" for row in rows)
        print(f"unapproved {unapproved} local skills (--json lists them)")
        return 0
    skill_root = PACKAGE_ROOT / "skills"
    names = sorted(path.parent.name for path in skill_root.glob("*/SKILL.md"))
    if args.skills_command == "list":
        print("\n".join(names))
        return 0
    if args.name not in names:
        raise ValueError(f"unknown skill {args.name!r}; choose one of: {', '.join(names)}")
    print((skill_root / args.name / "SKILL.md").read_text(encoding="utf-8"), end="")
    return 0


def _preflight(args: argparse.Namespace) -> int:
    evidence_text = Path(args.evidence_file).read_text(encoding="utf-8") if args.evidence_file else None
    decision = run_preflight(
        _root(args.home),
        args.service,
        args.intent,
        cwd=Path(args.cwd).expanduser() if args.cwd else None,
        profile_id=args.profile,
        evidence_version=args.evidence_version,
        evidence_fetched_at=args.evidence_fetched_at,
        evidence_text=evidence_text,
        hub=args.hub,
        include_trial=args.include_trial,
    )
    print(json.dumps(decision.to_dict(), ensure_ascii=False, indent=2) if args.json else render_decision(decision))
    return 0


def _review(args: argparse.Namespace) -> int:
    root = _root(args.home)
    findings = collect(root, days=args.days)
    jev = None if args.no_jev else JevClient.from_env()
    findings, order = prioritize(findings, jev)
    rows = len(ledger_rows(root, args.days))
    text = render(findings, days=args.days, ledger_rows=rows, order=order)
    if args.json:
        print(json.dumps({"days": args.days, "ledger_rows": rows, "order": order,
                          "findings": [finding.to_dict() for finding in findings]}, ensure_ascii=False, indent=2))
    else:
        print(text)
    if not args.no_write:
        path = write_report(root, text)
        print(f"saved: {path.relative_to(root)}")
    return 0


def _sessions(args: argparse.Namespace) -> int:
    root = _root(args.home)
    if args.sessions_command == "list":
        summaries = list_sessions(root, days=args.days)
        if args.json:
            print(json.dumps([session_json(item, root) for item in summaries], ensure_ascii=False, indent=2))
        else:
            print(render_list(summaries, args.days))
        return 0
    if args.sessions_command == "show":
        matches = find_sessions(root, args.id)
        if not matches:
            raise ValueError(f"no session with id {args.id!r} (see: portwright sessions list)")
        print("\n\n".join(render_show(item) for item in matches))
        return 0
    try:
        result = commit_sessions(root, push=args.push)
    except (OSError, RuntimeError, ValueError):
        if args.quiet:
            return 0
        raise
    if not args.quiet:
        print("\n".join(result.lines))
    return 0 if result.ok or args.quiet else 1


def _browser(args: argparse.Namespace) -> int:
    candidates = json.loads(Path(args.candidates).read_text(encoding="utf-8"))
    if not isinstance(candidates, list):
        raise ValueError("candidates file must contain a JSON list")
    selection = select_menu(candidates, args.goal, jev=JevClient.from_env(), fixture_id="browser-select")
    if args.json:
        print(json.dumps(selection.to_dict(), ensure_ascii=False, indent=2))
    elif selection.accepted:
        print(f"SELECT: {selection.candidate_ref} -> {selection.value_location} (confidence {selection.confidence:.2f})")
    else:
        print(f"REFUSE: {selection.reject_reason}")
    return 0 if selection.accepted else 1


def _update(args: argparse.Namespace) -> int:
    from .update import render_update, run_update

    report = run_update(_root(args.home), dry_run=args.dry_run)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) if args.json else render_update(report))
    return 0 if not report.refused_conflicts and not report.docs_failed else 1


def _memory(args: argparse.Namespace) -> int:
    lifecycle = MemoryLifecycle(_root(args.home))
    if args.memory_command == "draft":
        if args.kind == "lesson":
            if not args.slug:
                raise ValueError("lesson draft requires a slug")
            result = lifecycle.create_lesson_draft(args.service, args.slug, evidence=args.evidence)
        else:
            if args.slug:
                raise ValueError("procedure draft does not accept a slug")
            result = lifecycle.create_procedure_draft(args.service, evidence=args.evidence)
        if not result.ok:
            print(f"DRAFT BLOCKED: {result.path}")
            for issue in result.issues:
                print(f"  - {issue.render()}")
            return 1
        state = "DRAFT CREATED" if result.created else "DRAFT EXISTS"
        print(f"{state}: {result.path.relative_to(lifecycle.root)}")
        executable = shown_command(PACKAGE_ROOT)
        memory_root = quote(str(lifecycle.root))
        print(
            "Next: edit the draft, then run "
            f"{executable} memory promote {result.path.relative_to(lifecycle.root)} "
            f"--home {memory_root}"
        )
        return 0
    path = Path(args.path)
    if not path.is_absolute():
        path = lifecycle.root / path
    if args.memory_command == "review":
        result = lifecycle.review(path)
    else:
        result = lifecycle.promote(path, replace=args.replace)
    if result.ok:
        state = "PROMOTED" if result.promoted else "READY TO PROMOTE"
        print(f"{state}: {result.path.relative_to(lifecycle.root)}")
        return 0
    print(f"PROMOTION BLOCKED: {result.path}")
    for issue in result.issues:
        print(f"  - {issue.render()}")
    return 1


def _declared_clients(root: Path) -> tuple[Config | None, str, tuple[str, ...] | None]:
    config = load_config(root)
    host = resolve_host(config)
    entry = config.hosts.get(host) if config else None
    return config, host, (entry.clients if entry else None)


def _drift(manager: ClientManager, root: Path, only: str | None) -> tuple[str, list[tuple[str, str]]] | None:
    """Return (host, [(client_id, 'missing'|'undeclared'|'host')]) or None when there is no portwright.json."""
    config, host, declared = _declared_clients(root)
    if config is None:
        return None
    if declared is None:
        return host, [(host, "host")]
    rows: list[tuple[str, str]] = []
    for client_id in CLIENTS:
        if only and client_id != only:
            continue
        if CLIENTS[client_id].mode == "manual":
            continue
        state = manager.inspect(client_id).state
        if client_id in declared and state != "ok":
            rows.append((client_id, "missing"))
        elif client_id not in declared and state in {"ok", "partial"}:
            rows.append((client_id, "undeclared"))
    return host, rows


def _sync_clients(manager: ClientManager, declared: tuple[str, ...], dry_run: bool) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    for client_id in declared:
        health = manager.inspect(client_id)
        if health.state == "ok":
            results.append({"client": client_id, "status": "already-ok", "detail": health.detail})
        elif dry_run:
            results.append({"client": client_id, "status": "would-install", "detail": health.detail})
        else:
            try:
                health = manager.install(client_id)
            except (OSError, RuntimeError, ValueError) as error:
                results.append({"client": client_id, "status": "failed", "detail": str(error)})
                continue
            status = {"ok": "installed", "action-required": "action-required"}.get(health.state, "failed")
            results.append({"client": client_id, "status": status, "detail": health.detail})
    return results


def _sync(args: argparse.Namespace) -> int:
    root = _root(args.home)
    user_home = Path(args.user_home).expanduser().resolve() if args.user_home else Path.home()
    manager = ClientManager(root, user_home)
    config, host, declared = _declared_clients(root)
    if config is None:
        print(f"portwright: {root / CONFIG_FILE} not found; create it from install/portwright.example.json "
              "(per-host Client list) and run `portwright sync` again", file=sys.stderr)
        return 1
    if declared is None:
        print(f"portwright: host {host!r} is not declared in {CONFIG_FILE}; add it under \"hosts\" "
              "or list this machine's short hostname in its \"hostnames\", or set PORTWRIGHT_HOST", file=sys.stderr)
        return 1
    pointer_written = not args.dry_run and _write_content_home_pointer(root, user_home)
    if pointer_written and not args.json:
        print(f"content-home: {root} recorded in ~/.config/portwright/content-home")
    results = _sync_clients(manager, declared, args.dry_run)
    if args.json:
        print(json.dumps({"host": host, "dry_run": args.dry_run, "clients": results}, ensure_ascii=False))
    else:
        print(f"host: {host}")
        for row in results:
            print(f"[{row['status'].upper()}] {row['client']}: {row['detail']}")
    return 1 if any(row["status"] == "failed" for row in results) else 0


def _quiet_doctor(manager: ClientManager, root: Path, only: str | None) -> int:
    try:
        found = _drift(manager, root, only)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"[portwright] connection check failed: {error} (portwright client doctor)")
        return 0
    if not found or not found[1]:
        return 0
    host, rows = found
    words = {"missing": "missing", "undeclared": "undeclared", "host": "has no host entry"}
    parts = [f"{name} {words[kind]}" if kind != "host" else f"{host} {words[kind]}" for name, kind in rows]
    print(f"[portwright] connections out of sync: {', '.join(parts)} (portwright sync)")
    return 0


def _client(args: argparse.Namespace) -> int:
    root = _root(args.home)
    user_home = Path(args.user_home).expanduser().resolve() if args.user_home else Path.home()
    manager = ClientManager(root, user_home)
    if args.client_command == "doctor" and getattr(args, "quiet", False):
        return _quiet_doctor(manager, root, args.client)
    if args.client_command == "install":
        healths = [manager.install(args.client)]
    elif args.client_command == "remove":
        healths = [manager.remove(args.client)]
    elif args.client:
        healths = [manager.inspect(args.client)]
    else:
        healths = manager.inspect_all()
    for health in healths:
        print(f"[{health.state.upper()}] {health.client_id}: {health.detail}")
    drifted = False
    if args.client_command == "doctor":
        found = _drift(manager, root, args.client)
        if found is None:
            print(f"[HINT] {CONFIG_FILE} not found in {root}; declare per-host Clients to enable drift checks "
                  "(see install/portwright.example.json)")
        else:
            host, rows = found
            for name, kind in rows:
                drifted = True
                if kind == "host":
                    print(f"[DRIFT] host {host}: not declared in {CONFIG_FILE} (add it, or set PORTWRIGHT_HOST / hostnames)")
                elif kind == "missing":
                    print(f"[DRIFT] {name}: declared for host {host} but not installed (portwright sync)")
                else:
                    print(f"[DRIFT] {name}: installed but not declared for host {host} (add it to {CONFIG_FILE} or remove it)")
    if args.client_command in {"doctor", "install"}:
        unhealthy = any(health.state in {"partial", "not-installed"} for health in healths)
        return 1 if unhealthy or drifted else 0
    return 0


def _doctor(args: argparse.Namespace) -> int:
    root = _root(args.home)
    namespace = argparse.Namespace(
        home=str(root),
        user_home=args.user_home,
        client_command="doctor",
        client=None,
        quiet=args.quiet,
    )
    if args.quiet:
        return _client(namespace)
    report = ContractCatalog(root).validate_workspace(include_drafts=True)
    print(render_report(report))
    client_code = _client(namespace)
    return 0 if report.ok and client_code == 0 else 1


def _notify(args: argparse.Namespace) -> int:
    from . import notify

    return notify.run(_root(args.home), days=args.days, lang=args.lang or notify.default_lang(), dry_run=args.dry_run,
                      as_json=args.json, print_schedule=args.print_schedule)


def _report(args: argparse.Namespace) -> int:
    from .report import collect_report, default_lang, render_report_text
    from .status_page import open_page, write_status

    root = _root(args.home)
    lang = args.lang or default_lang()
    report = collect_report(root, days=args.days)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(render_report_text(report, lang))
    if args.open:
        page = write_status(root, None, days=30, lang=lang)
        open_page(page)
        print(page, file=sys.stderr if args.json else sys.stdout)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command in (None, "help"):
        parser.print_help()
        return 0
    try:
        if args.command in ("check", "lint"):
            return _check(args)
        if args.command == "preflight":
            return _preflight(args)
        if args.command == "hub":
            from .hub_sync import sync
            print(json.dumps(sync(_root(args.home), hub=args.hub, include_trial=args.include_trial, offline=args.offline),
                             ensure_ascii=False))
            return 0
        if args.command == "lesson":
            from .lesson_cli import find, read_error_text

            print(json.dumps(find(_root(args.home), args.service, read_error_text(args.error_file), service_version=args.service_version,
                                  include_trial=args.include_trial, hub=args.hub, offline=args.offline), ensure_ascii=False))
            return 0
        if args.command == "memory":
            return _memory(args)
        if args.command == "browser":
            return _browser(args)
        if args.command == "update":
            return _update(args)
        if args.command == "review":
            return _review(args)
        if args.command == "sessions":
            return _sessions(args)
        if args.command == "mcp":
            from .mcp import serve

            serve(_root(args.home))
            return 0
        if args.command == "models":
            return _models(args)
        if args.command == "skills":
            return _skills(args)
        if args.command == "sync":
            return _sync(args)
        if args.command == "setup":
            from .setup import run_setup

            return run_setup(args)
        if args.command == "client":
            return _client(args)
        if args.command == "doctor":
            return _doctor(args)
        if args.command == "notify":
            return _notify(args)
        if args.command == "report":
            return _report(args)
        if args.command == "status":
            from .report import default_lang
            from .status_page import collect_status, open_page, render_text, write_status

            lang = args.lang or default_lang()
            user_home = Path(args.user_home).expanduser().resolve() if args.user_home else None
            if args.json or args.text:
                status = collect_status(_root(args.home), days=args.days, user_home=user_home)
                if args.json:
                    print(json.dumps(status, ensure_ascii=False))
                else:
                    print(render_text(status, lang), end="")
                return 0
            page = write_status(_root(args.home), Path(args.out) if args.out else None, days=args.days, user_home=user_home, lang=lang)
            print(page)
            if args.open:
                open_page(page)
            return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"portwright: {error}", file=sys.stderr)
        return 2
    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
