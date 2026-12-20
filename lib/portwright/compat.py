"""Small platform helpers so the same code runs on macOS, Linux and native Windows."""
from __future__ import annotations

import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"


def launcher(package_root: Path) -> Path:
    """The command a user or Client runs: `bin/portwright` (POSIX shell) or `bin/portwright.cmd` (Windows)."""
    return package_root / "bin" / ("portwright.cmd" if IS_WINDOWS else "portwright")


def launcher_text(package_root: Path) -> str:
    """The launcher path as text for commands shown to people and agents.

    On Windows it uses forward slashes, which cmd, PowerShell and Git Bash all accept and
    which need no quoting unless the path holds a space."""
    path = launcher(package_root)
    return path.as_posix() if IS_WINDOWS else str(path)


def quote(value: str) -> str:
    """Quote one argument for the user's shell: POSIX quoting, or Windows command-line quoting."""
    if IS_WINDOWS:
        return subprocess.list2cmdline([value])
    return shlex.quote(value)


def shown_command(package_root: Path) -> str:
    """The launcher, quoted for display in a `Next:` line or a managed block."""
    return quote(launcher_text(package_root))


def is_dir_link(path: Path) -> bool:
    """A symlink, or on Windows also a directory junction (what `make_dir_link` falls back to)."""
    if path.is_symlink():
        return True
    if not IS_WINDOWS:
        return False
    try:
        tag = getattr(os.lstat(path), "st_reparse_tag", 0)
    except OSError:
        return False
    return tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def make_dir_link(source: Path, destination: Path) -> None:
    """Point `destination` at the directory `source`.

    Windows only allows symlinks with Developer Mode or admin rights, so there a directory
    junction is made instead when the symlink is refused; junctions need no special rights."""
    try:
        destination.symlink_to(source, target_is_directory=True)
    except OSError:
        if not IS_WINDOWS:
            raise
        import _winapi  # type: ignore[import-not-found]

        _winapi.CreateJunction(str(source.resolve()), str(destination))


def remove_dir_link(path: Path) -> None:
    """Remove a link made by `make_dir_link` without touching what it points at."""
    try:
        os.unlink(path)
    except (IsADirectoryError, PermissionError):
        if not IS_WINDOWS:
            raise
        os.rmdir(path)


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line ends on every platform (notes and records are shared via git)."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
