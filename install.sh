#!/bin/sh
# Portwright one-line installer:
#   curl -fsSL https://raw.githubusercontent.com/foxion37/portwright/main/install.sh | sh
# Clones (or updates) Portwright, links ~/.local/bin/portwright, then runs `portwright setup`.
# Environment: PORTWRIGHT_DIR (install dir), PORTWRIGHT_REPO (git URL), PORTWRIGHT_REF (branch or tag).
# The whole body lives in main() and runs on the last line, so a truncated download runs nothing.
set -eu

main() {
  command -v git >/dev/null 2>&1 || { echo "git is required" >&2; exit 1; }
  WINDOWS=0
  case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*|CYGWIN*) WINDOWS=1 ;; esac
  PY=python3
  if [ "$WINDOWS" = 1 ]; then
    # Git Bash: python3 is often missing or the Microsoft Store stub.
    if command -v py >/dev/null 2>&1; then PY="py -3"; else PY=python; fi
  fi
  # shellcheck disable=SC2086 # PY may be "py -3"
  $PY -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1 \
    || { echo "Python 3.9+ is required" >&2; exit 1; }

  PW="${PORTWRIGHT_DIR:-$HOME/.local/share/portwright}"
  REPO="${PORTWRIGHT_REPO:-https://github.com/foxion37/portwright.git}"
  REF="${PORTWRIGHT_REF:-main}"

  if [ -f "$PW/bin/portwright" ]; then
    if [ "$REF" = "main" ]; then
      "$PW/bin/portwright" update --home "$PW"
    else
      git -C "$PW" fetch --tags
      git -C "$PW" checkout "$REF"
    fi
  elif [ ! -e "$PW" ] || { [ -d "$PW" ] && [ -z "$(ls -A "$PW")" ]; }; then
    git clone --branch "$REF" "$REPO" "$PW"
  else
    echo "$PW exists and is not a Portwright install; set PORTWRIGHT_DIR" >&2
    exit 1
  fi
  # Absolute, so the ~/.local/bin link resolves even when PORTWRIGHT_DIR was relative.
  PW=$(CDPATH='' cd -P -- "$PW" && pwd)

  L="$HOME/.local/bin/portwright"
  if [ "$WINDOWS" = 1 ]; then
    # Git Bash copies instead of linking, and a copy cannot find lib/, so write a small
    # forwarding script (re-written on every install so it follows PORTWRIGHT_DIR).
    mkdir -p "$HOME/.local/bin"
    if [ ! -e "$L" ] || grep -q 'portwright-forwarder' "$L" 2>/dev/null; then
      printf '#!/bin/sh\n# portwright-forwarder\nexec "%s/bin/portwright" "$@"\n' "$PW" > "$L"
      chmod +x "$L"
    else
      echo "$L already exists; left unchanged"
    fi
  elif [ ! -e "$L" ] && [ ! -L "$L" ]; then
    mkdir -p "$HOME/.local/bin"
    ln -sf "$PW/bin/portwright" "$L"
  elif [ -L "$L" ] && [ "$(readlink "$L")" = "$PW/bin/portwright" ]; then
    ln -sf "$PW/bin/portwright" "$L"
  else
    echo "$L already exists (points elsewhere); left unchanged"
  fi

  status=0
  "$PW/bin/portwright" setup --yes </dev/null || status=$?

  # shellcheck disable=SC2016 # the PATH hint is literal text for the user to paste
  case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo 'Add to your shell profile: export PATH="$HOME/.local/bin:$PATH"' ;;
  esac
  exit "$status"
}

main "$@"
