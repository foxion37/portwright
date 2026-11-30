"""`portwright status` renders one inert, self-contained HTML page."""
from __future__ import annotations

import contextlib
import io
import json
import re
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

HEADINGS = ["요약", "호스트·Client 연결", "최근 세션", "많이 쓴 서비스", "신선도 주의", "최근 학습 근거"]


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
    def render(self, with_config: bool) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            home, user = Path(tmp) / "home", Path(tmp) / "user"
            home.mkdir()
            user.mkdir()
            seed(home)
            if with_config:
                (home / "portwright.json").write_text(json.dumps({"version": 1, "hosts": {"mini": {"clients": ["oh-my-pi"]}}}), encoding="utf-8")
            code, out = run("status", "--home", str(home), "--user-home", str(user))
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
        self.assertIn("unknown 2회 반복", html)
        self.assertIsNone(re.search(r"(?:src|href)=|url\(|@import|https?://", html))

    def test_missing_config_renders_hint(self) -> None:
        html = self.render(False)
        self.assertIn("portwright.json 이 없습니다", html)
        for heading in HEADINGS:
            self.assertIn(f"<h2>{heading}</h2>", html)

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


if __name__ == "__main__":
    unittest.main()
