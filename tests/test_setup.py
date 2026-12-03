"""`portwright setup`: agent detection, portwright.json merge, hub config, and the no-side-effect guarantees."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from portwright import cli, hub_sync  # noqa: E402
from portwright.config import CONFIG_FILE, load_config  # noqa: E402
from portwright.setup import DETECT, NO_AGENT  # noqa: E402

HOST = "testhost"
HUB_CONFIG = Path("_local/hub/config.json")


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class SetupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / "content"
        self.user = base / "user"
        self.home.mkdir()
        self.user.mkdir()
        env = mock.patch.dict(os.environ, {"PORTWRIGHT_HOST": HOST})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PORTWRIGHT_HOME", None)

    def setup(self, *extra: str) -> tuple[int, dict]:
        code, out, _ = run("setup", "--yes", "--json", "--home", str(self.home), "--user-home", str(self.user), *extra)
        return code, (json.loads(out) if out.strip() else {})

    def declared(self) -> list[str]:
        return list(load_config(self.home).hosts[HOST].clients)

    def test_detects_only_existing_directories_and_wires_them(self) -> None:
        (self.user / ".claude").mkdir()
        (self.user / ".gemini").mkdir()
        code, result = self.setup()
        self.assertEqual(code, 0)
        self.assertEqual(result["host"], HOST)
        self.assertEqual(result["detected"], ["claude-code", "gemini-cli"])
        self.assertEqual(result["added"], ["claude-code", "gemini-cli"])
        self.assertEqual(self.declared(), ["claude-code", "gemini-cli"])
        self.assertEqual([row["id"] for row in result["clients"]], ["claude-code", "gemini-cli"])
        self.assertTrue(all(row["state"] == "ok" for row in result["clients"]), result["clients"])
        self.assertTrue((self.user / ".gemini" / "GEMINI.md").is_file())

    def test_rerun_adds_nothing_and_new_agent_is_appended(self) -> None:
        (self.user / ".claude").mkdir()
        (self.user / ".gemini").mkdir()
        self.setup()
        before = (self.home / CONFIG_FILE).read_bytes()
        code, result = self.setup()
        self.assertEqual((code, result["added"]), (0, []))
        self.assertEqual((self.home / CONFIG_FILE).read_bytes(), before)
        (self.user / ".codex").mkdir()
        code, result = self.setup()
        self.assertEqual((code, result["added"]), (0, ["codex"]))
        self.assertEqual(self.declared(), ["claude-code", "gemini-cli", "codex"])

    def test_merge_keeps_existing_entries_other_hosts_and_unknown_keys(self) -> None:
        (self.user / ".claude").mkdir()
        (self.user / ".gemini").mkdir()
        original = {"version": 1, "note": "keep", "hosts": {
            "other": {"clients": ["codex"], "hostnames": ["elsewhere"]},
            HOST: {"clients": ["gemini-cli", "hermes"], "hostnames": ["box"]},
        }}
        (self.home / CONFIG_FILE).write_text(json.dumps(original), encoding="utf-8")
        code, result = self.setup()
        self.assertEqual(code, 0)
        self.assertEqual(result["added"], ["claude-code"])
        saved = json.loads((self.home / CONFIG_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["note"], "keep")
        self.assertEqual(saved["hosts"]["other"], original["hosts"]["other"])
        self.assertEqual(saved["hosts"][HOST], {"clients": ["gemini-cli", "hermes", "claude-code"], "hostnames": ["box"]})

    def test_new_host_entry_is_added_to_existing_file(self) -> None:
        (self.user / ".claude").mkdir()
        original = {"version": 1, "hosts": {"other": {"clients": ["codex"], "hostnames": ["elsewhere"]}}}
        (self.home / CONFIG_FILE).write_text(json.dumps(original), encoding="utf-8")
        code, result = self.setup()
        self.assertEqual((code, result["added"]), (0, ["claude-code"]))
        saved = json.loads((self.home / CONFIG_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["hosts"]["other"], original["hosts"]["other"])
        self.assertEqual(saved["hosts"][HOST]["clients"], ["claude-code"])

    def test_creates_no_ledger_rows(self) -> None:
        (self.user / ".claude").mkdir()
        self.setup()
        self.assertFalse((self.home / "_sessions").exists())
        self.assertEqual(list(self.home.rglob("ledger.jsonl")), [])

    def test_no_agent_found_exits_1_and_writes_nothing(self) -> None:
        code, out, err = run("setup", "--yes", "--home", str(self.home), "--user-home", str(self.user))
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err.strip(), NO_AGENT)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(list(self.user.iterdir()), [])

    def test_editors_are_never_detected(self) -> None:
        for name in (".vscode", ".cursor", ".copilot"):
            (self.user / name).mkdir()
        code, _, _ = run("setup", "--yes", "--home", str(self.home), "--user-home", str(self.user))
        self.assertEqual(code, 1)
        self.assertNotIn("vscode", [client_id for client_id, _ in DETECT])
        self.assertNotIn("cursor", [client_id for client_id, _ in DETECT])

    def test_hub_config_created_without_token_and_never_overwritten(self) -> None:
        (self.user / ".claude").mkdir()
        code, result = self.setup()
        self.assertEqual((code, result["hub"]), (0, "configured"))
        self.assertEqual(json.loads((self.home / HUB_CONFIG).read_text(encoding="utf-8")), {
            "schema_version": 1, "active": "public",
            "hubs": {"public": {"url": hub_sync.PUBLIC_HUB_URL, "include_trial": False}},
        })
        (self.home / HUB_CONFIG).write_text('{"mine": true}', encoding="utf-8")
        code, result = self.setup()
        self.assertEqual((code, result["hub"]), (0, "kept"))
        self.assertEqual((self.home / HUB_CONFIG).read_text(encoding="utf-8"), '{"mine": true}')
        code, result = self.setup("--no-hub")
        self.assertEqual((code, result["hub"]), (0, "skipped"))
        self.assertEqual((self.home / HUB_CONFIG).read_text(encoding="utf-8"), '{"mine": true}')

    def test_no_hub_on_fresh_setup_creates_no_hub_config(self) -> None:
        (self.user / ".claude").mkdir()
        code, result = self.setup("--no-hub")
        self.assertEqual((code, result["hub"]), (0, "skipped"))
        self.assertFalse((self.home / "_local").exists())

    def test_invalid_config_exits_1_and_changes_nothing(self) -> None:
        (self.user / ".claude").mkdir()
        (self.home / CONFIG_FILE).write_text('{"version": 2, "hosts": {}}', encoding="utf-8")
        code, out, err = run("setup", "--yes", "--home", str(self.home), "--user-home", str(self.user))
        self.assertEqual((code, out), (1, ""))
        self.assertIn(CONFIG_FILE, err)
        self.assertEqual((self.home / CONFIG_FILE).read_text(encoding="utf-8"), '{"version": 2, "hosts": {}}')
        self.assertFalse((self.home / "_local").exists())
        self.assertFalse((self.user / ".claude" / "settings.json").exists())

    def test_text_output_notice_and_next_steps(self) -> None:
        (self.user / ".claude").mkdir()
        code, out, _ = run("setup", "--yes", "--home", str(self.home), "--user-home", str(self.user))
        self.assertEqual(code, 0)
        self.assertIn("Shared lessons: on. When a tool fails", out)
        self.assertIn(f"delete {self.home.resolve() / HUB_CONFIG} (pass --no-hub on fresh setup).", out)
        self.assertIn("report --open", out)
        self.assertIn("DeepSeek: use OpenCode or Claude Code (see install/adapters/deepseek.md)", out)

    def test_interactive_decline_writes_nothing_and_accept_proceeds(self) -> None:
        (self.user / ".claude").mkdir()
        argv = ["setup", "--home", str(self.home), "--user-home", str(self.user)]
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", return_value="n"):
            code, _, _ = run(*argv)
        self.assertEqual(code, 0)
        self.assertEqual(list(self.home.iterdir()), [])
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", return_value=""):
            code, _, _ = run(*argv)
        self.assertEqual(code, 0)
        self.assertEqual(self.declared(), ["claude-code"])

    def test_non_tty_stdin_never_prompts(self) -> None:
        (self.user / ".claude").mkdir()
        with mock.patch("sys.stdin.isatty", return_value=False), \
                mock.patch("builtins.input", side_effect=AssertionError("prompted")):
            code, _, _ = run("setup", "--home", str(self.home), "--user-home", str(self.user))
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
