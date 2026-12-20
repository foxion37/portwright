"""Exercise the public export as a new user outside the author's checkout."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests._v2 import write_profile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _launcher import cli_cmd, home_env, launcher_text  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]


class OutsideUserTest(unittest.TestCase):
    def test_project_modules_do_not_shadow_cli_imports_or_change_routing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            home = base / "home"
            project = base / "project"
            home.mkdir()
            project.mkdir()
            write_profile(home, "demo", project, github="demo-account", db=None)
            env = home_env({
                "PATH": os.path.dirname(sys.executable) + os.pathsep + os.defpath,
                "PYTHONDONTWRITEBYTECODE": "1",
            }, home)
            for name in ("inspect", "json", "portwright"):
                with self.subTest(module=name):
                    shadow = project / f"{name}.py"
                    shadow.write_text("raise RuntimeError('project module imported')\n")
                    try:
                        result = subprocess.run(
                            [*cli_cmd(), "preflight", "unconfigured-demo",
                             "--home", str(home), "--json"],
                            cwd=project, env=env, text=True, capture_output=True,
                        )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        decision = json.loads(result.stdout)
                        self.assertEqual(decision["state"], "derive-required")
                        self.assertEqual(decision["profile"]["id"], "demo")
                    finally:
                        shadow.unlink()

    def test_fresh_clone_installs_clients_and_derives_missing_procedure(self) -> None:
        exporter = ROOT / "scripts" / "export_public.py"
        if not exporter.is_file():
            self.skipTest("public export does not ship the exporter")

        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            home = base / "empty-home"
            home.mkdir()
            elsewhere = base / "elsewhere"
            elsewhere.mkdir()
            exported = base / "export"
            clone = base / "unrelated-checkout"
            env = home_env({
                "PATH": os.environ.get("PATH", os.defpath),
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
            }, home)
            outputs: list[str] = []

            def run(*args: str, cwd: Path = elsewhere) -> str:
                result = subprocess.run(args, cwd=cwd, env=env, text=True,
                                        capture_output=True, check=False)
                combined = result.stdout + result.stderr
                outputs.append(combined)
                self.assertEqual(result.returncode, 0, f"{args}: {combined}")
                return result.stdout

            run(sys.executable, str(exporter), "--code-only", "--out", str(exported))
            run("git", "init", "-q", str(exported))
            run("git", "add", "-A", cwd=exported)
            run("git", "-c", "user.name=Outside User", "-c", "user.email=outside@example.invalid",
                "commit", "-qm", "public export", cwd=exported)
            run("git", "clone", "-q", str(exported), str(clone))

            cli = cli_cmd(clone)
            for client in ("claude-code", "codex"):
                self.assertIn(f"[OK] {client}:", run(*cli, "client", "install", client))
                self.assertIn(f"[OK] {client}:", run(*cli, "client", "doctor", client))

            decision = json.loads(run(*cli, "preflight", "outside-user-unknown-service", "--json"))
            self.assertEqual(decision["freshness"]["action"], "derive-required")
            self.assertTrue(run(*cli, "check", cwd=clone).strip().splitlines()[-1].endswith(", 0 failed"))

            transcript = "".join(outputs)
            # The test's own temp dirs may sit under the user's home (Windows keeps TEMP there).
            for own in sorted({str(base), str(base.resolve())}, key=len, reverse=True):
                transcript = transcript.replace(own, "<tmp>")
            for author_path in (str(ROOT), str(ROOT.parents[1]), str(Path.home()),
                                "developer/tools/portwright"):
                with self.subTest(author_path=author_path):
                    self.assertNotIn(author_path, transcript)


if __name__ == "__main__":
    unittest.main()
