"""Per-host Client declaration in the content home's ``portwright.json``."""
from __future__ import annotations

import json
import os
import re
import socket
from dataclasses import dataclass
from pathlib import Path

from .clients import CLIENTS


CONFIG_FILE = "portwright.json"
SUPPORTED_VERSION = 1
_HOST_KEY = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@dataclass(frozen=True)
class HostConfig:
    clients: tuple[str, ...]
    hostnames: tuple[str, ...] = ()


@dataclass(frozen=True)
class Config:
    version: int
    hosts: dict[str, HostConfig]


def _error(reason: str) -> ValueError:
    return ValueError(f"{CONFIG_FILE}: {reason}")


def _string_list(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise _error(f"{where} must be a list of non-empty strings")
    return tuple(value)


def load_config(home: Path) -> Config | None:
    path = Path(home) / CONFIG_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise _error(f"cannot read JSON ({error})") from error
    if not isinstance(data, dict):
        raise _error("top level must be an object")
    version = data.get("version")
    if isinstance(version, bool) or version != SUPPORTED_VERSION:
        raise _error(f"version must be {SUPPORTED_VERSION}, got {version!r}")
    raw_hosts = data.get("hosts")
    if not isinstance(raw_hosts, dict) or not raw_hosts:
        raise _error("hosts must be a non-empty object")
    hosts: dict[str, HostConfig] = {}
    claimed: dict[str, str] = {}
    for name, entry in raw_hosts.items():
        if not _HOST_KEY.match(name):
            raise _error(f"host key {name!r} must match [a-z0-9-] and start with a letter or digit")
        if not isinstance(entry, dict):
            raise _error(f"hosts.{name} must be an object")
        clients = _string_list(entry.get("clients"), f"hosts.{name}.clients")
        for client_id in clients:
            if client_id not in CLIENTS:
                raise _error(f"hosts.{name}.clients has unknown client {client_id!r}; choose one of: {', '.join(CLIENTS)}")
        hostnames = tuple(item.lower() for item in _string_list(entry.get("hostnames", []), f"hosts.{name}.hostnames"))
        for hostname in hostnames:
            if hostname in claimed and claimed[hostname] != name:
                raise _error(f"hostname {hostname!r} is listed under both {claimed[hostname]!r} and {name!r}")
            claimed[hostname] = name
        hosts[name] = HostConfig(clients=tuple(dict.fromkeys(clients)), hostnames=hostnames)
    return Config(version=SUPPORTED_VERSION, hosts=hosts)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "host"


def resolve_host(config: Config | None) -> str:
    override = os.environ.get("PORTWRIGHT_HOST", "").strip()
    if override:
        return _slug(override)
    short = socket.gethostname().split(".")[0].lower()
    if config is not None:
        for name, host in config.hosts.items():
            if short in host.hostnames:
                return name
    return _slug(short)
