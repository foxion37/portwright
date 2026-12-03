# Adapter — Gemini CLI

Gemini CLI reads `~/.gemini/GEMINI.md` as its always-read instruction file and
starts the MCP servers listed under `mcpServers` in `~/.gemini/settings.json`.

`$PW` is the absolute path of your clone, as set in the [install guide](../README.md) (`PW=...`); always quote it, e.g. `"$PW/bin/portwright"`. The installed text records that path, so re-run install after moving the clone. This adapter installs the managed block and registers the two Portwright MCP servers (`portwright`, `portwright-skills`); it does not launch the Client.

## Install

```sh
"$PW/bin/portwright" client install gemini-cli
```

The Client adapter installs or updates the canonical managed block exactly once:

```text
<!-- portwright:start (managed block — safe to remove between these markers) -->
<!-- portwright:end -->
```

It also adds the two `command`/`args` entries to `mcpServers` in `~/.gemini/settings.json`. Other keys and servers are preserved and a backup is written first. If the file is not valid JSON, install stops without changing anything.

## Verify

```sh
"$PW/bin/portwright" client doctor gemini-cli
```

The output shows `managed-blocks=1` and `mcp=ok`.

## Remove

```sh
"$PW/bin/portwright" client remove gemini-cli
```

Text outside the managed block and every other `mcpServers` entry is preserved.
