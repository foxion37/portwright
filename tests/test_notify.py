"""`portwright notify`: schema, allowlisted URLs, payloads, statuses and exit codes."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from portwright import cli, notify  # noqa: E402

DISCORD = "https://discord.com/api/webhooks/123/abc"
SLACK = "https://hooks.slack.com/services/T000/B000/xyz"
TOKEN = "123456:ABC-def_ghi"
TEXT = "지난 7일 동안 에이전트가 도구를 쓰기 전에 Portwright 노트를 3번 확인했습니다."
SECRET_TEXT = "leaked ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
CONFIG = {"schema_version": 1, "channels": [
    {"type": "discord", "url_env": "PW_DISCORD"},
    {"type": "slack", "url_env": "PW_SLACK"},
    {"type": "telegram", "token_env": "PW_TG", "chat_id": "-1001234567890"},
]}
ENV = {"PW_DISCORD": DISCORD, "PW_SLACK": SLACK, "PW_TG": TOKEN}


class FakeResponse:
    def __init__(self, status: int = 204) -> None:
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpen:
    def __init__(self, status: int = 204, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, dict, float, dict]] = []
        self.status = status
        self.error = error

    def __call__(self, request, *, timeout=20):
        self.calls.append((request.full_url, json.loads(request.data.decode("utf-8")), timeout, dict(request.header_items())))
        if self.error:
            raise self.error
        return FakeResponse(self.status)


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["notify", *argv])
    return code, out.getvalue(), err.getvalue()


class NotifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        (self.home / "_local").mkdir()
        self.write_config(CONFIG)
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        self.fake = FakeOpen()
        for patcher in (mock.patch.object(notify, "OPEN", self.fake),
                        mock.patch.object(notify, "build_text", lambda home, days, lang: (TEXT, 3))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_config(self, data) -> None:
        text = data if isinstance(data, str) else json.dumps(data)
        (self.home / "_local" / "notify.json").write_text(text, encoding="utf-8")

    def test_payloads_and_urls_per_channel(self) -> None:
        code, out, _ = run("--home", str(self.home))
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["discord#0 sent", "slack#1 sent", "telegram#2 sent"])
        (u1, p1, t1, h1), (u2, p2, _, _), (u3, p3, _, _) = self.fake.calls
        self.assertEqual((u1, p1), (DISCORD, {"content": TEXT, "allowed_mentions": {"parse": []}}))
        self.assertEqual((u2, p2), (SLACK, {"text": TEXT}))
        self.assertEqual((u3, p3), (f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                                   {"chat_id": "-1001234567890", "text": TEXT}))
        self.assertEqual(t1, 15)
        self.assertEqual(h1["Content-type"], "application/json")
        for secret in (DISCORD, SLACK, TOKEN):
            self.assertNotIn(secret, out)

    def test_payload_truncation(self) -> None:
        long_text = "가" * 5000
        with mock.patch.object(notify, "build_text", lambda home, days, lang: (long_text, 1)):
            run("--home", str(self.home))
        lengths = [len(next(v for k, v in payload.items() if k in ("content", "text"))) for _, payload, _, _ in self.fake.calls]
        self.assertEqual(lengths, [2000, 4000, 4096])

    def test_url_outside_allowlist_makes_no_call(self) -> None:
        bad = {"PW_DISCORD": "https://discord.com.evil.test/api/webhooks/1/a", "PW_SLACK": "http://hooks.slack.com/services/x",
               "PW_TG": "not a token"}
        with mock.patch.dict(os.environ, bad):
            code, out, err = run("--home", str(self.home), "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out), [{"channel": "discord#0", "status": "failed"}, {"channel": "slack#1", "status": "failed"},
                                           {"channel": "telegram#2", "status": "failed"}])
        self.assertEqual(self.fake.calls, [])
        self.assertNotIn("evil", out + err)

    def test_discordapp_domain_is_allowed(self) -> None:
        self.write_config({"schema_version": 1, "channels": [{"type": "discord", "url_env": "PW_DISCORD"}]})
        with mock.patch.dict(os.environ, {"PW_DISCORD": "https://discordapp.com/api/webhooks/1/a"}):
            self.assertEqual(run("--home", str(self.home))[0], 0)
        self.assertEqual(len(self.fake.calls), 1)

    def test_env_missing(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("PW_SLACK")
            os.environ["PW_TG"] = ""
            code, out, _ = run("--home", str(self.home))
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines(), ["discord#0 sent", "slack#1 env_missing", "telegram#2 env_missing"])
        self.assertEqual(len(self.fake.calls), 1)

    def test_http_failures_are_failed_without_leaking(self) -> None:
        for fake in (FakeOpen(status=500), FakeOpen(error=HTTPError(DISCORD, 400, "bad", {}, None)),
                     FakeOpen(error=OSError("boom " + DISCORD))):
            with self.subTest(fake=fake.status, error=bool(fake.error)):
                with mock.patch.object(notify, "OPEN", fake):
                    code, out, err = run("--home", str(self.home))
                self.assertEqual(code, 1)
                self.assertEqual(set(line.split()[1] for line in out.splitlines()), {"failed"})
                self.assertNotIn(DISCORD, out + err)

    def test_screening_refusal_prints_and_sends_nothing(self) -> None:
        with mock.patch.object(notify, "build_text", lambda home, days, lang: (SECRET_TEXT, 2)):
            code, out, err = run("--home", str(self.home))
            self.assertEqual((code, out.split()), (1, ["discord#0", "refused", "slack#1", "refused", "telegram#2", "refused"]))
            code, out, err = run("--home", str(self.home), "--dry-run")
            self.assertEqual(code, 1)
            self.assertEqual(out.split()[1::2], ["would_refuse"] * 3)
        self.assertNotIn("ghp_", out + err)
        self.assertEqual(self.fake.calls, [])

    def test_empty_report_is_skipped_with_exit_zero(self) -> None:
        with mock.patch.object(notify, "build_text", lambda home, days, lang: ("아직 기록이 없습니다.", 0)):
            code, out, _ = run("--home", str(self.home))
        self.assertEqual((code, out.split()), (0, ["discord#0", "skipped_empty", "slack#1", "skipped_empty",
                                                  "telegram#2", "skipped_empty"]))
        self.assertEqual(self.fake.calls, [])

    def test_dry_run_prints_body_first_and_sends_nothing(self) -> None:
        code, out, _ = run("--home", str(self.home), "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [TEXT, "discord#0 would_send", "slack#1 would_send", "telegram#2 would_send"])
        self.assertEqual(self.fake.calls, [])

    def test_dry_run_json_keeps_stdout_pure(self) -> None:
        code, out, err = run("--home", str(self.home), "--dry-run", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([row["status"] for row in json.loads(out)], ["would_send"] * 3)
        self.assertIn(TEXT, err)

    def test_missing_config_exits_two_with_guidance(self) -> None:
        (self.home / "_local" / "notify.json").unlink()
        code, out, err = run("--home", str(self.home))
        self.assertEqual((code, out), (2, ""))
        self.assertIn(str(self.home / "_local" / "notify.json"), err)
        self.assertIn('"schema_version": 1', err)
        self.assertIn("PORTWRIGHT_DISCORD_WEBHOOK", err)

    def test_schema_violations_exit_two(self) -> None:
        bad = [
            "{not json",
            [],
            {"schema_version": 2, "channels": CONFIG["channels"]},
            {"schema_version": True, "channels": CONFIG["channels"]},
            {"schema_version": 1, "channels": []},
            {"schema_version": 1, "channels": [CONFIG["channels"][0]] * 6},
            {"schema_version": 1, "channels": [{"type": "irc", "url_env": "X"}]},
            {"schema_version": 1, "channels": [{"type": "discord", "url_env": "lower"}]},
            {"schema_version": 1, "channels": [{"type": "discord", "url_env": "OK", "url": DISCORD}]},
            {"schema_version": 1, "channels": [{"type": "telegram", "token_env": "T", "chat_id": "abc"}]},
            {"schema_version": 1, "channels": [{"type": "telegram", "token_env": "T", "chat_id": "@abc"}]},
            {"schema_version": 1, "channels": [{"type": "telegram", "token_env": "T", "chat_id": 12}]},
            {"schema_version": 1, "channels": CONFIG["channels"], "extra": 1},
        ]
        for data in bad:
            with self.subTest(data=data):
                self.write_config(data)
                code, out, err = run("--home", str(self.home))
                self.assertEqual((code, out), (2, ""))
                self.assertIn("notify.json", err)
        self.assertEqual(self.fake.calls, [])

    def test_valid_chat_id_forms(self) -> None:
        for chat_id in ("12345", "-100123", "@my_channel"):
            self.write_config({"schema_version": 1, "channels": [{"type": "telegram", "token_env": "PW_TG", "chat_id": chat_id}]})
            self.assertEqual(run("--home", str(self.home))[0], 0)
        self.assertEqual([c[1]["chat_id"] for c in self.fake.calls], ["12345", "-100123", "@my_channel"])

    def test_print_schedule_exact_line_without_config(self) -> None:
        (self.home / "_local" / "notify.json").unlink()
        code, out, err = run("--home", str(self.home), "--print-schedule")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, '0 9 * * 1 set -a; . "$HOME/.config/portwright/notify.env"; set +a; "$HOME/.local/bin/portwright" notify\n')

    def test_days_and_lang_are_passed_to_the_report(self) -> None:
        seen = []

        def build(home, days, lang):
            seen.append((days, lang))
            return TEXT, 1

        with mock.patch.object(notify, "build_text", build):
            run("--home", str(self.home), "--days", "30", "--lang", "ko", "--dry-run")
            with mock.patch.dict(os.environ, {"LANG": "ko_KR.UTF-8"}):
                run("--home", str(self.home), "--dry-run")
            with mock.patch.dict(os.environ, {"LANG": "en_US.UTF-8"}):
                run("--home", str(self.home), "--dry-run")
        self.assertEqual(seen, [(30, "ko"), (7, "ko"), (7, "en")])
        for value in ("0", "91"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                cli.main(["notify", "--home", str(self.home), "--days", value])


@unittest.skipUnless((Path(__file__).resolve().parents[1] / "lib/portwright/report.py").exists(), "report module not present yet")
class RealReportTests(unittest.TestCase):
    def test_dry_run_with_real_report_and_private_lessons_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "_local").mkdir()
            (home / "_local" / "notify.json").write_text(json.dumps(CONFIG), encoding="utf-8")
            today = date.today().isoformat()
            directory = home / "_sessions" / today / "mini_claude-code_abc123"
            directory.mkdir(parents=True)
            (directory / "session.json").write_text(json.dumps({"id": "abc123", "host": "mini", "client": "claude-code"}), encoding="utf-8")
            (directory / "ledger.jsonl").write_text(json.dumps(
                {"date": today, "ts": today + "T00:00:00Z", "service": "github", "freshness": "unknown",
                 "state": "ok", "lessons": ["failures/_private/secret-project.md"]}) + "\n", encoding="utf-8")
            code, out, _ = run("--home", str(home), "--lang", "en", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("checked Portwright notes 1 time(s)", out)
        self.assertIn("private lesson", out)
        self.assertNotIn("secret-project", out)
        self.assertEqual(out.splitlines()[-3:], ["discord#0 would_send", "slack#1 would_send", "telegram#2 would_send"])

    def test_empty_home_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "_local").mkdir()
            (home / "_local" / "notify.json").write_text(json.dumps(CONFIG), encoding="utf-8")
            code, out, _ = run("--home", str(home))
        self.assertEqual((code, set(out.split()[1::2])), (0, {"skipped_empty"}))


if __name__ == "__main__":
    unittest.main()
