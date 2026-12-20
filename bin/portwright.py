"""Portwright launcher for any Python, used on Windows: python -I -X utf8 bin/portwright.py <args>.

`-I` keeps the current directory and user site-packages off the import path, so a project's own
modules cannot shadow Portwright's; this file then adds only the checkout's lib/ directory."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from portwright.cli import main  # noqa: E402

raise SystemExit(main())
