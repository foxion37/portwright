# Portwright

![Portwright cover: a tool-use memory path for LLM agents](./assets/portwright-cover.png)

> A tool-use memory layer for LLM agents. Portwright helps an agent remember how external tools were connected, what failed before, and which steps still require a human.

Korean companion: [README_KR.md](README_KR.md)

**In one line:** Portwright lets AI agents remember the failures they hit with external services and how they were fixed, so the same mistake doesn't happen twice.

When an agent gets stuck on a service such as Vercel, GitHub or Cloudflare, it records the procedure and lesson it confirmed as a note, and reads that note first the next time. Verified lessons can also be shared with other users through a common Hub, so a failure one person hit once does not have to happen to anyone else's agent.

## Start in 3 minutes

You do not need to code. If you can paste one line into a terminal, that is enough; this works for beginners and non-developers. You need macOS, Linux or Windows with `git` and Python 3.9 or newer, and at least one AI agent already installed (Claude Code, Codex, Gemini CLI, Grok Build, OpenCode, Oh My Pi or Hermes).

1. **Install.** Paste this into a terminal:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/foxion37/portwright/main/install.sh | sh
   ```

   On Windows, paste this into PowerShell instead:

   ```powershell
   irm https://raw.githubusercontent.com/foxion37/portwright/main/install.ps1 | iex
   ```

   It finds the agents you already have and connects them. Each connected agent gets one `[OK]` line, for example `[OK] claude-code: ... mcp=ok`.
2. **Restart your agent**, so it picks up the new instructions.
3. **Use your agent as usual.** Ask it to deploy, open a pull request, or set up a service. Before it touches a tool, it now reads what was learned about that tool, and it asks you only for steps that truly need a person.

To see what it has learned so far:

```sh
portwright report
```

If your shell says `portwright: command not found`, add `export PATH="$HOME/.local/bin:$PATH"` to your shell profile (the installer prints this line when it is needed), or run `~/.local/bin/portwright report`. On Windows the installer adds `%USERPROFILE%\.local\bin` to your user PATH; open a new terminal. Re-run the install line any time to update.

## In Plain Words

**Portwright makes an agent read a short note about a tool before it touches that tool.**

It does not run the tool for you. Your agent still calls the CLI, the MCP server, or the API. Portwright is the step *before* that: it hands the agent what was already learned about this tool, on this machine, for this project.

Three kinds of notes do the work:

| Note | Lives in | Holds |
|---|---|---|
| **Procedure** | `services/<tool>.md` | The steps that are correct today, what only a human can do (`human_steps`), what the agent can do alone (`agent_can`), and what it must never ask you for |
| **Lesson** | `failures/<date>-<tool>-<symptom>.md` | What was tried, the confirmed root cause, and the corrected move |
| **Profile** | `profiles/<project>.md` | Which GitHub account, secret source, and database this directory belongs to |

On a fresh public clone, one call answers these questions (excerpt; `PW` is the clone directory):

```text
$ "$PW/bin/portwright" preflight github
READY: github
Profile: (none) no profiles defined
Procedure: services/github.md
Freshness: unknown -> verify-required (no evidence supplied (rule 3))
Tier: confirm
Active Lessons: 3
```

Which account am I on, what is the procedure, can I trust this note, and should I ask the user first.

Three promises keep it honest:

1. **Freshness never flatters.** `fresh` requires evidence. Without evidence the answer is `unknown` plus "verify first" — `unknown` is never promoted to `fresh`. Even `fresh` claims only that the versions agree, not that every step was re-proved.
2. **The tier is advice, not a gate.** Portwright reports `auto|confirm|forbid` and stops there; your Client's own permission prompt enforces it. Unmatched or unknown falls back to `confirm` — when in doubt, ask.
3. **The cache fills itself.** There is no pre-written library of 500 tools. The first time a tool is used with no note, the agent derives the current procedure from official docs and caches it. That is the whole product: knowledge that arrives by being needed.

## Install

The one line above clones Portwright to `~/.local/share/portwright` (override with `PORTWRIGHT_DIR`), links `~/.local/bin/portwright`, and runs `portwright setup`. `setup` connects the agents it finds and turns on lookup of verified lessons from the public Hub. It sends only a lesson-lookup error line, screened for secrets first; pass `--no-hub` to `portwright setup` to leave that off.

DeepSeek: use OpenCode or Claude Code (see [install/adapters/deepseek.md](install/adapters/deepseek.md)). Cursor and VS Code Copilot need a manual step, and so does installing without the one-line script: start with the [install guide](install/README.md).

## Use

Ask your agent to use an external tool as usual. Portwright changes what the agent does before it answers or calls the tool:

1. Run `portwright preflight <service-id>`. It resolves the Profile for the current directory, then returns the Procedure, active Lessons, a freshness state, and an advisory tier.
2. Read the returned Procedure and active Lessons.
3. Act through the already-connected backend when possible.
4. Ask the user only for a genuinely human-only step, such as approving OAuth.
5. If something new breaks and the root cause is confirmed, create a Lesson draft and promote it only after validation.

Example prompts:

- "Use the cached Vercel notes before deploying this preview."
- "Before telling me how to open Notion OAuth, check the current path."
- "Use the Supabase lesson from last time so we do not repeat the same error."

The [guide](docs/guide.md) walks through the whole loop with made-up practice data, no network and no credentials: a separate content home, a cache miss and hit, Lessons, freshness evidence, Profiles, and both local MCP servers.

## What It Is Not

Not a gateway, not a policy engine, not a background server, not an audit pipeline, and not a pre-filled registry of every tool on the internet. It stores procedures and lessons; your agent reads them before acting.

## Learn More

- [Guide](docs/guide.md): why it exists, how it works, the full walk-through, what needs network or a key, and credits
- [Install guide](install/README.md): manual install and per-agent adapters
- [Roles and scope](docs/roles-and-scope.md): what each audience can do, and the shared Hub
- [ARCHITECTURE.md](ARCHITECTURE.md), [CONTEXT.md](CONTEXT.md) (glossary), [CHANGELOG.md](CHANGELOG.md)
- [CONTRIBUTING.md](CONTRIBUTING.md): how to contribute

## License And Image Credit

MIT License — see [LICENSE](LICENSE). Copyright (c) 2026 foxion37. MIT covers both the code and the notes in `services/` and `failures/`; the cover image below follows its own credit line instead.

Cover image: ChatGPT-generated image provided by the repo owner on 2026-06-23. The image is used here as the Portwright GitHub cover. Under OpenAI's Terms of Use, OpenAI assigns its right, title, and interest in Output to the user to the extent permitted by law; users are still responsible for checking that their use is lawful and appropriate.
