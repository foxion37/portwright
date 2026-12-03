# Adapter — Grok Build

Grok Build (the `grok` CLI) injects `~/.grok/AGENTS.md` as global rules into every
session and starts the servers under `[mcp_servers.<name>]` in `~/.grok/config.toml`
(`command` string, `args` array). Both are documented in the Grok Build user guide:
[Getting Started, Project Rules](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/01-getting-started.md#project-rules-agentsmd)
and [Configuration, MCP servers](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/05-configuration.md#mcp-servers).

`$PW` is the absolute path of your clone, as set in the [install guide](../README.md) (`PW=...`); always quote it, e.g. `"$PW/bin/portwright"`. The installed text records that path, so re-run install after moving the clone. This adapter does not launch the Client.

## Install

```sh
"$PW/bin/portwright" client install grok
```

The managed block is bounded by these markers:

```text
<!-- portwright:start (managed block — safe to remove between these markers) -->
<!-- portwright:end -->
```

The two MCP servers are written between `# portwright:mcp:start` and `# portwright:mcp:end` in `~/.grok/config.toml`, in the same form Codex uses. A backup is written first and everything outside the region is preserved. If `portwright` or `portwright-skills` is already defined outside that region with other values, install refuses and changes nothing.

## Verify

```sh
"$PW/bin/portwright" client doctor grok
grok inspect
```

`client doctor` shows `managed-blocks=1` and `mcp=ok`; `grok inspect` lists the rules files Grok found.

## Remove

```sh
"$PW/bin/portwright" client remove grok
```

Text outside the managed block and the MCP region is preserved.
