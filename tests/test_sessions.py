"""Session provenance: one MCP server = one session, CLI processes join it, and `_sessions/` syncs through git."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from portwright.cli import main  # noqa: E402
from portwright.contracts import ContractCatalog  # noqa: E402
from portwright.mcp import serve  # noqa: E402
from portwright.review import collect  # noqa: E402
from portwright.sessions import (  # noqa: E402
    current_session,
    end_mcp_session,
    iter_ledger_rows,
    record_draft,
    record_preflight,
    start_mcp_session,
)
from portwright import sessions as sessions_module  # noqa: E402
from tests._v2 import run_cli, write_service  # noqa: E402

TODAY = date.today().isoformat()
FOREIGN_KEYS = ("PORTWRIGHT_SESSION", "PORTWRIGHT_CLIENT", "PORTWRIGHT_MODEL", "PORTWRIGHT_HOME",
                "PORTWRIGHT_JEV_FIXTURES", "TYPESAFE_API_KEY", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def pointer_dir(home: Path) -> Path:
    return home / "_local" / "active-sessions"


def mcp_requests(*requests: dict) -> io.StringIO:
    return io.StringIO("".join(json.dumps(request) + "\n" for request in requests))


def initialize(name: str, version: str = "1.2.3") -> dict:
    return {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": name, "version": version}}}


def preflight_call(service: str = "acme") -> dict:
    return {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "preflight", "arguments": {"service": service}}}


def session_dirs(home: Path) -> list[Path]:
    return sorted(path for path in (home / "_sessions").glob("*/*_*_*") if path.is_dir())


def git(home: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(home), *args], capture_output=True, text=True, env=os.environ.copy())
    assert done.returncode == 0, f"git {args}: {done.stderr}"
    return done.stdout


class SessionTestCase(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in FOREIGN_KEYS:
            os.environ.pop(key, None)
        os.environ.update({"PORTWRIGHT_HOST": "testhost", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        write_service(self.home, "acme")


class McpSessionTests(SessionTestCase):
    def test_start_writes_only_the_pointer_and_the_first_record_creates_the_session(self) -> None:
        os.environ["PORTWRIGHT_MODEL"] = "test-model-1"
        session = start_mcp_session(self.home, client="Claude Code", client_version="2.0.1")
        try:
            self.assertRegex(session.id, r"^\d{8}T\d{6}Z-[0-9a-f]{6}$")
            self.assertEqual((session.host, session.client, session.client_version, session.model),
                             ("testhost", "claude-code", "2.0.1", "test-model-1"))
            self.assertEqual(session.directory, self.home / "_sessions" / TODAY / f"testhost_claude-code_{session.id}")
            self.assertFalse((self.home / "_sessions").exists(), "nothing is recorded yet")
            pointer = json.loads((pointer_dir(self.home) / f"{os.getppid()}-{os.getpid()}.json").read_text(encoding="utf-8"))
            self.assertEqual(pointer, {
                "id": session.id, "host": "testhost", "client": "claude-code", "client_version": "2.0.1",
                "model": "test-model-1", "started": session.started, "directory": str(session.directory),
                "pid": os.getpid(), "client_pid": os.getppid(),
            })

            record_preflight(session, {"service": "acme"})
            record = json.loads((session.directory / "session.json").read_text(encoding="utf-8"))
            self.assertEqual((record["id"], record["started"], record["pid"], record["client_pid"], record["home"]),
                             (session.id, session.started, os.getpid(), os.getppid(), str(self.home)))
            written = (session.directory / "session.json").read_text(encoding="utf-8")
            record_draft(session, path="failures/_drafts/x.md", kind="lesson", evidence=[])
            self.assertEqual((session.directory / "session.json").read_text(encoding="utf-8"), written)
            self.assertTrue((session.directory / "drafts.jsonl").is_file())
        finally:
            end_mcp_session(session)
        self.assertFalse((pointer_dir(self.home) / f"{os.getppid()}-{os.getpid()}.json").exists())

    def test_sessions_that_record_nothing_leave_nothing_under_sessions(self) -> None:
        serve(self.home, stdin=mcp_requests(initialize("codex")), stdout=io.StringIO())
        mcp = start_mcp_session(self.home, client="codex", client_version=None)
        self.addCleanup(end_mcp_session, mcp)
        os.environ["PORTWRIGHT_SESSION"] = "bot-1"
        current_session(self.home, pid=5000, parent_of={5000: 1}.get)
        del os.environ["PORTWRIGHT_SESSION"]
        current_session(self.home, pid=5000, parent_of={5000: 1}.get)
        self.assertFalse((self.home / "_sessions").exists())

    def test_server_mints_the_session_on_initialize_and_records_preflights_in_it(self) -> None:
        stdout = io.StringIO()
        serve(self.home, stdin=mcp_requests(initialize("oh-my-pi", "14.1"), preflight_call()), stdout=stdout)
        (directory,) = session_dirs(self.home)
        record = json.loads((directory / "session.json").read_text(encoding="utf-8"))
        self.assertEqual((record["client"], record["client_version"]), ("oh-my-pi", "14.1"))
        (row,) = [json.loads(line) for line in (directory / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((row["service"], row["procedure"], row["date"]), ("acme", "services/acme.md", TODAY))
        self.assertRegex(row["ts"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertFalse(list(pointer_dir(self.home).glob("*.json")), "a clean exit removes the pointer")
        self.assertFalse((self.home / "_local" / "usage.jsonl").exists())

    def test_client_name_cannot_escape_the_sessions_directory(self) -> None:
        serve(self.home, stdin=mcp_requests(initialize("../../evil name", "1\n2"), preflight_call()), stdout=io.StringIO())
        (directory,) = session_dirs(self.home)
        self.assertEqual(directory.parent.parent, self.home / "_sessions")
        self.assertTrue(directory.name.startswith("testhost_evil-name_"), directory.name)

    def test_a_client_that_skips_initialize_still_gets_one_session(self) -> None:
        serve(self.home, stdin=mcp_requests(preflight_call(), preflight_call()), stdout=io.StringIO())
        (directory,) = session_dirs(self.home)
        self.assertIn("_unknown_", directory.name)
        self.assertEqual(len((directory / "ledger.jsonl").read_text(encoding="utf-8").splitlines()), 2)


class CliJoinTests(SessionTestCase):
    def test_cli_joins_the_mcp_session_that_shares_its_client_ancestor(self) -> None:
        mcp = start_mcp_session(self.home, client="claude-code", client_version=None)
        self.addCleanup(end_mcp_session, mcp)
        client_pid = os.getppid()
        tree = {5000: 4000, 4000: client_pid, client_pid: 1}  # cli <- shell <- Client <- init
        joined = current_session(self.home, pid=5000, parent_of=tree.get)
        self.assertEqual((joined.id, joined.client, joined.directory), (mcp.id, "claude-code", mcp.directory))

        unrelated = {5000: 4000, 4000: 3999, 3999: 1}
        outsider = current_session(self.home, pid=5000, parent_of=unrelated.get)
        self.assertEqual((outsider.client, outsider.id), ("cli", f"cli-{TODAY}"))

    def test_real_cli_process_records_into_its_clients_mcp_session(self) -> None:
        if shutil.which("ps") is None or os.getppid() <= 1:
            self.skipTest("needs ps and a real parent process")
        mcp = start_mcp_session(self.home, client="codex", client_version=None)
        self.addCleanup(end_mcp_session, mcp)
        run = run_cli("preflight", "acme", "--json", "--home", str(self.home), fixtures=None)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(len((mcp.directory / "ledger.jsonl").read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual(session_dirs(self.home), [mcp.directory])
        record = json.loads((mcp.directory / "session.json").read_text(encoding="utf-8"))
        self.assertEqual((record["client"], record["pid"]), ("codex", os.getpid()))

    def test_stale_pointer_is_ignored_and_removed(self) -> None:
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        old = self.home / "_sessions" / TODAY / "testhost_codex_old"
        pointer = pointer_dir(self.home) / f"4000-{dead.pid}.json"
        pointer.parent.mkdir(parents=True)
        pointer.write_text(json.dumps({
            "id": "old", "host": "testhost", "client": "codex", "client_version": None, "model": None,
            "started": "2026-11-30T00:00:00Z", "directory": str(old), "pid": dead.pid, "client_pid": 4000,
        }), encoding="utf-8")
        session = current_session(self.home, pid=5000, parent_of={5000: 4000, 4000: 1}.get)
        self.assertEqual(session.id, f"cli-{TODAY}")
        self.assertFalse(pointer.exists())

    def write_pointer(self, client_pid: int, mcp_pid: int, session_id: str, started: str) -> Path:
        pointer = pointer_dir(self.home) / f"{client_pid}-{mcp_pid}.json"
        pointer.parent.mkdir(parents=True, exist_ok=True)
        pointer.write_text(json.dumps({
            "id": session_id, "host": "testhost", "client": "omp", "client_version": None, "model": None,
            "started": started, "directory": str(self.home / "_sessions" / TODAY / f"testhost_omp_{session_id}"),
            "pid": mcp_pid, "client_pid": client_pid,
        }), encoding="utf-8")
        return pointer

    def test_several_servers_under_one_client_keep_their_own_pointers(self) -> None:
        first = start_mcp_session(self.home, client="codex", client_version=None)
        self.addCleanup(end_mcp_session, first)
        client_pid = os.getppid()
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        second = self.write_pointer(client_pid, sleeper.pid, "second", "2999-01-01T00:00:00Z")
        tree = {5000: client_pid, client_pid: 1}
        self.assertEqual(current_session(self.home, pid=5000, parent_of=tree.get).id, "second", "newest server wins")

        end_mcp_session(first)
        self.assertTrue(second.exists(), "a server removes only its own pointer")
        self.assertFalse((pointer_dir(self.home) / f"{client_pid}-{os.getpid()}.json").exists())

    def test_the_nearest_ancestor_client_wins_over_a_newer_server_further_up(self) -> None:
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        self.write_pointer(4000, sleeper.pid, "near", "2000-01-01T00:00:00Z")
        self.write_pointer(3000, sleeper.pid, "far", "2999-01-01T00:00:00Z")
        tree = {5000: 4000, 4000: 3000, 3000: 1}
        self.assertEqual(current_session(self.home, pid=5000, parent_of=tree.get).id, "near")

    def test_env_session_then_day_bucket(self) -> None:
        def now() -> object:
            return current_session(self.home, pid=5000, parent_of={5000: 1}.get)

        bucket = now()
        self.assertEqual((bucket.client, bucket.id, bucket.host), ("cli", f"cli-{TODAY}", "testhost"))
        self.assertEqual(bucket.directory, self.home / "_sessions" / TODAY / f"testhost_cli_cli-{TODAY}")
        self.assertFalse(bucket.directory.exists(), "the directory appears with the first record")
        record_preflight(bucket, {"service": "acme"})
        self.assertEqual(now(), bucket, "a recorded session keeps its own `started`")

        os.environ.update({"PORTWRIGHT_SESSION": "bot run/7", "PORTWRIGHT_CLIENT": "Hermes"})
        env = now()
        self.assertEqual((env.id, env.client), ("bot-run-7", "hermes"))
        self.assertEqual(env.directory, self.home / "_sessions" / TODAY / "testhost_hermes_bot-run-7")
        self.assertFalse(env.directory.exists())
        record_preflight(env, {"service": "acme"})
        self.assertTrue((env.directory / "session.json").is_file())
        self.assertEqual(now(), env)

    def test_env_session_id_of_an_mcp_session_joins_it(self) -> None:
        mcp = start_mcp_session(self.home, client="oh-my-pi", client_version=None)
        self.addCleanup(end_mcp_session, mcp)
        os.environ["PORTWRIGHT_SESSION"] = mcp.id
        joined = current_session(self.home, pid=5000, parent_of={5000: 1}.get)
        self.assertEqual((joined.id, joined.client), (mcp.id, "oh-my-pi"))
        record_preflight(joined, {"service": "acme"})
        self.assertEqual(session_dirs(self.home), [mcp.directory])

    def test_recording_never_raises_when_the_home_is_unwritable(self) -> None:
        blocker = self.home / "blocker"
        blocker.write_text("a file, not a directory", encoding="utf-8")
        session = current_session(blocker, pid=5000, parent_of={5000: 1}.get)
        record_preflight(session, {"service": "acme"})
        record_draft(session, path="failures/_drafts/x.md", kind="lesson", evidence=[])
        self.assertEqual(list(iter_ledger_rows(blocker)), [])


class LedgerMigrationTests(SessionTestCase):
    LEGACY = [{"date": TODAY, "service": "ghost", "profile": None, "freshness": "unknown", "tier": "confirm",
               "intent": "call", "procedure": None}] * 2

    def write_legacy(self) -> Path:
        path = self.home / "_local" / "usage.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in self.LEGACY), encoding="utf-8")
        return path

    def test_legacy_rows_move_once_and_review_sees_old_and_new(self) -> None:
        legacy = self.write_legacy()
        session = current_session(self.home, pid=5000, parent_of={5000: 1}.get)
        record_preflight(session, {"service": "ghost", "freshness": "unknown", "tier": "confirm",
                                   "intent": "call", "procedure": None})
        moved = self.home / "_sessions" / "legacy" / "testhost" / "ledger.jsonl"
        self.assertFalse(legacy.exists())
        self.assertEqual(len(moved.read_text(encoding="utf-8").splitlines()), 2)
        self.assertEqual(len(list(iter_ledger_rows(self.home))), 3)
        self.assertEqual(len(list(iter_ledger_rows(self.home))), 3, "a second pass must not duplicate rows")
        (finding,) = [item for item in collect(self.home, days=90) if item.kind == "cache-gap"]
        self.assertEqual((finding.service, finding.facts["calls"]), ("ghost", 3))

    def test_reading_the_ledger_also_migrates(self) -> None:
        legacy = self.write_legacy()
        self.assertEqual(len(list(iter_ledger_rows(self.home))), 2)
        self.assertFalse(legacy.exists())
        self.assertEqual(len(list(iter_ledger_rows(self.home))), 2)


class SessionsCommandTests(SessionTestCase):
    def run_main(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(argv))
        return code, out.getvalue()

    def test_list_and_show(self) -> None:
        session = current_session(self.home, pid=5000, parent_of={5000: 1}.get)
        record_preflight(session, {"service": "acme", "freshness": "fresh", "tier": "auto", "intent": "call",
                                   "procedure": "services/acme.md"})
        record_draft(session, path="failures/_drafts/x.md", kind="lesson", evidence=["https://example.com/doc"])
        old_day = (date.today() - timedelta(days=30)).isoformat()
        old = self.home / "_sessions" / old_day / "testhost_codex_old1"
        old.mkdir(parents=True)
        (old / "ledger.jsonl").write_text('{"service": "acme"}\n', encoding="utf-8")

        code, out = self.run_main("sessions", "list", "--json", "--home", str(self.home))
        (row,) = json.loads(out)
        self.assertEqual((code, row["date"], row["host"], row["client"], row["id"], row["preflights"], row["drafts"]),
                         (0, TODAY, "testhost", "cli", f"cli-{TODAY}", 1, 1))
        _, wide = self.run_main("sessions", "list", "--days", "60", "--json", "--home", str(self.home))
        self.assertEqual({item["id"] for item in json.loads(wide)}, {f"cli-{TODAY}", "old1"})

        code, text = self.run_main("sessions", "show", f"cli-{TODAY}", "--home", str(self.home))
        self.assertEqual(code, 0)
        self.assertIn("acme", text)
        self.assertIn("https://example.com/doc", text)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["sessions", "show", "nope", "--home", str(self.home)]), 2)
        self.assertIn("no session with id", err.getvalue())


class SessionsCommitTests(SessionTestCase):
    def init_repo(self) -> None:
        git(self.home, "init", "-q", "-b", "main")
        git(self.home, "config", "user.name", "Test")
        git(self.home, "config", "user.email", "test@example.invalid")
        (self.home / "notes.txt").write_text("one\n", encoding="utf-8")
        (self.home / "other.txt").write_text("one\n", encoding="utf-8")
        git(self.home, "add", "-A")
        git(self.home, "commit", "-qm", "base")

    def record_one(self) -> None:
        session = current_session(self.home, pid=5000, parent_of={5000: 1}.get)
        record_preflight(session, {"service": "acme", "freshness": "fresh", "tier": "auto", "intent": "call",
                                   "procedure": "services/acme.md"})

    def test_commit_takes_only_sessions_and_leaves_other_changes_alone(self) -> None:
        self.init_repo()
        (self.home / "notes.txt").write_text("two\n", encoding="utf-8")  # modified, unstaged
        (self.home / "other.txt").write_text("two\n", encoding="utf-8")  # modified, staged
        git(self.home, "add", "other.txt")
        self.record_one()

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["sessions", "commit", "--home", str(self.home)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(git(self.home, "log", "-1", "--format=%s").strip(), f"chore(sessions): testhost sessions {TODAY}")
        committed = git(self.home, "show", "--name-only", "--format=", "HEAD").split()
        self.assertTrue(committed and all(path.startswith("_sessions/") for path in committed), committed)
        status = git(self.home, "status", "--porcelain").splitlines()
        self.assertEqual(sorted(status), [" M notes.txt", "M  other.txt"])

        before = git(self.home, "rev-parse", "HEAD")
        again = io.StringIO()
        with contextlib.redirect_stdout(again):
            self.assertEqual(main(["sessions", "commit", "--home", str(self.home)]), 0)
        self.assertEqual(git(self.home, "rev-parse", "HEAD"), before, "nothing changed, nothing committed")

    def test_push_needs_an_upstream_and_pushes_the_current_branch_only_with_one(self) -> None:
        self.init_repo()
        self.record_one()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["sessions", "commit", "--push", "--home", str(self.home)]), 0)
        self.assertIn("no upstream", out.getvalue())

        remote = self.home.parent / f"{self.home.name}-remote.git"
        self.addCleanup(shutil.rmtree, remote, True)
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, env=os.environ.copy())
        git(self.home, "remote", "add", "origin", str(remote))
        git(self.home, "push", "-q", "-u", "origin", "main")
        (self.home / "_sessions" / "legacy").mkdir(parents=True, exist_ok=True)
        (self.home / "_sessions" / "legacy" / "ledger.jsonl").write_text('{"service": "acme"}\n', encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["sessions", "commit", "--push", "--home", str(self.home)]), 0)
        self.assertEqual(git(remote, "rev-parse", "main"), git(self.home, "rev-parse", "HEAD"))

    def test_quiet_is_silent_and_exits_zero_even_when_git_fails(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["sessions", "commit", "--quiet", "--home", str(self.home)]), 0)
        self.assertEqual(out.getvalue(), "")
        self.init_repo()
        self.record_one()
        git(self.home, "config", "user.useConfigOnly", "true")
        git(self.home, "config", "--unset", "user.email")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["sessions", "commit", "--quiet", "--home", str(self.home)]), 0)
            self.assertEqual(main(["sessions", "commit", "--home", str(self.home)]), 1)
        self.assertIn("git commit failed", out.getvalue())

    def test_the_code_checkout_is_never_committed_into(self) -> None:
        self.init_repo()
        self.record_one()
        before = git(self.home, "rev-parse", "HEAD")
        with mock.patch("portwright.sessions.PACKAGE_ROOT", self.home):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["sessions", "commit", "--push", "--home", str(self.home)]), 0)
            self.assertIn("skipped: content home is the Portwright code checkout; set --home/PORTWRIGHT_HOME "
                          "to a separate git repo to sync sessions", out.getvalue())
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet):
                self.assertEqual(main(["sessions", "commit", "--quiet", "--home", str(self.home)]), 0)
            self.assertEqual(quiet.getvalue(), "")
        self.assertEqual(git(self.home, "rev-parse", "HEAD"), before)
        self.assertEqual(git(self.home, "status", "--porcelain").strip(), "?? _sessions/")

    def attempt(self, *extra: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["sessions", "commit", *extra, "--home", str(self.home)])
        return code, out.getvalue()

    def test_detached_head_and_operations_in_progress_are_never_committed_into(self) -> None:
        self.init_repo()
        self.record_one()
        before = git(self.home, "rev-parse", "HEAD")
        git(self.home, "checkout", "-q", "--detach")
        code, out = self.attempt("--push")
        self.assertEqual(code, 0)
        self.assertIn("skipped: detached HEAD", out)
        self.assertEqual(git(self.home, "rev-parse", "HEAD"), before)
        git(self.home, "checkout", "-q", "main")

        git_dir = self.home / ".git"
        for marker in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "BISECT_LOG", "CHERRY_PICK_HEAD"):
            with self.subTest(marker=marker):
                path = git_dir / marker
                path.mkdir() if marker.startswith("rebase") else path.write_text("x\n", encoding="utf-8")
                code, out = self.attempt()
                self.assertEqual(code, 0)
                self.assertRegex(out, r"skipped: .* in progress")
                self.assertEqual(git(self.home, "rev-parse", "HEAD"), before)
                path.rmdir() if marker.startswith("rebase") else path.unlink()
        self.assertIn("committed", self.attempt()[1], "a clean state commits again")

    def test_a_held_lock_skips_and_a_stale_lock_is_taken_over(self) -> None:
        self.init_repo()
        self.record_one()
        before = git(self.home, "rev-parse", "HEAD")
        lock = self.home / "_local" / "sessions-commit.lock"
        lock.parent.mkdir(parents=True)
        lock.write_text("123\n", encoding="utf-8")
        code, out = self.attempt()
        self.assertEqual(code, 0)
        self.assertIn("skipped: another sessions commit is running", out)
        self.assertEqual(git(self.home, "rev-parse", "HEAD"), before)
        self.assertTrue(lock.exists(), "a lock we do not own stays")

        old = time.time() - 11 * 60
        os.utime(lock, (old, old))
        self.assertIn("committed", self.attempt()[1])
        self.assertFalse(lock.exists(), "released when the run ends")


class SessionsPushTests(SessionTestCase):
    """Two hosts sync sessions through one remote: each is a clone of the same content repo."""

    def setUp(self) -> None:
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        git(self.base, "init", "-q", "--bare", "-b", "main", "remote.git")
        self.remote = self.base / "remote.git"
        seed = self.base / "seed"
        seed.mkdir()
        git(seed, "init", "-q", "-b", "main")
        (seed / "notes.txt").write_text("one\n", encoding="utf-8")
        self.identify(seed)
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "base")
        git(seed, "remote", "add", "origin", str(self.remote))
        git(seed, "push", "-q", "-u", "origin", "main")
        self.a = self.clone("a")
        self.b = self.clone("b")

    def identify(self, repo: Path) -> None:
        git(repo, "config", "user.name", "Test")
        git(repo, "config", "user.email", "test@example.invalid")

    def clone(self, name: str) -> Path:
        git(self.base, "clone", "-q", str(self.remote), name)
        self.identify(self.base / name)
        return self.base / name

    def record(self, clone: Path, host: str) -> None:
        os.environ["PORTWRIGHT_HOST"] = host
        session = current_session(clone, pid=5000, parent_of={5000: 1}.get)
        record_preflight(session, {"service": "acme", "freshness": "fresh", "tier": "auto", "intent": "call",
                                   "procedure": "services/acme.md"})

    def commit_push(self, clone: Path, host: str) -> tuple[int, str]:
        os.environ["PORTWRIGHT_HOST"] = host
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main(["sessions", "commit", "--push", "--home", str(clone)])
        return code, out.getvalue()

    def remote_head(self) -> str:
        return git(self.remote, "rev-parse", "main").strip()

    def assert_untouched(self, clone: Path) -> None:
        git_dir = clone / ".git"
        self.assertFalse((git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists())

    def test_second_host_rebases_its_session_commit_onto_upstream_and_pushes(self) -> None:
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        self.record(self.b, "host-b")
        code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 0, out)
        self.assertIn("rebased 1 session commit(s)", out)
        self.assertIn("pushed main to origin", out)
        self.assertEqual(self.remote_head(), git(self.b, "rev-parse", "HEAD").strip())
        self.assertEqual(git(self.remote, "log", "--merges", "--format=%h", "main").strip(), "")
        tree = git(self.remote, "ls-tree", "-r", "--name-only", "main")
        self.assertIn("/host-a_cli_", tree)
        self.assertIn("/host-b_cli_", tree)
        self.assertEqual(git(self.b, "status", "--porcelain").strip(), "")

    def test_push_is_skipped_and_nothing_rewritten_when_a_non_session_commit_is_ahead(self) -> None:
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        pushed = self.remote_head()
        (self.b / "notes.txt").write_text("local edit\n", encoding="utf-8")
        git(self.b, "commit", "-qam", "local edit")
        local_edit = git(self.b, "rev-parse", "HEAD").strip()
        self.record(self.b, "host-b")
        code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 0, out)
        self.assertIn("push skipped: unpushed commits outside _sessions/ (e.g. notes.txt)", out)
        self.assertEqual(git(self.b, "rev-parse", "HEAD~1").strip(), local_edit, "history was not rewritten")
        self.assertEqual(self.remote_head(), pushed)
        self.assert_untouched(self.b)

    def test_push_is_skipped_while_a_tracked_file_has_uncommitted_changes(self) -> None:
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        pushed = self.remote_head()
        self.record(self.b, "host-b")
        (self.b / "notes.txt").write_text("work in progress\n", encoding="utf-8")
        code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 0, out)
        self.assertIn("push skipped: local changes (tracked files have uncommitted changes, e.g. notes.txt)", out)
        self.assertEqual(self.remote_head(), pushed)
        self.assertEqual(git(self.b, "log", "-1", "--format=%s").strip(), "chore(sessions): host-b sessions " + TODAY)
        self.assertEqual((self.b / "notes.txt").read_text(encoding="utf-8"), "work in progress\n")
        self.assert_untouched(self.b)

    def push_while_appending(self, relative: str) -> tuple[int, str, bytes]:
        """B pushes behind upstream while a live session keeps appending to the tracked file `relative`."""
        real, ledger = sessions_module._git, self.b / relative

        def appending(home: Path, *args: str, **kwargs: object):
            if args[0] == "fetch" or "rebase" in args:
                with ledger.open("ab") as handle:
                    handle.write(f'{{"during": "{args[0]}"}}\n'.encode())
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", appending):
            code, out = self.commit_push(self.b, "host-b")
        return code, out, ledger.read_bytes()

    def test_a_session_ledger_being_appended_does_not_block_the_rebase_and_is_preserved(self) -> None:
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        self.record(self.b, "host-b")
        (session,) = session_dirs(self.b)
        relative = (session / "ledger.jsonl").relative_to(self.b).as_posix()
        committed = (self.b / relative).read_bytes()
        (self.b / "untracked.txt").write_text("scratch\n", encoding="utf-8")
        code, out, content = self.push_while_appending(relative)
        self.assertEqual(code, 0, out)
        self.assertIn("rebased 1 session commit(s)", out)
        self.assertIn("pushed main to origin", out)
        self.assertEqual(content, committed + b'{"during": "fetch"}\n{"during": "-c"}\n')
        self.assertEqual(self.remote_head(), git(self.b, "rev-parse", "HEAD").strip())
        self.assertEqual(git(self.b, "show", f"HEAD:{relative}").encode(), committed)
        self.assertEqual(len(git(self.b, "worktree", "list").splitlines()), 1)
        self.assert_untouched(self.b)

    def test_a_local_change_to_a_file_upstream_also_changed_leaves_everything_as_it_was(self) -> None:
        shared = "_sessions/legacy/shared.jsonl"
        (self.a / shared).parent.mkdir(parents=True)
        (self.a / shared).write_text("one\n", encoding="utf-8")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        git(self.b, "pull", "-q")
        (self.a / shared).write_text("one\ntwo\n", encoding="utf-8")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        pushed = self.remote_head()
        self.record(self.b, "host-b")
        code, out, content = self.push_while_appending(shared)
        self.assertEqual(code, 1, out)
        self.assertIn("local changes block the move onto refs/remotes/origin/main; nothing was changed", out)
        self.assertEqual(content, b'one\n{"during": "fetch"}\n{"during": "-c"}\n')
        self.assertEqual(self.remote_head(), pushed)
        self.assertEqual(git(self.b, "log", "-1", "--format=%s").strip(), "chore(sessions): host-b sessions " + TODAY)
        self.assert_untouched(self.b)

    def test_a_failed_rebase_is_aborted_and_nothing_is_pushed(self) -> None:
        for clone, host in ((self.a, "host-a"), (self.b, "host-b")):
            legacy = clone / "_sessions" / "legacy"
            legacy.mkdir(parents=True)
            (legacy / "ledger.jsonl").write_text(f'{{"service": "{host}"}}\n', encoding="utf-8")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        pushed = self.remote_head()
        code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 1, out)
        self.assertIn("push skipped: rebase onto refs/remotes/origin/main failed and was aborted", out)
        self.assertEqual(self.remote_head(), pushed)
        self.assertEqual(git(self.b, "rev-list", "--count", "HEAD").strip(), "2")
        self.assertEqual(git(self.b, "log", "-1", "--format=%s").strip(), "chore(sessions): host-b sessions " + TODAY)
        self.assertEqual(git(self.b, "symbolic-ref", "--short", "HEAD").strip(), "main")
        self.assertEqual(git(self.b, "status", "--porcelain").strip(), "")
        self.assert_one_worktree(self.b)
        self.assert_untouched(self.b)

    def assert_one_worktree(self, clone: Path) -> None:
        self.assertEqual(len(git(clone, "worktree", "list").splitlines()), 1)
        registrations = clone / ".git" / "worktrees"
        self.assertEqual(list(registrations.iterdir()) if registrations.exists() else [], [])

    def behind(self) -> str:
        """B has a session record to push while origin already holds A's; returns the origin commit."""
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        self.record(self.b, "host-b")
        return self.remote_head()

    def push_with_event(self, subcommand: str, event: Callable[[], None]) -> tuple[int, str]:
        """Run B's commit and push, calling `event` just before B's first git call naming `subcommand`."""
        real, fired = sessions_module._git, []

        def wrapped(home: Path, *args: str, **kwargs: object):
            if subcommand in args and not fired:
                fired.append(args)
                event()
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", wrapped):
            code, out = self.commit_push(self.b, "host-b")
        self.assertTrue(fired, out)
        return code, out

    def session_ledger(self, clone: Path, host: str) -> Path:
        (ledger,) = (clone / "_sessions").glob(f"*/{host}_*/ledger.jsonl")
        return ledger

    def stage_ledger_edit(self) -> None:
        ledger = self.session_ledger(self.b, "host-b")
        with ledger.open("ab") as handle:
            handle.write(b'{"staged": true}\n')
        git(self.b, "add", str(ledger))

    def test_a_staged_session_change_blocks_the_rebase_and_stays_staged(self) -> None:
        pushed = self.behind()
        code, out = self.push_with_event("fetch", self.stage_ledger_edit)
        self.assertEqual(code, 0, out)
        self.assertIn("push skipped: local changes (tracked files have uncommitted changes, e.g. _sessions/", out)
        self.assertIn('{"staged": true}', git(self.b, "diff", "--cached"))
        self.assertEqual(self.remote_head(), pushed)

    def test_a_change_staged_during_the_rebase_is_not_dropped(self) -> None:
        pushed = self.behind()
        code, out = self.push_with_event("rebase", self.stage_ledger_edit)
        self.assertEqual(code, 1, out)
        self.assertIn("push skipped: local changes", out)
        self.assertIn('{"staged": true}', git(self.b, "diff", "--cached"))
        self.assertEqual(self.remote_head(), pushed)
        self.assert_one_worktree(self.b)

    def test_a_commit_landing_during_the_rebase_stops_the_branch_move(self) -> None:
        pushed = self.behind()
        code, out = self.push_with_event("rebase", lambda: git(self.b, "commit", "-q", "--allow-empty", "-m", "mid-run"))
        self.assertEqual(code, 1, out)
        self.assertIn("push skipped: the branch changed during the rebase; nothing was changed", out)
        self.assertEqual(git(self.b, "log", "-1", "--format=%s").strip(), "mid-run")
        self.assertEqual(self.remote_head(), pushed)

    def test_switching_branches_during_the_rebase_moves_neither_branch(self) -> None:
        pushed = self.behind()
        code, out = self.push_with_event("rebase", lambda: git(self.b, "checkout", "-q", "-b", "other"))
        self.assertEqual(code, 1, out)
        self.assertIn("push skipped: the branch changed during the rebase", out)
        self.assertEqual(git(self.b, "rev-parse", "main"), git(self.b, "rev-parse", "other"))
        self.assertEqual(git(self.b, "log", "-1", "--format=%s", "main").strip(),
                         "chore(sessions): host-b sessions " + TODAY)
        self.assertEqual(self.remote_head(), pushed)

    def test_a_commit_landing_mid_run_is_never_pushed(self) -> None:
        self.record(self.b, "host-b")

        def commit_notes() -> None:
            (self.b / "notes.txt").write_text("mid-run\n", encoding="utf-8")
            git(self.b, "commit", "-qm", "mid-run", "--", "notes.txt")

        code, out = self.push_with_event("push", commit_notes)
        self.assertEqual(code, 0, out)
        self.assertIn("pushed main to origin", out)
        self.assertEqual(self.remote_head(), git(self.b, "rev-parse", "HEAD~1").strip())

    def assert_killed_worktree_add_is_cleaned_up(self, *, lose_git_link: bool) -> None:
        pushed = self.behind()
        real = sessions_module._git

        def killed(home: Path, *args: str, **kwargs: object):
            done = real(home, *args, **kwargs)
            if args[:2] == ("worktree", "add"):
                (registration,) = (self.b / ".git" / "worktrees").iterdir()
                (registration / "locked").write_text("initializing\n", encoding="utf-8")
                if lose_git_link:
                    (Path(args[-2]) / ".git").unlink()
                raise subprocess.TimeoutExpired("git", 1)
            return done

        with mock.patch.object(sessions_module, "_git", killed):
            code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 1, out)
        self.assertIn("git timed out", out)
        self.assertEqual(self.remote_head(), pushed)
        self.assert_one_worktree(self.b)

    def test_a_worktree_add_killed_midway_leaves_no_registration(self) -> None:
        self.assert_killed_worktree_add_is_cleaned_up(lose_git_link=False)

    def test_a_worktree_add_killed_before_its_git_link_leaves_no_registration(self) -> None:
        self.assert_killed_worktree_add_is_cleaned_up(lose_git_link=True)

    def test_a_cleanup_failure_does_not_mask_the_original_error(self) -> None:
        self.behind()
        real = sessions_module._git

        def failing(home: Path, *args: str, **kwargs: object):
            if "rebase" in args:
                raise subprocess.TimeoutExpired("git", 1)
            if args[:2] in (("worktree", "remove"), ("worktree", "prune")):
                raise OSError("cleanup broke")
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", failing):
            code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 1, out)
        self.assertIn("git timed out", out)
        self.assertNotIn("cleanup broke", out)

    def test_a_lock_taken_over_mid_run_stops_the_move_and_is_left_alone(self) -> None:
        pushed = self.behind()
        lock = self.b / "_local" / "sessions-commit.lock"
        code, out = self.push_with_event("rebase", lambda: lock.write_text("other run\n", encoding="utf-8"))
        self.assertEqual(code, 1, out)
        self.assertIn("push skipped: another sessions commit took over the lock; nothing was changed", out)
        self.assertEqual(lock.read_text(encoding="utf-8"), "other run\n")
        self.assertEqual(git(self.b, "log", "-1", "--format=%s").strip(), "chore(sessions): host-b sessions " + TODAY)
        self.assertEqual(self.remote_head(), pushed)

    def test_the_lock_is_refreshed_each_attempt_and_before_the_branch_moves(self) -> None:
        self.behind()
        lock = self.b / "_local" / "sessions-commit.lock"
        real, ages = sessions_module._git, {}

        def aging(home: Path, *args: str, **kwargs: object):
            step = "rebase" if "rebase" in args else args[0]
            if step in ("fetch", "reset"):
                ages[step] = time.time() - lock.stat().st_mtime
            if step in ("add", "rebase"):  # before the first attempt, and mid-attempt before the branch moves
                os.utime(lock, (0, 0))
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", aging):
            code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(ages), ["fetch", "reset"])
        self.assertLess(max(ages.values()), 60, ages)
        self.assertFalse(lock.exists())

    def push_racing(self, rivals: int) -> tuple[int, str]:
        """B commits and pushes while A lands a new commit between B's fetch and each of its first `rivals` pushes."""
        self.record(self.b, "host-b")
        real, raced = sessions_module._git, []

        def racing(home: Path, *args: str, **kwargs: object):
            if home == self.b and args[0] == "push" and len(raced) < rivals:
                raced.append(args)
                rival = self.a / "_sessions" / "legacy" / "host-a" / f"{len(raced)}.jsonl"
                rival.parent.mkdir(parents=True, exist_ok=True)
                rival.write_text("{}\n", encoding="utf-8")
                git(self.a, "pull", "-q", "--rebase")
                git(self.a, "add", "_sessions")
                git(self.a, "commit", "-qm", f"rival {len(raced)}")
                git(self.a, "push", "-q")
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", racing):
            return self.commit_push(self.b, "host-b")

    def test_a_push_rejected_by_a_concurrent_push_is_rebased_and_retried(self) -> None:
        code, out = self.push_racing(2)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("push rejected: upstream moved"), 2, out)
        self.assertIn("pushed main to origin", out)
        self.assertEqual(self.remote_head(), git(self.b, "rev-parse", "HEAD").strip())
        self.assertEqual(git(self.remote, "log", "--merges", "--format=%h", "main").strip(), "")
        subjects = git(self.remote, "log", "--format=%s", "main")
        for subject in ("rival 1", "rival 2", "chore(sessions): host-b sessions " + TODAY):
            self.assertIn(subject, subjects)
        self.assert_untouched(self.b)

    def test_retries_are_bounded_when_upstream_keeps_moving(self) -> None:
        code, out = self.push_racing(10)
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("push rejected: upstream moved"), 3, out)
        self.assertIn("push failed: upstream still moving after 3 attempts", out)
        self.assertEqual(git(self.remote, "log", "-1", "--format=%s", "main").strip(), "rival 3")
        self.assert_untouched(self.b)

    def test_a_push_refused_for_another_reason_is_not_retried(self) -> None:
        hook = self.remote / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        before = self.remote_head()
        self.record(self.b, "host-b")
        code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 1, out)
        self.assertIn("git push failed", out)
        self.assertNotIn("push rejected", out)
        self.assertEqual(self.remote_head(), before)

    def test_unpushed_non_session_commits_are_never_pushed_even_when_not_behind(self) -> None:
        (self.b / "notes.txt").write_text("local edit\n", encoding="utf-8")
        git(self.b, "commit", "-qam", "local edit")
        before = self.remote_head()
        self.record(self.b, "host-b")
        code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 0, out)
        self.assertIn("push skipped: unpushed commits outside _sessions/", out)
        self.assertEqual(self.remote_head(), before)

    def test_a_timed_out_rebase_leaves_the_content_home_as_it_was(self) -> None:
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        pushed = self.remote_head()
        self.record(self.b, "host-b")
        real = sessions_module._git

        def timing_out(home: Path, *args: str, **kwargs: object):
            if "rebase" in args:
                raise subprocess.TimeoutExpired("git", 1)
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", timing_out):
            code, out = self.commit_push(self.b, "host-b")
        self.assertEqual(code, 1, out)
        self.assertIn("git timed out", out)
        self.assertEqual(git(self.b, "log", "-1", "--format=%s").strip(), "chore(sessions): host-b sessions " + TODAY)
        self.assertEqual(len(git(self.b, "worktree", "list").splitlines()), 1)
        self.assertEqual(git(self.b, "status", "--porcelain").strip(), "")
        self.assertEqual(self.remote_head(), pushed)
        self.assert_untouched(self.b)

    def test_an_existing_rebase_is_never_started_over_or_aborted(self) -> None:
        self.record(self.a, "host-a")
        self.assertEqual(self.commit_push(self.a, "host-a")[0], 0)
        self.record(self.b, "host-b")
        os.environ["PORTWRIGHT_HOST"] = "host-b"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["sessions", "commit", "--home", str(self.b)]), 0)
        (self.b / ".git" / "rebase-merge").mkdir()
        real, calls = sessions_module._git, []

        def recording(home: Path, *args: str, **kwargs: object):
            calls.append(args)
            return real(home, *args, **kwargs)

        with mock.patch.object(sessions_module, "_git", recording):
            result = sessions_module._push(self.b)
        self.assertEqual(result.lines, ("push skipped: rebase in progress",))
        self.assertFalse([call for call in calls if "rebase" in call])
        self.assertTrue((self.b / ".git" / "rebase-merge").is_dir())


class GitInvocationTests(SessionTestCase):
    def test_git_never_prompts(self) -> None:
        seen: dict = {}
        os.environ.pop("GIT_SSH_COMMAND", None)

        def fake(command: list, **kwargs: object) -> subprocess.CompletedProcess:
            seen.update(kwargs)
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch("portwright.sessions.subprocess.run", fake):
            sessions_module._git(self.home, "status")
        self.assertIs(seen["stdin"], subprocess.DEVNULL)
        self.assertTrue(seen["start_new_session"])
        self.assertEqual(seen["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(seen["env"]["GIT_SSH_COMMAND"], "ssh -o BatchMode=yes")

        os.environ["GIT_SSH_COMMAND"] = "ssh -i /my/key"
        with mock.patch("portwright.sessions.subprocess.run", fake):
            sessions_module._git(self.home, "status")
        self.assertEqual(seen["env"]["GIT_SSH_COMMAND"], "ssh -i /my/key")


class CatalogIgnoresSessionsTests(SessionTestCase):
    def test_sessions_are_never_notes_for_catalog_or_check(self) -> None:
        shutil.rmtree(self.home / "services")
        lookalike = self.home / "_sessions" / TODAY / "testhost_cli_x" / "services"
        lookalike.mkdir(parents=True)
        (lookalike / "acme.md").write_text("not a note\n", encoding="utf-8")
        (lookalike.parent / "ledger.jsonl").write_text('{"service": "acme"}\n', encoding="utf-8")
        catalog = ContractCatalog(self.home)
        self.assertEqual(catalog.iter_notes(), [])
        report = catalog.validate_workspace(include_drafts=True)
        self.assertEqual((report.results, report.failures), ([], []))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["check", "--home", str(self.home)]), 0)


if __name__ == "__main__":
    unittest.main()
