# Adapter — OpenCode

OpenCode loads `~/.config/opencode/AGENTS.md` in every session and reads MCP
servers from the top-level `mcp` object of `~/.config/opencode/opencode.json`.
The Portwright adapter adds one managed block to the rules file, registers the
two Portwright MCP servers, and preserves all other text and keys.

OpenCode documents these locations in its
[Rules guide](https://opencode.ai/docs/rules/#global) and
[MCP servers guide](https://opencode.ai/docs/mcp-servers/).

`$PW` is the absolute path of your clone, as set in the [install guide](../README.md) (`PW=...`); always quote it, e.g. `"$PW/bin/portwright"`. The installed text records that path, so re-run install after moving the clone. This adapter does not launch the Client.

## Install

```sh
"$PW/bin/portwright" client install opencode
```

The managed block is bounded by these markers:

```text
<!-- portwright:start (managed block — safe to remove between these markers) -->
<!-- portwright:end -->
```

MCP entries use OpenCode's local format:

```json
{"mcp": {"portwright": {"type": "local", "command": ["<exe>", "mcp", "--home", "<home>"], "enabled": true}}}
```

Install writes `opencode.json` only when it is absent, or is valid JSON whose root is an object and whose `mcp` is absent or an object. It never rewrites a file that has comments, a `mcp` of another type, or an `opencode.jsonc` next to it. In that case the result is `[ACTION-REQUIRED]` and the output lists the commands to run yourself:

```sh
opencode mcp add portwright --global -- "$PW/bin/portwright" mcp --home <home>
opencode mcp add portwright-skills --global -- "$PW/bin/portwright" skills serve --home <home>
```

## Verify

```sh
"$PW/bin/portwright" client doctor opencode
```

`mcp=ok` is also reported when the two entries live in `opencode.jsonc`; comments are ignored for this check only.

## Remove

```sh
"$PW/bin/portwright" client remove opencode
```

Text outside the managed block and every other `mcp` entry is preserved. Entries in a commented `opencode.json` or in `opencode.jsonc` are left alone; remove them with `opencode mcp remove portwright` and `opencode mcp remove portwright-skills`.
