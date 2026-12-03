# Adapter — DeepSeek

DeepSeek models have no coding-agent CLI of their own that Portwright wires directly, so there is no `deepseek` Client. Use one of the two supported agents that can run DeepSeek models.

`$PW` is the absolute path of your clone, as set in the [install guide](../README.md) (`PW=...`); always quote it, e.g. `"$PW/bin/portwright"`. The installed text records that path, so re-run install after moving the clone.

## Option A: OpenCode with a DeepSeek provider

1. In OpenCode, add DeepSeek as a provider and pick a DeepSeek model.
2. Connect OpenCode to Portwright:

```sh
"$PW/bin/portwright" setup
```

   (`setup` detects `~/.config/opencode`; `"$PW/bin/portwright" client install opencode` does the same for that one Client.) See [OpenCode](opencode.md) for what it writes.

## Option B: Claude Code on an Anthropic-compatible endpoint

If you run Claude Code against an Anthropic-compatible DeepSeek endpoint, the `claude-code` connection works unchanged:

```sh
"$PW/bin/portwright" client install claude-code
```

See [Claude Code](claude-code.md).

## Verify

```sh
"$PW/bin/portwright" client doctor opencode
"$PW/bin/portwright" client doctor claude-code
```
