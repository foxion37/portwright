"""portwright.json host declaration, `sync`, and the quiet drift doctor."""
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

from portwright import cli  # noqa: E402
from portwright.config import CONFIG_FILE, load_config, resolve_host  # noqa: E402


CONFIG = {
    "version": 1,
    "hosts": {
        "mini": {"clients": ["oh-my-pi", "claude-code"], "hostnames": ["studio-mini"]},
        "laptop": {"clients": ["oh-my-pi"], "hostnames": ["studio-laptop"]},
    },
}


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue() + err.getvalue()


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "content"
        self.home.mkdir()
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PORTWRIGHT_HOST", None)

    def write(self, data: object) -> None:
        text = data if isinstance(data, str) else json.dumps(data)
        (self.home / CONFIG_FILE).write_text(text, encoding="utf-8")


class ConfigTest(Base):
    def test_missing_config_is_none(self) -> None:
        self.assertIsNone(load_config(self.home))

    def test_loads_declaration(self) -> None:
        self.write(CONFIG)
        config = load_config(self.home)
        self.assertEqual(config.hosts["mini"].clients, ("oh-my-pi", "claude-code"))
        self.assertEqual(config.hosts["mini"].hostnames, ("studio-mini",))

    def test_malformed_and_unknown_client_errors(self) -> None:
        cases = {
            "{not json": "portwright.json: cannot read JSON",
            json.dumps({"version": 2, "hosts": {"a": {"clients": []}}}): "version must be 1",
            json.dumps({"version": 1, "hosts": {}}): "hosts must be a non-empty object",
            json.dumps({"version": 1, "hosts": {"a": {"clients": "codex"}}}): "hosts.a.clients must be a list",
            json.dumps({"version": 1, "hosts": {"a": {"clients": ["nope"]}}}): "unknown client 'nope'",
        }
        for text, expected in cases.items():
            with self.subTest(expected=expected):
                self.write(text)
                with self.assertRaises(ValueError) as caught:
                    load_config(self.home)
                self.assertTrue(str(caught.exception).startswith("portwright.json: "))
                self.assertIn(expected, str(caught.exception))

    def test_host_resolution_precedence(self) -> None:
        self.write(CONFIG)
        config = load_config(self.home)
        with mock.patch("socket.gethostname", return_value="Studio-Mini.local"):
            self.assertEqual(resolve_host(config), "mini")
            self.assertEqual(resolve_host(None), "studio-mini")
            with mock.patch.dict(os.environ, {"PORTWRIGHT_HOST": "Laptop"}):
                self.assertEqual(resolve_host(config), "laptop")
        with mock.patch("socket.gethostname", return_value="Strange_Box.lan"):
            self.assertEqual(resolve_host(config), "strange-box")


class SyncTest(Base):
    def setUp(self) -> None:
        super().setUp()
        self.user = Path(self.tmp.name) / "user"
        self.user.mkdir()
        os.environ["PORTWRIGHT_HOST"] = "mini"
        self.args = ("--home", str(self.home), "--user-home", str(self.user))

    def test_client_sync_is_removed(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            cli.main(["client", "sync"])
        self.assertEqual(caught.exception.code, 2)

    def test_sync_installs_only_missing_declared_clients(self) -> None:
        self.write(CONFIG)
        code, _ = run("client", "install", "oh-my-pi", *self.args)
        self.assertEqual(code, 0)
        code, text = run("sync", "--json", *self.args)
        self.assertEqual(code, 0, text)
        rows = {row["client"]: row["status"] for row in json.loads(text)["clients"]}
        self.assertEqual(rows, {"oh-my-pi": "already-ok", "claude-code": "installed"})
        self.assertTrue((self.user / ".claude" / "settings.json").is_file())
        self.assertFalse((self.user / ".codex").exists())
        self.assertEqual(run("sync", "--json", *self.args)[0], 0)

    def test_sync_dry_run_changes_nothing(self) -> None:
        self.write(CONFIG)
        code, text = run("sync", "--dry-run", *self.args)
        self.assertEqual(code, 0, text)
        self.assertIn("[WOULD-INSTALL] claude-code", text)
        self.assertFalse((self.user / ".claude").exists())
        self.assertFalse((self.user / ".omp").exists())

    def test_sync_without_config_or_host_fails_with_hint(self) -> None:
        code, text = run("sync", *self.args)
        self.assertEqual(code, 1)
        self.assertIn("install/portwright.example.json", text)
        self.write(CONFIG)
        os.environ["PORTWRIGHT_HOST"] = "stranger"
        code, text = run("sync", *self.args)
        self.assertEqual(code, 1)
        self.assertIn("'stranger'", text)
        self.assertIn("PORTWRIGHT_HOST", text)
        self.assertIn("hostnames", text)

    def test_quiet_doctor_is_silent_when_aligned_and_one_line_on_drift(self) -> None:
        code, text = run("client", "doctor", "--quiet", *self.args)
        self.assertEqual((code, text), (0, ""))  # no config: nothing to compare
        self.write(CONFIG)
        code, text = run("client", "doctor", "--quiet", *self.args)
        self.assertEqual(code, 0)
        self.assertEqual(
            text, "[portwright] connections out of sync: claude-code missing, oh-my-pi missing (portwright sync)\n"
        )
        self.assertEqual(run("sync", *self.args)[0], 0)
        self.assertEqual(run("client", "doctor", "--quiet", *self.args), (0, ""))
        run("client", "install", "codex", *self.args)
        code, text = run("client", "doctor", "--quiet", *self.args)
        self.assertEqual(code, 0)
        self.assertEqual(text, "[portwright] connections out of sync: codex undeclared (portwright sync)\n")
        self.assertEqual(run("client", "doctor", *self.args)[0], 1)

    def test_doctor_without_config_keeps_output_and_adds_hint(self) -> None:
        code, text = run("client", "doctor", "oh-my-pi", *self.args)
        self.assertEqual(code, 1)
        self.assertIn("[NOT-INSTALLED] oh-my-pi:", text)
        self.assertIn("[HINT] portwright.json not found", text)

    def test_sync_writes_the_content_home_pointer(self) -> None:
        self.write(CONFIG)
        code, text = run("sync", *self.args)
        self.assertEqual(code, 0, text)
        pointer = self.user / ".config" / "portwright" / "content-home"
        self.assertEqual(pointer.read_text(encoding="utf-8"), str(self.home.resolve()) + "\n")
        self.assertIn("content-home:", text)
        code, text = run("sync", *self.args)
        self.assertNotIn("content-home:", text)  # unchanged pointer is silent

    def test_sync_dry_run_writes_no_pointer(self) -> None:
        self.write(CONFIG)
        code, _ = run("sync", "--dry-run", *self.args)
        self.assertEqual(code, 0)
        self.assertFalse((self.user / ".config").exists())


if __name__ == "__main__":
    unittest.main()
