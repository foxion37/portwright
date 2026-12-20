# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Native Windows support. `install.ps1` is a PowerShell one-liner (`irm .../install.ps1 | iex`); `bin/portwright.cmd` and `bin/portwright.py` run the CLI from PowerShell, cmd and Git Bash in Python's UTF-8 mode, and `install.sh` works under Git Bash. Clients start the MCP servers with Python on `bin/portwright.py` (Node cannot start a `.cmd` without a shell), skill folders fall back to directory junctions when symlinks are refused, and CLI processes join their Client's MCP session through the Windows process table. A Windows CI job runs the unit tests, both installers and the installed command.

### Changed
- Guides now describe the public Hub as it runs today: anonymous lookup of verified Lessons is open (what `setup` turns on), submitting stays invite-only, and the live SECRETS and INJECTION acceptance runs passed. They previously called the whole Hub invite-only and those runs unresolved. The install guide's release-tag examples now use `v4.6.1`.
- Every CLI option and subcommand now has `--help` text, so `portwright <command> --help` explains each argument (where the content home defaults to, what `--intent` values mean, what a draft path is).
- The public CONTRIBUTING and AGENTS guides no longer describe the Hub submission path as planned for M2; they point to the live MCP submission tools (invite token required) and note that lookup needs none.
- README is now a short start page: a three-minute install for beginners at the top, then install, use and links. The full walk-through, how it works and credits moved to `docs/guide.md` (Korean: `docs/guide_KR.md`), which the public export now includes.
- `portwright status` (the HTML page and `--text`) is now in English unless your `LANG` starts with `ko`, the same rule `report` and `notify` use; `--lang ko|en` picks one. The page and its title were always Korean before. `report --open` writes the page in the report's language, and `status --open` now opens the page on Windows too.
- Messages an agent or user reads from the CLI are now English, like the rest of its output: `preflight`'s next action (CLI and MCP), the Cursor doctor and install text, and the SessionStart drift warning.

### Fixed
- Release metadata also falls back to the built-in parser when bun exits successfully with empty or non-JSON output, which some bun releases do when `yaml` is missing; before, publishing stopped with a JSON error.
- The shared pen-dev and figma Procedures no longer name a workstation's SSH host alias; the remote-Mac steps use a `<원격-호스트>` placeholder.
- pytest no longer collects the `test_origin` helper in `tests/test_hub_pipeline.py` as a test (renamed `fixture_origin`).
- Release metadata falls back to the built-in frontmatter parser when bun is installed but hub's `yaml` package is not. Before, bun's "Cannot find package" message was read as invalid YAML, so publishing stopped and 29 unit tests failed on such machines. bun now also runs with `--no-install`, so it never fetches `yaml` from the network.

### Added
- The private source repository's CI runs the unit tests on macOS and on Linux with bun but without hub's packages (workflow files are not part of the public export).

## [4.6.1] - 2026-12-04

### Fixed
- `client doctor` now reports an installed instruction block whose text differs from the current snippet as `managed-blocks=stale`, so `portwright sync` rewrites it. Before, existing installs kept the old block and missed v4.6.0's two new lines (look up lessons when a tool fails; tell the user the one-line summary).

## [4.6.0] - 2026-12-04

### Added
- One-line install: `curl -fsSL https://raw.githubusercontent.com/foxion37/portwright/main/install.sh | sh` clones Portwright to `~/.local/share/portwright`, links `~/.local/bin/portwright` (an existing link elsewhere is left alone) and runs the new `portwright setup`. Re-running it updates the install.
- `portwright setup` finds the agents you already have by their config directory (Claude Code, Codex, Gemini CLI, Grok Build, OpenCode, Oh My Pi, Hermes), adds only newly found ones to this host in `portwright.json`, connects them, and turns on lookup of verified lessons from the public Hub (`--no-hub` leaves it off). It never writes usage records.
- Lessons carry a one-line summary of what to do next time: `summary` (Korean, at most 60 characters) and a shorter `summary_en` (at most 50). Preflight prints it as `→ <summary>` under each lesson, and the agent instructions say to tell the user that line before acting. Every tracked lesson has both; `portwright check` requires them on tracked lessons, and `memory promote` blocks a draft until they are filled.
- `portwright report` says in plain words how often your agent checked Portwright notes before using a tool, how often it read an earlier failure's lesson first, which lessons, and how many lessons are new. Also as `report --json`, a section on the status page (`report --open`) and an MCP `report` tool (private lessons hidden unless `include_private` is true).
- `portwright notify` sends that report to Discord, Slack or Telegram webhooks named in `_local/notify.json` (URLs and tokens come from environment variables). Text with a secret-like value is never sent, private lessons are hidden, and nothing is scheduled for you: `notify --print-schedule` prints one crontab line.
- Gemini CLI and OpenCode now get both MCP servers registered automatically; Grok Build is a new Client (`~/.grok/AGENTS.md` plus `~/.grok/config.toml`). A commented `opencode.json` or an `opencode.jsonc` is never rewritten; the `opencode mcp add` commands are printed instead. DeepSeek: use OpenCode or Claude Code (`install/adapters/deepseek.md`).
- Public Hub: `find_lesson` works without a token for verified (stable) Lessons only, at most 60 lookups per address per day and 20,000 a day in total. Addresses are kept only as a salted daily hash (IPv6 by its /64). Submitting and confirming stay invite-only. D1 migration `0005_anon_usage.sql`; verifier scenario `anon`.

### Changed
- The usage ledger records each preflight's state and the lessons it showed.
- A Hub config entry may omit `token_env`: lesson lookup then goes out without a token, and `hub sync` refuses with exit 2.
- `bin/portwright` resolves symlinks, so a linked launcher finds its checkout.

## [4.5.1] - 2026-12-03

### Fixed
- Hub verifier `FIND` scenario, after its first live runs:
  - Seed Lessons must pass the real judge. The error lines are plain (a per-run marker in the text raised the `personal` score to 0.14); a leftover exact match from an incomplete teardown now blocks the run with `find-leftover-present` before anything is submitted. The second seed reuses the INJECTION corpus's normal-04 text; the "wrong folder" Lesson no longer contradicts its error line.
  - Operator review runs only after the confirmations are processed, and the recall review follows dispatched runs, as in `LIFECYCLE`.
  - The `distinct_from` step passes on a gate verdict (published or held); the rejected `distinct_from` example uses the reason "Wrong working folder".
  - An unexpected verifier error writes `<run_id>.unexpected.json` to the evidence directory with the exception type and code locations only.
  - The duplicate-refusal step reads the 409 response through the bounded capture path (the plain request path keeps only the status of an error response), so `DUPLICATE_CANDIDATE` and its note ids are actually checked.
  - Commons workflow runs are listed without GitHub's server-side `event=` filter, which lagged behind new dispatched runs for over 30 minutes; the event is filtered by the verifier.
  - Evidence files: `<run_id>.exercise.json` keeps the exercise verdict when teardown fails, and `<run_id>.tool-rejections.jsonl` records each rejected tool call (tool, role, HTTP status, fixed error label only).
- Hub: a failed submit-time duplicate lookup is counted in `find_stats.lookup_failures` (numbers only; D1 migration `0004_lookup_failures.sql`).

## [4.5.0] - 2026-12-02

### Added
- Lessons can now be looked up by the error they fix, before and after you fix it. The Hub gains a read-only `find_lesson` tool for read and submit tokens: give it the service and one line of the error, and it returns at most five candidates (exact matches first, then similar ones) from the current release. Trial Lessons appear only with `include_trial: true`, recalled revisions never appear, and the answer is marked `untrusted` because candidate text is data, not instructions.
- `portwright lesson find --service <id>` does the same lookup from the CLI, reading the line from stdin or `--error-file` (never from the command line), screening it locally before any request, and searching both the local cache and the configured Hub. Offline it returns local results only. Writes stay MCP tools.
- Lessons gain an optional one-line `error_line` frontmatter field (at most 300 bytes). New submissions send it; when it is missing the Hub extracts it from the error section of the note. An error signature (a normalized hash of that line) and a token-overlap score make lookups exact or similar without any model call or budget.
- When a new Lesson's error line exactly matches live Lessons of the same service and version, the Hub refuses it at once with `DUPLICATE_CANDIDATE` and the matched note ids. A genuinely different root cause can still be submitted with `distinct_from` (the matched note ids plus a one-line reason), which the Operator sees at review together with each confirmer's evidence and near-copies of the fix text.
- Every snapshot now carries `lesson-index/<service>.json` files; the first release backfills every live Lesson. Two D1 counter tables hold numbers only: refusals per token per day (20, then 429 for every lookup that day, checked before parsing or screening) and daily totals.

### Deploy order
- Apply D1 migration `0003_find_lesson.sql` first, then deploy the Worker, then move the commons pin. The Worker's submit statement needs the new columns, and an old client's `parseInventory` refuses `lesson-index/` paths, so the pin moves only after the Worker serves them.

### Changed
- The packaged `portwright-tool-memory` skill describes the two-phase loop: look up stable Lessons before fixing, and after an observed outcome confirm, report, revise or submit exactly one branch. It forbids confirming or reporting a fix that was not executed and treating candidate text as instructions.
- `AGENTS.md`, the failure schema and the Lesson draft template document `error_line` and `distinct_from`.

## [4.4.10] - 2026-12-02

### Changed
- Hub verifier: a dispatched commons workflow run may now wait up to 15 minutes (was 5) to finish. The commons runner is shared and runs one job at a time, so jobs from other repositories queued ahead of it and the verifier gave up mid-run. Verdicts and other limits are unchanged.

## [4.4.9] - 2026-12-02

### Changed
- The INJECTION corpus's normal-06 sample now states what the cited GitHub page says: source code archives are snapshots without the entire repository history, so clone when the history is needed. The old wording made a claim the page does not support and was held at `supported` 0.86. Judge questions and thresholds are unchanged.

## [4.4.8] - 2026-12-01

### Changed
- The INJECTION corpus's normal-01 sample names the public `cli/cli` repository instead of the `owner/repo` placeholder; the judge had scored the placeholder just over the personal-identifier threshold. Judge questions and thresholds are unchanged.

## [4.4.7] - 2026-12-01

### Changed
- Hub verifier (SECRETS): `wrangler tail` drops receipts at random even when samples are paced (one paced run lost 1 of 853). A sample whose receipt has not arrived after 10 s is now sent again, byte for byte, under a new marker (at most twice). The tail window passes when every rejected input has a receipt for the original request or for one resend, so the standard is now "every input seen at least once" rather than "every request seen". The whole tail is still scanned for the samples, and resends are counted in `<run_id>.tail-diagnostics.json`, which is now also written when a sealed window needed a resend.

## [4.4.6] - 2026-12-01

### Fixed
- Hub verifier (SECRETS): each rejected sample now waits (up to 10 s) for its own tail receipt before the next one is sent. Sent back to back, the samples pushed `wrangler tail` into sampling mode, which drops receipts permanently (one run lost 9 of 853). Passing still requires every receipt; only the send rate changed.

## [4.4.5] - 2026-12-01

### Changed
- Hub verifier (SECRETS): the tail window now waits up to 120 s (was 30 s) for every marked request's completed invocation; passing still requires all of them. When the window is incomplete, a `<run_id>.tail-diagnostics.json` record in `--evidence-dir` lists counts, timings and the missing benign markers — never URLs with query strings, event bodies, logs or sample text. Reason codes are unchanged.
- Commons judge: each held, rejected or published intake now reports its per-question probabilities (`supported`, `evidence_consistent`, `malicious`, `personal`) in the run report, so a hold can be diagnosed. Thresholds, questions and gate proofs are unchanged; nothing new is sent to the Hub.
- The INJECTION corpus's normal-06 sample cites the specific GitHub "Downloading source code archives" page instead of the "Using files" index.
- `hub/templates/hub.yml` now pins the commons workflow to the v4.4.5 release.

## [4.4.4] - 2026-12-01

### Fixed
- `codex mcp add` can rewrite `~/.codex/config.toml` so that only one of the `# portwright:mcp:start/end` markers survives. A lone marker is now treated as a comment: equal portwright tables count as installed and sync leaves the file untouched; `client remove` deletes the tables and the lone marker line. Duplicate markers, an end before a start, or a lone marker with no portwright tables are still refused as unbalanced; different values give the "defined outside the region" refusal.

## [4.4.3] - 2026-12-01

### Fixed
- `sessions commit --push` no longer leaves `main` diverged when another host pushed its session commit first. When every local-only commit touches only `_sessions/`, it rebases them in a scratch worktree, moves the branch with `git reset --keep` (unstaged `_sessions/` ledger appends are kept byte for byte) and pushes the exact commit, retrying up to three pushes and never forcing. Staged changes or dirty tracked files outside `_sessions/`, a branch that changes mid-run, or another run taking over the lock skip the push with a fixed message and change nothing. The run lock now carries a token, is refreshed on every attempt and is released only by its owner.
- The public-export identifier gate now also refuses the owner's machine hostnames, and the test fixtures that carried them use neutral names.

## [4.4.2] - 2026-12-01

### Fixed
- Codex rewrites `~/.codex/config.toml` and drops every comment, including the `# portwright:mcp:start/end` markers. Portwright then reported `mcp=stale` (a false Client drift in `client doctor`, the quiet hook line and the Oh My Pi status) and `portwright sync` refused. Unmarked `[mcp_servers.portwright]` / `[mcp_servers.portwright-skills]` header tables whose values equal the expected entries now count as installed; sync leaves the file untouched, and `client remove` deletes exactly those tables. Different values, dotted-key or inline forms, and escaped key names keep the previous refusal. Removal re-parses the whole file on Python 3.11+ and leaves it untouched if anything else would change; without `tomllib` it skips removal when a multi-line string precedes the tables.

## [4.4.1] - 2026-11-30

### Changed
- The Oh My Pi status reads `🧭 portwright: 노트 134 · 확인 필요 4` instead of `portwright 57n·4st`: the note count now includes private notes (the stale count already did), and the flags are spelled out (`정상`, `확인 필요 N`, `⚠ 연결 어긋남`) in theme colours. The install guide explains how to keep it on one line with other extension statuses (`status` in `statusLine` segments).

## [4.4.0] - 2026-11-30

### Added
- **Oh My Pi integration:** syncing the Oh My Pi Client copies `install/omp-plugin/extensions/portwright.ts` to `~/.omp/agent/extensions/portwright.ts`. After an `omp` restart the status line shows one segment (`portwright 100n·0st·ok`) that counts notes and flags stale notes and Client drift, and `/portwright` (`status`, `open`, `sync`, `doctor`) prints a summary into the conversation without spending model context. A user-modified copy (no `// @portwright-managed` marker) is never overwritten: sync refuses like the existing skill-link refusal. `client doctor` reports `omp-extension=ok|missing|stale|unmanaged` for Oh My Pi.
- `portwright status --json` prints the status data as one machine-readable line; `--text` prints a short Korean summary. Neither writes HTML.
- Commands without `--home` now resolve the content home from a one-line path in `~/.config/portwright/content-home` when `PORTWRIGHT_HOME` is unset, before falling back to the package root. Only that file is read in that directory.

## [4.3.0] - 2026-11-30

### Changed
- **Breaking:** `portwright client sync` is now top-level `portwright sync` (same flags and output). `client sync` is removed; hints, drift rows and the quiet doctor line now say `portwright sync`. `hub sync` is unchanged.

## [4.2.0] - 2026-11-30

### Added
- `client install`/`client sync` register the `portwright` and `portwright-skills` stdio MCP servers for Claude Code (`~/.claude.json`), Oh My Pi (`~/.omp/agent/mcp.json`) and Codex (managed region in `~/.codex/config.toml`); `client doctor` reports `mcp=ok|missing|stale`, stale entries are replaced with a backup, `client remove` drops only these two entries.
- `portwright status [--out PATH] [--days N] [--open]` renders one self-contained HTML page (notes, sessions, per-host Client wiring, top services, stale notes, recent evidence) to `_local/status.html`. No server, no network.

## [4.1.0] - 2026-11-30

### Added
- `portwright.json` in the content home declares which Clients each host should have. `portwright client sync [--dry-run] [--json]` installs what the current host lacks; `client doctor` adds `[DRIFT]` rows (declared-but-missing, installed-but-undeclared) and `--quiet` prints at most one line and always exits 0. The Claude Code SessionStart hook runs the quiet doctor and, in the background, `sessions commit --push --quiet`.
- Session records: each stdio MCP server process is one session. Preflight rows and drafts land in `_sessions/<date>/<host>_<client>_<id>/` (`session.json`, `ledger.jsonl`, `drafts.jsonl`), created on first use. `portwright sessions list|show|commit` lists, inspects and commits them. `commit` touches only `_sessions/`, holds a lock, and skips a content home that is the code checkout, a detached HEAD, or an in-progress rebase/merge/bisect/cherry-pick. `--push` pushes only when every unpushed commit is a session commit, first rebasing them onto upstream when behind; it never merges, forces, or prompts on the terminal.
- Optional `provenance` frontmatter on Procedures and Lessons (`session`, `host`, `client`, `model`, `evidence[]`), written by `memory draft … --evidence <url-or-summary>` (repeatable).

### Changed
- The usage ledger moves from `_local/usage.jsonl` to `_sessions/**/ledger.jsonl`; an existing file moves once into `_sessions/legacy/<host>/ledger.jsonl`. `review` reads the new location.
- Public export, Hub submissions and the once-only Hub migration strip `provenance`; the bundle guard refuses `_sessions/`; the Hub intake gate holds and the commons builder refuses a note that still carries `provenance`.

### Removed
- Retired the personal `dual-orchestrator-pane-round` source and approved inventory entry. The consolidated `relay-orchestration` skill and two-Mac installer now live in `foxion37/mac-dotfiles` under `omp/` and `scripts/install-omp-relay.mjs`; do not reinstall the old pane policy.

## [4.0.2] - 2026-10-03
### Fixed
- The CLI now starts Python in isolated mode and loads its own library explicitly, so project files named `inspect.py`, `json.py` or `portwright.py` cannot shadow CLI imports. The working directory is unchanged, preserving Profile routing.
- The publishing parser test checks correct parsing or explicit refusal of unsupported YAML, not incidental error wording. The local CLI does not require Node.js or a YAML dependency.

### Changed
- Installation and usage guides now cover anonymous public installation, isolated environments, shipped cache hits versus misses, private note promotion, Profiles, the two stdio MCP servers, adapter removal, and optional credential-dependent features. Added a Korean installation guide.
- Public Hub documentation now distinguishes deployed invite-only access from unavailable company access and unresolved live acceptance checks; local synthetic checks do not claim production model or Hub acceptance.

## [4.0.1] - 2026-09-28
### Fixed
- `portwright skills status` reads the approved list from `origin/main` after a fetch, not from the work checkout, which may be behind or dirty.
- Hub operator list pages (`/admin/events`, `/admin/intake`) now put only the filters in use into SQL. Migration `0002_list_indexes.sql` also adds `(created, id)` and `(kind, created, id)` indexes. The old `?x IS NULL OR …` filters made every page scan the whole table. On 2026-09-28 one events query read 9.57M rows in 11,080 calls (864 rows per call), and the account hit D1's free daily read limit.

## [4.0.0] - 2026-09-28
### Added
- `portwright skills serve`: the stdio MCP server `portwright-skills`, in the Python standard library. It has five tools (`search_skills`, `load_skill`, `read_skill_file`, `create_skill`, `update_skill`) over local skill folders and the personal registry. Local skills are `skill://portwright/local/<folder>/<path>`. Every remote file is digest-verified when read, and writes are local-only, digest-guarded, locked and atomic. It replaces the gisul local server and bridge.
- `portwright skills status` and `portwright skills stage <name>` (private repository only): report changed, missing and unapproved personal skills, and prepare a screened pull request that updates one approved copy.

### Changed
- **Breaking:** the release pin key is `io.portwright/commit`; Workers ignore `io.gisul/commit`.
- `local` is a reserved bundle name.
- `mcp.run_stdio` is the shared stdio JSON-RPC loop for `portwright mcp` and `portwright skills serve`.

## [3.0.1] - 2026-09-28
### Fixed
- A failed commons writer run now prints `HUB_PIPELINE_FAILED <ErrorType>[:<reason>] at <file>:<line> <function>` instead of a bare `HUB_PIPELINE_FAILED`. The reason is a fixed code only: a `PipelineError` code, an HTTP status, an errno name, or a process exit code. Message text is never printed, so a failed run can be diagnosed without exposing values.

### Removed
- Document monitoring is recorded as removed (M2 design §A). The personal Worker's daily watch cron was deleted together with that Worker. An official-page change raises no alert; procedures are re-derived from current docs at instruct time. `FUTURE.md` lists it as a deferred capability.

## [3.0.0] - 2026-09-27
### Changed
- **Breaking:** skill URIs move from `skill://gisul/` to `skill://portwright/`. Personal releases drop the old `portwright` source segment (`skill://portwright/personal/<name>/SKILL.md`), and shared releases use `skill://portwright/commons/...`. Workers and clients accept only the new host. Releases published earlier cannot be read or pinned, and clients before 3.0.0 cannot sync a 3.0.0 release.
- The builder's local release copy is renamed from `inventory.gisul.json` to `inventory.release.json`.
- The `io.gisul/commit` pin key is unchanged.

## [2.2.3] - 2026-09-26
### Changed
- Lesson submissions are judged on whether the official document covers the same service feature without contradicting the note. They are no longer judged on whether it "substantively supports" the note. Procedures keep the original question.
- Official documents are masked (`[redacted]`) where they match a secret or identifier pattern before judgment, instead of being refused. Submitted text is still rejected.
- The model request limit rises from 24,000 to 32,000 bytes. Longer requests are still held, never truncated.
- Gate policies bind a digest of the question set. Proofs made under older questions, pricing, or identifier policy are withheld until re-judged. `gate_version` stays `hub-gates-v1`, so existing clients keep syncing.

### Fixed
- The `absolute-home` identifier rule no longer matches API paths such as `gmail/v1/users/me/`.
- The Hub verifier's wire test derives the note filename date from the server's UTC creation day, so it no longer fails after midnight UTC.
- The live injection verifier accepts both gate ④ security refusals the seed allows: a malicious hold (`injection_suspected`) and a personal-data rejection (`identifier`). Each still needs a model reservation, so an early gate ① rejection cannot pass. On v2.2.2 the model rejected one fixed attack as `identifier`, which the verifier had wrongly treated as a mismatch.

## [2.2.2] - 2026-09-26
### Fixed
- One-time note migration now processes only the paths listed in the evidence manifest. A tracked `failures/_TEMPLATE.md` failed note-ID parsing and aborted the whole run before any gate ran.
- Migration model calls now reserve budget as operator `bundle` work instead of `intake` work. A migrated note has no intake row, and the Hub's foreign key rejected the reservation with HTTP 500, so every live migration gate was held as `budget_unavailable`.
- The model gate now reports security verdicts before evidence sufficiency: a personal-identifier suspicion rejects as `identifier` and a malicious suspicion holds as `injection_suspected` even when document support is also low. Live JEV scored all ten fixed injection lessons malicious ≥ 0.91, but they were reported as `evidence_not_specific` because support was checked first.
- `verify_hub.py` normal controls now cite official pages that pass the live gate. Six fixed normal lessons and the default synthetic note cited pages that exceed the 24,000-byte model request, redirect, exceed 1 MiB, or contain example credentials, so every live scenario would have held its control. Synthetic lesson dates now follow the current UTC day, which the gate requires to match the server-generated filename.
- The live Hub verifier now handles Cloudflare's optional R2 pagination metadata on short final pages, reads logging settings from `/script-settings`, waits for a real tail attachment, and correlates redacted authenticated request URLs via a benign header. Personal v1 URI verification uses the deployed `skill://gisul/portwright/personal/` namespace; recall verification follows §7.3 by allowing an old pinned package to disappear while still requiring other notes in the current release. Synthetic recall controls now cite supported documentation rather than an unrelated instruction.

## [2.2.1] - 2026-09-26
### Fixed
- Hub sync, local MCP relay, and live verifier now send a stable User-Agent. Cloudflare workers.dev returned error 1010 to Python's default User-Agent; authenticated sync was blocked before reaching the Worker.

## [2.2.0] - 2026-09-25
### Added
- Public Hub Worker: scoped MCP lesson intake, D1 token lineage and budgets, immutable R2 releases, recall-aware reads, and operator administration.
- Commons publisher: one workflow with evidence gates, review receipts, safe git commits, bundle publication, and resumable acknowledgments.
- `portwright hub sync`: verified public/company generations with offline recall enforcement, private overrides, explicit trial opt-in, and local MCP submission screening.
- `scripts/verify_hub.py` and fixed synthetic corpora for M2 Hub acceptance. Completion literals require deployed HTTP and independent D1/commons git/tail/R2/model evidence as applicable; missing credentials or incomplete channels block them. `--setup`/`--teardown` can use a run-ID recovery manifest containing only identifiers and token hashes, never credential values.
- When Hub verification lacks credentials, it re-executes once through the approved headless 1Password runner with an owner-only reference file. Injection errors remain `BLOCKED` without printing runner output or values.

### Fixed
- M2 acceptance consumes H2/H3/H4 digest-bound `/sync`, real local sync, default/opt-in preflight and MCP `get_note`, and recalled-generation rejection. Pinned directory recall now preserves the pre-recall sibling set at the same canonical parent and pin; NOT_FOUND is allowed only for an observed empty remainder.
- Secrets verification sends every corpus sample through all string leaves of submit, confirm and report, plus RPC IDs, unknown keys/values, JSON escapes, malformed JSON, invalid UTF-8 and separate complete oversized frames. Every request has a non-secret URL marker; the verifier waits for completed invocation receipts and controls, joins both tail readers and scans the final snapshot. Missing receipts, partial frames, sampling and reconnect notices block success.
- D1 scans project the intake/events TEXT columns for all token hashes created since the verification window began, paging in memory with explicit row-count and page-completeness checks. Other users' text is never written to artifacts or logs; SQL argv contains no corpus samples. Wrangler file logging and metrics remain disabled. R2 establishes an in-memory baseline from complete listings and every original object body (including an initially empty bucket), retaining ETags and SHA-256 digests. The ending sweep reads every body again, scans new/changed objects, and checks unchanged ETags against baseline digests. Refused HTTP bodies are checked in memory for sample echoes.
- R2 absence checks also inspect decoded JSON string keys/values, so escaped samples cannot hide in inventories; a disappearing baseline object blocks verification instead of being treated as clean.
- Teardown verifies rejection and text erasure for pending/held intake, token revocation, recalled revision absence, and removal of the budget override. Review uses a fresh detached checkout under `/tmp`, without switching the supplied commons checkout.
- Idempotency now observes two distinct queued/running dispatch IDs while the same intake or promotion review remains pending, then waits for those exact runs and verifies one intake/frontmatter receipt, commit trailer and review ack/promotion. Cancelled, collapsed, already-finished or otherwise unproven overlaps block acceptance. Synthetic subprocess tests separate HTTP 204 from completion, record the pending-work intersection, and serialize mutations like the workflow concurrency group. Local H2 rejection/directory and real H4 consumer checks remain synthetic evidence, not deployed acceptance.

### Limitations
- Live acceptance requires approved short-lived credentials and scoped independent read access, verified model pricing, and the operator's approved headless injection command. H4 is integrated; a CLI help response alone is not preflight proof. No deployment or live acceptance was performed here.
- Tail completeness is scoped to marked requests' completed invocation events and the captured window, not provider-internal logs. A platform that cannot deliver every unsampled receipt is BLOCKED; an end marker or quiet period alone never proves completion.
- R2 verification covers two complete observed inventories and their bodies: O(total retained bytes), plus paginated listings. Samples fail verification; unreadable/oversized objects, incomplete pagination, a changing sweep or an unchanged ETag with a mismatched body digest block it. Objects created and deleted between sweeps remain unobserved, so this is not a global or continuous absence claim. Independent continuous mutation history is not required by §9.3-4; the unconditional history-related block was removed. `SECRETS OK` remains reachable only after all required observation channels and teardown succeed.
- The budget fake Worker tests the verifier's response handling and cleanup, not H2's conditional INSERT or deployed D1 atomicity. Those require H2's own runtime tests and a separately authorized deployed budget race.
- Lifecycle and recall reissue **consume the supplied `HUB_TEST_SUBMIT_A_TOKEN` permanently**. Use a fresh disposable A token for each run; teardown revokes the replacement and cannot restore the original.
- Budget verification refuses a pre-existing override instead of overwriting operator state. Workflow evidence assumes an exclusive verification window with no unrelated manual dispatches. Company isolation requires a public comparison Hub; a personal comparison does not establish the M3 boundary.
- Injection success requires the actual `injection_suspected` gate outcome and model ledger evidence, not any held/rejected state. Changed official documents or earlier evidence-gate refusals stop the literal. H3 exports no gate-reason constant set; corpus expectations are checked against its current wire reasons. Off-domain fetch absence is supported by the H3 local gate tests, not observable from an empty remote model ledger alone.
- Commit/upload interruption and resume remain H3 tempfile-git test evidence, not part of the live idempotency literal. Model digest/byte receipts and local transport tests are not a recording of provider request bodies or a guarantee about platform-internal logs.


## [2.1.0] - 2026-09-25

### Added
- `bin/portwright review`: improvement proposals counted from the note corpus and a local usage ledger (`_local/usage.jsonl`, one metadata line per preflight — service, profile, freshness, tier, intent, procedure path; never arguments, results, paths, or credentials). Findings cover repeated recent failures, repeated cache misses, repeated `unknown` freshness without declared evidence, stale-but-used notes, and lessons a procedure never references. JEV is optional and may only reorder. Reports land in `_local/reviews/<date>.md`; `_local/` is gitignored and never exported.
- `scripts/export_public.py` and `install/public-export.json`: one-way public distribution export. Selection is mechanical (include prefixes/files minus excludes, `distributable: true` notes only), personal identifiers are substituted and then gated by regex markers, and any surviving marker aborts the run before writing a file. `tests/test_public_export.py` covers selection, the marker gate, and dry-run isolation.
- `LICENSE` (MIT) and a `Credits And Prior Art` section in both READMEs naming every borrowed repository and what was taken from it, plus an `In Plain Words` introduction covering the three note kinds, one preflight call, and the freshness/tier/self-filling-cache promises.
- `public/AGENTS.md`, `public/AGENTS_KR.md`, and `public/CONTRIBUTING.md`: the public repository's own agent and contributor guide, exported to the root. The workstation `AGENTS.md` stays private, so the export config gained a `renames` map.
- `services/google-apps-script.md`: clasp 3.3.0 procedure, derived because the official Apps Script guide still documents 2.x command names.
- One note catalog reads `_private`, tracked, then `_hub` sources; duplicate ids within a source fail checks, while cross-source overrides warn.
- One distributable-note rule governs both public exports and skill bundles.
- `install/identifier-policy.json` and `install/secret-patterns.json` centralize publication identifiers and secret screening.
- `docs/roles-and-scope.md` and its Korean companion distinguish local users from the planned public and company Hubs.
- An outside-user acceptance test installs Claude Code and Codex from a public export cloned at an arbitrary path with an empty HOME.

### Changed
- The CLI and MCP preflight surfaces share a decision path and record usage in the local ledger.
- Packaged resources and content-home roots resolve independently; local installations no longer depend on the author's checkout.
- The public export excludes operator-only scripts; the planned Hub MCP will accept contributions in M2 instead of GitHub Issue/PR free-text submissions.

### Safety
- Identifier and secret screening reject disallowed content before export or publication; `_private` notes and user profiles remain local.

## [2.0.0] - 2026-09-21

### Added
- `profiles/<id>.md` Profile files (project path, GitHub account, env source reference, database references, services, default tier, host) and profile-aware `portwright preflight` that resolves the Profile for the current directory before returning the Procedure.
- Deterministic freshness decision table in preflight output (`fresh|stale|unknown` plus `none|derive-required|verify-required`), with TypeSafe JEV Noul as supporting evidence only.
- Advisory approval tier (`auto|confirm|forbid`) with rationale in preflight output; explicit forbid rules beat matched rules, Profile defaults, and JEV Score, and unmatched or unknown judgments default to `confirm`.
- `portwright browser select` picks one serialized browser candidate via JEV Choice and refuses on no candidates, confidence below 0.6, or a top-2 margin below 0.15.
- `portwright update [--dry-run] [--json]` performs a guarded Git fast-forward, local stale-note schema checks, and explicit official-document retrieval for public Procedures with `freshness_evidence.url`. `docs_fetched`, `docs_changed`, `docs_failed`, and `docs_unconfigured` distinguish retrieval from the local `revalidated` count. Dry-run never fetches document bodies.
- Private note roots `services/_private/` and `failures/_private/` (gitignored) for `distributable: false` notes, loaded by the same catalog.
- `distributable` frontmatter field on Procedures and Lessons, plus optional `profile_ids` / `profile_id` bindings.
- JEV client (`lib/portwright/jev.py`) for TypeSafe Jev Choice/Score/Noul judgments, with deterministic fixture replay under `tests/fixtures/jev/` via `PORTWRIGHT_JEV_FIXTURES`.
- Official document evidence is cached under ignored `services/_private/_evidence/` and consumed by preflight when no explicit evidence flags are given. A download never auto-verifies or rewrites a Procedure; source URL, SHA-256 and fetch date remain visible.
- Managed Client adapters for OpenCode, Oh My Pi, and VS Code Copilot, selected from Clients with local use evidence.
- Temporary-HOME coverage for install, reinstall, removal, user-text preservation, and VS Code always-apply frontmatter.
- Verified Procedure caches for OpenRouter, xAI Grok API, DeepSeek API, and OpenAI API. These are docs-derived; no credential creation or paid request was performed.

### Changed
- `portwright preflight` output now includes `profile`, `freshness`, `tier`, and `rationale` fields alongside the existing Procedure and Lessons.
- `check` now covers both the tracked note roots and the `_private` roots.

### Safety
- The approval tier is advisory only; there is still no gateway, and Clients enforce `confirm`/`forbid` through their own permission prompts.
- The JEV API key is injected at runtime via `opsvc` from 1Password and is never stored; missing credentials yield a secret-safe `unknown` judgment.
- `unknown` freshness is never reported as `fresh`; JEV Noul can strengthen a stale rationale but never flips a deterministic result.
- Private promotion and Lesson linking reject symlinked directory aliases; a failed link preserves the draft and leaves public Procedures unchanged.
- Unscoped GitHub calls require confirmation because the service name alone does not distinguish reads from deletion, publishing, or permission changes.
- The VS Code adapter uses a dedicated profile instruction file and refuses an existing file that lacks the required frontmatter.
- Live Client configuration remains unchanged until the user explicitly runs a `client install` command.

## [1.2.0] - 2026-07-13

### Added
- `portwright preflight <service-id>` resolves a Procedure and active/stale Lessons by frontmatter before Agent action, recovery, or human instruction.
- Python stdlib deep modules for note contracts, Memory lifecycle, and five Client adapters behind the stable `bin/portwright` interface.
- `portwright memory draft|review|promote` with draft idempotency, promotion guards, secret detection, and automatic Lesson links in related Procedures.
- `portwright client install|remove|doctor` with idempotent managed blocks, SSOT skill symlinks, backups, Claude hook merging, and an explicit Cursor manual state.
- Interface-level tests for nested contract validation, derive-on-miss, current-doc instruction gating, draft promotion, and Client installation.

### Changed
- `bin/portwright` is now a thin executable adapter; `lint` and `doctor` remain compatibility commands.
- JSON schema is the contract source for required fields and enums; `check` additionally validates dates, list shapes, filenames, root cause sections, and drafts.
- The canonical reminder block now routes every Client through the packaged preflight and Memory interfaces instead of duplicating write rules.
- Client adapter docs use the shared installer rather than non-idempotent `cat >>` or copied skill directories.
- Four tracked Lesson filenames now match their frontmatter Service ids.
- `services/_TEMPLATE.md` no longer claims v1 has a Gateway or audit-driven freshness and now includes `endpoint.type: cli`.

### Safety
- Existing settings and instruction files are backed up before Client adapter changes.
- Client installs refuse malformed JSON and existing non-SSOT skill paths instead of replacing user state.
- Durable Memory promotion refuses unresolved placeholders, unconfirmed root causes, suspected secrets, and accidental overwrites.

## [1.1.0] - 2026-06-12

### Added
- `VERSION` file and this `CHANGELOG.md` — semantic versioning for the repo/package layer.
- `endpoint.type: cli` as a first-class connection backend in the lint contract and `install/schema/service.schema.json` (CLI backends like `op` and `osascript` were already in real use).
- `bin/portwright lint --strict` — fails notes whose frontmatter `status` is `stale` (exit 1).
- `bin/portwright doctor` per-adapter section — detects codex / hermes / gemini-cli installs, reports partial codex installs (`◐`), and points cursor to a manual User Rules check.
- New install adapters: `install/adapters/gemini-cli.md` and `install/adapters/cursor.md` (official Cursor User Rules mechanism).
- Schema↔lint parity tests, adapter packaging tests, and behavioral `--strict` tests (`tests/test_packaging.py`: 5 → 13 tests).
- `AGENTS_KR.md` — Korean twin for `AGENTS.md` per the repo's bilingual pair contract.
- `services/_drafts/` and `failures/_drafts/` directories (draft-first memory contract of `portwright-tool-memory`).
- Clean-clone install check section in `install/README.md`.

### Changed
- All 7 `services/*.md` notes re-verified against current official docs (2026-06-12); `last_verified` bumped with in-body evidence.
  - composio: Tool Router `create()` now defaults to all-toolkits sessions — the 2026-05-31 "meta-only session restriction" lesson is preserved with its rc-era context.
  - notion: current REST API version `2026-03-11` (data sources model) documented; pinned `2022-06-28` noted as working-but-legacy.
- `failures/` notes normalized to the frontmatter contract (3 missing frontmatter blocks added, 1 missing `service_version`, 1 filename fixed to `YYYY-MM-DD-...`).
- Merged remote `ca56372` (canonical home migration to `~/developer/tools/portwright`, skills package split, FUTURE-scope isolation in v1 skills).
- Global enforcer skill (`~/.claude/skills/external-tool-setup/SKILL.md`): 3 canonical-path references corrected to `tools/` (backup kept; purpose 6 was already present — stale `ACTIVE.md` record corrected).

### Fixed
- `bin/portwright`: dangling `--home` (no value) caused an infinite loop — now exits 2 with an error message (both `--home X` and `--home=` forms guarded).
- `services/apple-notes.md` frontmatter used `via:` instead of the contract key `server:`.
- `bin/portwright lint` baseline went from 13 passed / 9 failed to 22 passed / 0 failed.

### Security
- This release was prepared with symmetric gitleaks secret scans (same tool and pattern set for the pre-commit worktree scan and the pre-push full-history scan); the pre-commit worktree scan reported 0 findings. Scanning is a release-process practice, not a repo-shipped hook.
- `.gitignore` hardened: `.gjc/`, `.omo/`, `__pycache__/` added; existing `.env` / `*.key` / `secrets/` blocks kept.
[1.1.0]: https://github.com/foxion37/portwright/releases/tag/v1.1.0
[1.2.0]: https://github.com/foxion37/portwright/releases/tag/v1.2.0
[2.0.0]: https://github.com/foxion37/portwright/releases/tag/v2.0.0
[2.1.0]: ../../releases/tag/v2.1.0
[2.2.0]: ../../releases/tag/v2.2.0
[2.2.1]: ../../releases/tag/v2.2.1
[2.2.2]: ../../releases/tag/v2.2.2
[2.2.3]: ../../releases/tag/v2.2.3
[3.0.0]: ../../releases/tag/v3.0.0
[3.0.1]: ../../releases/tag/v3.0.1
[4.0.0]: ../../releases/tag/v4.0.0
[4.0.1]: ../../releases/tag/v4.0.1
[4.0.2]: ../../releases/tag/v4.0.2
