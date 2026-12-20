"""`portwright status` renders one inert, self-contained HTML page."""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import os
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from portwright import cli  # noqa: E402
from portwright.clients import ClientManager  # noqa: E402

HEADINGS = ["Summary", "Hosts and Clients", "Recent sessions", "Most-used services", "Freshness warnings", "Recent learning evidence"]
HEADINGS_KO = ["요약", "호스트·Client 연결", "최근 세션", "많이 쓴 서비스", "신선도 주의", "최근 학습 근거"]


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


def seed(home: Path) -> None:
    today = date.today().isoformat()
    directory = home / "_sessions" / today / "mini_claude-code_abc123"
    directory.mkdir(parents=True)
    (directory / "session.json").write_text(json.dumps({"id": "abc123", "host": "mini", "client": "claude-code"}), encoding="utf-8")
    rows = [{"date": today, "ts": today + "T00:00:00Z", "service": "github", "freshness": "unknown"} for _ in range(2)]
    (directory / "ledger.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    draft = {"ts": today + "T00:00:01Z", "path": "failures/_drafts/x.md", "kind": "lesson", "evidence": ["<script>alert(1)</script>"]}
    (directory / "drafts.jsonl").write_text(json.dumps(draft) + "\n", encoding="utf-8")
    (home / "services").mkdir()
    (home / "services" / "old.md").write_text('---\nid: old\nlast_verified: "2020-01-01"\n---\nbody\n', encoding="utf-8")


class StatusPageTest(unittest.TestCase):
    def render(self, with_config: bool, *extra: str, lang_env: str = "C") -> str:
        with tempfile.TemporaryDirectory() as tmp:
            home, user = Path(tmp) / "home", Path(tmp) / "user"
            home.mkdir()
            user.mkdir()
            seed(home)
            if with_config:
                (home / "portwright.json").write_text(json.dumps({"version": 1, "hosts": {"mini": {"clients": ["oh-my-pi"]}}}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"LANG": lang_env}):
                code, out = run("status", "--home", str(home), "--user-home", str(user), *extra)
            self.assertEqual(code, 0)
            page = Path(out.strip())
            self.assertEqual(page, (home / "_local" / "status.html").resolve())
            return page.read_text(encoding="utf-8")

    def test_sections_escaping_and_no_external_assets(self) -> None:
        html = self.render(True)
        for heading in HEADINGS:
            self.assertIn(f"<h2>{heading}</h2>", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("abc123", html)
        self.assertIn("old.md", html)
        self.assertIn("unknown 2x repeated", html)
        self.assertIn('<html lang="en">', html)
        self.assertIn("<title>Portwright status</title>", html)
        self.assertIsNone(re.search(r"[\uac00-\ud7a3]", html))
        self.assertIsNone(re.search(r"(?:src|href)=|url\(|@import|https?://", html))

    def test_missing_config_renders_hint(self) -> None:
        html = self.render(False)
        self.assertIn("No portwright.json yet", html)
        for heading in HEADINGS:
            self.assertIn(f"<h2>{heading}</h2>", html)

    def test_korean_page_by_flag_or_locale(self) -> None:
        for html in (self.render(True, "--lang", "ko"), self.render(True, lang_env="ko_KR.UTF-8")):
            self.assertIn('<html lang="ko">', html)
            self.assertIn("<title>Portwright 현황</title>", html)
            self.assertIn("unknown 2회 반복", html)
            for heading in HEADINGS_KO:
                self.assertIn(f"<h2>{heading}</h2>", html)

    def test_lang_flag_beats_korean_locale(self) -> None:
        html = self.render(False, "--lang", "en", lang_env="ko_KR.UTF-8")
        self.assertIn("<title>Portwright status</title>", html)

    def _page(self, client: str, prepare) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            home, user = Path(tmp) / "content", Path(tmp) / "user"
            home.mkdir()
            user.mkdir()
            (home / "portwright.json").write_text(json.dumps({"version": 1, "hosts": {"mini": {"clients": [client]}}}), encoding="utf-8")
            prepare(home, user)
            with mock.patch.dict(os.environ, {"PORTWRIGHT_HOST": "mini"}):
                code, out = run("status", "--home", str(home), "--user-home", str(user))
            self.assertEqual(code, 0)
            return Path(out.strip()).read_text(encoding="utf-8")

    def test_separate_content_home_reports_ok(self) -> None:
        html = self._page("oh-my-pi", lambda home, user: ClientManager(home, user).install("oh-my-pi"))
        self.assertIn("mcp=ok", html)
        self.assertIn("<td>ok</td>", html)

    def test_symlinked_skill_root_does_not_crash(self) -> None:
        def prepare(home: Path, user: Path) -> None:
            real = user / "real"
            real.mkdir()
            (user / ".claude").mkdir()
            (user / ".claude" / "skills").symlink_to(real)

        html = self._page("claude-code", prepare)
        self.assertIn("<td>error</td>", html)
        self.assertIn("symlink", html)


class RootResolutionTest(unittest.TestCase):
    def _configure(self, base: Path, content: str | None) -> None:
        cfg = base / ".config" / "portwright"
        cfg.mkdir(parents=True)
        if content is not None:
            (cfg / "content-home").write_text(content, encoding="utf-8")

    def test_content_home_file_resolves(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / "content"
            real.mkdir()
            self._configure(base, str(real) + "\n")
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": ""}):
                self.assertEqual(cli._root(None), real.resolve())

    def test_content_home_missing_path_falls_through(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._configure(base, str(base / "missing") + "\n")
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": ""}):
                self.assertEqual(cli._root(None), cli.PACKAGE_ROOT)

    def test_content_home_missing_file_falls_through(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / ".config" / "portwright").mkdir(parents=True)
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": ""}):
                self.assertEqual(cli._root(None), cli.PACKAGE_ROOT)

    def test_content_home_empty_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._configure(base, "   \n")
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": ""}):
                self.assertEqual(cli._root(None), cli.PACKAGE_ROOT)

    def test_home_arg_wins_over_env_and_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            arg = base / "arg"
            arg.mkdir()
            env = base / "env"
            env.mkdir()
            file_home = base / "file"
            file_home.mkdir()
            self._configure(base, str(file_home) + "\n")
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": str(env)}):
                self.assertEqual(cli._root(str(arg)), arg.resolve())

    def test_env_wins_over_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env = base / "env"
            env.mkdir()
            file_home = base / "file"
            file_home.mkdir()
            self._configure(base, str(file_home) + "\n")
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": str(env)}):
                self.assertEqual(cli._root(None), env.resolve())


class StatusJsonTextTest(unittest.TestCase):
    def _fixture(self) -> tuple[str, str]:
        tmp = tempfile.mkdtemp()
        home, user = Path(tmp) / "home", Path(tmp) / "user"
        home.mkdir()
        user.mkdir()
        seed(home)
        return str(home), str(user)

    def test_json_summary(self) -> None:
        home, user = self._fixture()
        try:
            code, out = run("status", "--json", "--home", home, "--user-home", user)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(set(data), {"version", "home", "host", "counts", "stale_count", "stale",
                                         "window_days", "sessions", "preflights", "learning_drafts",
                                         "clients", "drift", "no_config", "host_undeclared"})
            self.assertEqual(data["counts"], {"procedures": 1, "lessons": 0, "private": 0, "drafts": 0})
            self.assertEqual(data["stale_count"], 1)
            self.assertEqual(data["sessions"], 1)
            self.assertEqual(data["preflights"], 2)
            self.assertEqual(data["learning_drafts"], 1)
            self.assertEqual(data["window_days"], 30)
            self.assertIs(data["no_config"], True)
            self.assertIs(data["host_undeclared"], False)
            self.assertEqual(data["clients"], [])
            self.assertEqual(data["drift"], {"count": 0, "clients": []})
            self.assertEqual(data["home"], str(Path(home).resolve()))
            self.assertEqual(data["version"], (cli.PACKAGE_ROOT / "VERSION").read_text(encoding="utf-8").strip())
            self.assertEqual(data["stale"][0]["path"], "services/old.md")
            self.assertEqual(data["stale"][0]["last_verified"], "2020-01-01")
            self.assertIsInstance(data["stale"][0]["days"], int)
            self.assertGreater(data["stale"][0]["days"], 0)
            self.assertFalse((Path(home) / "_local" / "status.html").exists())
        finally:
            shutil.rmtree(Path(home).parent)

    def test_text_summary(self) -> None:
        home, user = self._fixture()
        try:
            with mock.patch.dict(os.environ, {"LANG": "C"}):
                code, out = run("status", "--text", "--home", home, "--user-home", user)
            self.assertEqual(code, 0)
            self.assertIn("procedures 1", out)
            self.assertIn("lessons 0", out)
            self.assertIn("stale notes 1", out)
            self.assertIn("sessions 1", out)
            self.assertIn("preflight 2", out)
            self.assertIn("Full status: portwright status --open", out)
            code, out = run("status", "--text", "--lang", "ko", "--home", home, "--user-home", user)
            self.assertEqual(code, 0)
            self.assertIn("절차 1", out)
            self.assertIn("오래된 노트 1", out)
            self.assertIn("전체 현황: portwright status --open", out)
            self.assertFalse((Path(home) / "_local" / "status.html").exists())
        finally:
            shutil.rmtree(Path(home).parent)

    def test_drift_mirrors_doctor(self) -> None:
        tmp = tempfile.mkdtemp()
        home, user = Path(tmp) / "home", Path(tmp) / "user"
        home.mkdir()
        user.mkdir()
        (home / "portwright.json").write_text(
            json.dumps({"version": 1, "hosts": {"mini": {"clients": ["oh-my-pi"]}}}), encoding="utf-8")
        try:
            with mock.patch.dict(os.environ, {"PORTWRIGHT_HOST": "mini"}):
                code, out = run("status", "--json", "--home", str(home), "--user-home", str(user))
                self.assertEqual(code, 0)
                data = json.loads(out)
                host, rows = cli._drift(ClientManager(home, user), home, None)
                expected = [name for name, kind in rows if kind in ("missing", "undeclared")]
            self.assertEqual(data["drift"]["clients"], expected)
            self.assertEqual(data["drift"]["count"], len(expected))
            self.assertEqual(data["no_config"], False)
            self.assertEqual(data["host_undeclared"], False)
            self.assertEqual(data["host"], "mini")
        finally:
            shutil.rmtree(Path(tmp))

    def test_undeclared_host_counts_as_drift(self) -> None:
        tmp = tempfile.mkdtemp()
        home, user = Path(tmp) / "home", Path(tmp) / "user"
        home.mkdir()
        user.mkdir()
        (home / "portwright.json").write_text(
            json.dumps({"version": 1, "hosts": {"mini": {"clients": ["oh-my-pi"]}}}), encoding="utf-8")
        try:
            with mock.patch.dict(os.environ, {"PORTWRIGHT_HOST": "stranger"}):
                code, out = run("status", "--json", "--home", str(home), "--user-home", str(user))
                self.assertEqual(code, 0)
                data = json.loads(out)
            self.assertEqual(data["host_undeclared"], True)
            self.assertEqual(data["drift"]["count"], 1)
        finally:
            shutil.rmtree(Path(tmp))


class ContentHomeRelativeTest(unittest.TestCase):
    def test_relative_content_home_resolves_against_user_home_not_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / "content"
            real.mkdir()
            cfg = base / ".config" / "portwright"
            cfg.mkdir(parents=True)
            (cfg / "content-home").write_text("content\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"HOME": str(base), "USERPROFILE": str(base), "PORTWRIGHT_HOME": ""}):
                self.assertEqual(cli._root(None), real.resolve())
                other = base / "other"
                other.mkdir()
                cwd = os.getcwd()
                try:
                    os.chdir(other)
                    self.assertEqual(cli._root(None), real.resolve())
                finally:
                    os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
