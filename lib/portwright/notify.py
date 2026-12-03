"""`portwright notify`: push the plain-language report to a chat webhook (stdlib only).

Portwright does not schedule anything: `--print-schedule` only prints one crontab line.
Secrets come from environment variables named in `<home>/_local/notify.json`; the file
itself never holds a webhook URL or token. URLs, tokens and response bodies are never printed.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

from . import hub_sync
from .hub_contracts import screening_issues
from .memory import SECRET_PATTERNS

OPEN = hub_sync.urlopen
TIMEOUT = 15
SCHEMA_VERSION = 1
MAX_CHANNELS = 5
MAX_CONFIG_BYTES = 64 * 1024
CONFIG_RELATIVE = "_local/notify.json"
SCHEDULE_LINE = '0 9 * * 1 set -a; . "$HOME/.config/portwright/notify.env"; set +a; "$HOME/.local/bin/portwright" notify'
EXAMPLE_CONFIG = """{"schema_version": 1, "channels": [
  {"type": "discord", "url_env": "PORTWRIGHT_DISCORD_WEBHOOK"},
  {"type": "slack", "url_env": "PORTWRIGHT_SLACK_WEBHOOK"},
  {"type": "telegram", "token_env": "PORTWRIGHT_TELEGRAM_TOKEN", "chat_id": "-1001234567890"}
]}"""

CHAT_ID = re.compile(r"^(?:-?[0-9]{1,20}|@[A-Za-z0-9_]{5,32})$")
TELEGRAM_TOKEN = re.compile(r"^[0-9]+:[A-Za-z0-9_-]+$")
URL_PREFIXES = {
    "discord": ("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/"),
    "slack": ("https://hooks.slack.com/services/",),
}
FIELDS = {
    "discord": {"type", "url_env"},
    "slack": {"type", "url_env"},
    "telegram": {"type", "token_env", "chat_id"},
}
OK_STATUSES = {"sent", "would_send", "skipped_empty"}


class NotifyConfigError(ValueError):
    """The notify config is missing or violates the schema."""


def config_path(home: Path) -> Path:
    return home / CONFIG_RELATIVE


def _env_name(value: object) -> bool:
    return isinstance(value, str) and hub_sync.ENV_NAME.fullmatch(value) is not None


def load_config(home: Path) -> list[dict]:
    path = config_path(home)
    try:
        if not path.is_file():
            raise NotifyConfigError("notify config not found")
        raw = path.read_bytes()
    except OSError:
        raise NotifyConfigError("notify config unreadable") from None
    if len(raw) > MAX_CONFIG_BYTES:
        raise NotifyConfigError("notify config too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        raise NotifyConfigError("notify config is not valid JSON") from None
    if not isinstance(data, dict) or set(data) != {"schema_version", "channels"}:
        raise NotifyConfigError("notify config must have exactly schema_version and channels")
    version = data["schema_version"]
    if isinstance(version, bool) or version != SCHEMA_VERSION:
        raise NotifyConfigError("schema_version must be 1")
    channels = data["channels"]
    if not isinstance(channels, list) or not 1 <= len(channels) <= MAX_CHANNELS:
        raise NotifyConfigError(f"channels must be an array of 1 to {MAX_CHANNELS} entries")
    for index, channel in enumerate(channels):
        label = f"channels[{index}]"
        if not isinstance(channel, dict) or channel.get("type") not in FIELDS:
            raise NotifyConfigError(f"{label}.type must be discord, slack or telegram")
        if set(channel) != FIELDS[channel["type"]]:
            raise NotifyConfigError(f"{label} must have exactly: {', '.join(sorted(FIELDS[channel['type']]))}")
        for key in ("url_env", "token_env"):
            if key in channel and not _env_name(channel[key]):
                raise NotifyConfigError(f"{label}.{key} must be an environment variable name like PORTWRIGHT_X")
        if channel["type"] == "telegram" and not (isinstance(channel["chat_id"], str) and CHAT_ID.fullmatch(channel["chat_id"])):
            raise NotifyConfigError(f"{label}.chat_id must be a numeric id or @channelname")
    return channels


def build_text(home: Path, days: int, lang: str) -> tuple[str, int]:
    """The outbound report text (private lessons hidden) and how many tool uses it covers."""
    from . import report

    data = report.collect_report(home, days=days)
    return report.render_report_text(data, lang, show_private=False), data["tool_uses"]


def _target(channel: dict, text: str) -> tuple[str, dict] | None:
    """The allowlisted URL and JSON payload for one channel, or None when it must not be called."""
    kind = channel["type"]
    if kind == "telegram":
        token = os.environ.get(channel["token_env"], "")
        if not TELEGRAM_TOKEN.fullmatch(token):
            return None
        return (f"https://api.telegram.org/bot{token}/sendMessage",
                {"chat_id": channel["chat_id"], "text": text[:4096]})
    url = os.environ.get(channel["url_env"], "")
    if not url.startswith(URL_PREFIXES[kind]) or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return None
    if kind == "discord":
        return url, {"content": text[:2000], "allowed_mentions": {"parse": []}}
    return url, {"text": text[:4000]}


def _env_present(channel: dict) -> bool:
    return bool(os.environ.get(channel.get("url_env") or channel["token_env"]))


def _post(url: str, payload: dict) -> str:
    request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                      headers={"Content-Type": "application/json", "User-Agent": "portwright-notify/1"}, method="POST")
    try:
        with OPEN(request, timeout=TIMEOUT) as stream:
            code = getattr(stream, "status", None) or stream.getcode()
    except HTTPError as error:
        if error.fp is not None:
            error.close()  # an HTTPError holds the open response; never read its body
        return "failed"
    except Exception:
        return "failed"
    return "sent" if isinstance(code, int) and 200 <= code < 300 else "failed"


def send(home: Path, channels: list[dict], *, days: int, lang: str, dry_run: bool = False) -> tuple[list[dict], str | None]:
    """Per-channel statuses and, for a dry run that passed screening, the text to show."""
    text, tool_uses = build_text(home, days, lang)
    ids = [f"{channel['type']}#{index}" for index, channel in enumerate(channels)]
    if tool_uses == 0:
        return [{"channel": name, "status": "skipped_empty"} for name in ids], None
    if screening_issues(text, secrets=SECRET_PATTERNS, identifiers=hub_sync.IDENTIFIER_PATTERNS):
        status = "would_refuse" if dry_run else "refused"
        return [{"channel": name, "status": status} for name in ids], None
    if dry_run:
        return [{"channel": name, "status": "would_send"} for name in ids], text
    results = []
    for name, channel in zip(ids, channels):
        if not _env_present(channel):
            status = "env_missing"
        else:
            target = _target(channel, text)
            status = "failed" if target is None else _post(*target)
        results.append({"channel": name, "status": status})
    return results, None


def default_lang() -> str:
    return "ko" if os.environ.get("LANG", "").startswith("ko") else "en"


def run(home: Path, *, days: int, lang: str, dry_run: bool, as_json: bool, print_schedule: bool) -> int:
    if print_schedule:
        print(SCHEDULE_LINE)
        return 0
    try:
        channels = load_config(home)
    except NotifyConfigError as error:
        print(f"portwright: {error}\nCreate {config_path(home)} like this (webhook URLs and tokens stay in the "
              f"named environment variables, never in this file):\n{EXAMPLE_CONFIG}", file=sys.stderr)
        return 2
    results, text = send(home, channels, days=days, lang=lang, dry_run=dry_run)
    if text is not None:
        print(text, file=sys.stderr if as_json else sys.stdout)
    if as_json:
        print(json.dumps(results, ensure_ascii=False))
    else:
        for row in results:
            print(f"{row['channel']} {row['status']}")
    return 0 if all(row["status"] in OK_STATUSES for row in results) else 1
