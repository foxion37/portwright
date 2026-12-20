"""How tests start the CLI: the shell launcher on POSIX, Python on the launcher script on Windows."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from portwright.compat import IS_WINDOWS, launcher_text  # noqa: E402,F401


def cli_cmd(root: Path = ROOT) -> list[str]:
    """argv prefix that runs the `portwright` command of the checkout at `root`."""
    if IS_WINDOWS:
        # What bin/portwright.cmd runs; a .cmd file cannot be started without a shell.
        return [sys.executable, "-I", "-X", "utf8", str(Path(root) / "bin" / "portwright.py")]
    return [str(Path(root) / "bin" / "portwright")]


def home_env(env: dict[str, str], home: object) -> dict[str, str]:
    """Point HOME (and on Windows USERPROFILE, which Python reads instead) at `home`.

    Windows also needs SYSTEMROOT and a temp dir in a scrubbed environment, or Python cannot
    start sockets or random numbers; those are copied from this process when missing."""
    env["HOME"] = str(home)
    if IS_WINDOWS:
        import os

        env["USERPROFILE"] = str(home)
        for name in ("SYSTEMROOT", "SystemRoot", "COMSPEC", "PATHEXT", "TEMP", "TMP", "WINDIR"):
            if name not in env and name in os.environ:
                env[name] = os.environ[name]
    return env
