"""Run the unit tests on Windows the way they run on macOS and Linux.

The tests write their fixtures with Path.write_text and then compare bytes, digests or
exact text, all written for LF line ends. On Windows that call turns LF into CRLF, so here
it keeps LF, but only for calls made from test files: Portwright's own code is not patched.

    python -X utf8 tests/windows_run.py
"""
from __future__ import annotations

import pathlib
import sys
import unittest

TESTS = pathlib.Path(__file__).resolve().parent
_original = pathlib.Path.write_text


def _write_text(self, data, encoding=None, errors=None, newline=None):
    caller = pathlib.Path(sys._getframe(1).f_code.co_filename).resolve()
    if newline is None and caller.parent == TESTS:
        newline = ""
    if sys.version_info >= (3, 10):
        return _original(self, data, encoding=encoding, errors=errors, newline=newline)
    with self.open("w", encoding=encoding, errors=errors, newline=newline) as handle:
        return handle.write(data)


pathlib.Path.write_text = _write_text

if __name__ == "__main__":
    sys.path.insert(0, str(TESTS.parent))  # as `python -m unittest discover -s tests` from the root
    program = unittest.main(module=None, argv=["unittest", "discover", "-s", str(TESTS), *sys.argv[1:]],
                            exit=False)
    sys.exit(0 if program.result.wasSuccessful() else 1)
