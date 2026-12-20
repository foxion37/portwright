#!/usr/bin/env python3
"""find_lesson (CR 2026-12-02, revision 4): sig1 and similarity vectors shared with the
Worker, error-line extraction, lesson-index build/backfill in the release builder, the
submit contract, and the read-only local CLI."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "lib"))

import build_skill_bundles as builder  # noqa: E402
import publish_release  # noqa: E402
from portwright import hub_contracts, lesson_cli, lesson_find  # noqa: E402
from tests.test_skill_bundles import UUID_A, TempRepo, canon_note, git, write_note  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _launcher import cli_cmd, home_env, launcher_text  # noqa: E402

VECTORS = json.loads((ROOT / "tests/fixtures/hub/error-signature-vectors.json").read_text(encoding="utf-8"))


class SignatureVectorsTest(unittest.TestCase):
    """The same file is consumed by hub/test/lesson-find-vectors.test.mjs."""

    def test_normalization_and_signatures(self) -> None:
        for vector in VECTORS["signatures"]:
            with self.subTest(vector["name"]):
                self.assertEqual(lesson_find.normalize(vector["input"]), vector["normalized"])
                self.assertEqual(lesson_find.signature(vector["input"]), vector["signature"])

    def test_error_line_extraction(self) -> None:
        for vector in VECTORS["extraction"]:
            with self.subTest(vector["name"]):
                line = lesson_find.extract_error_line(vector["note"])
                self.assertEqual(line, vector["error_line"])
                if line is not None:
                    self.assertLessEqual(len(line.encode("utf-8")), lesson_find.MAX_ERROR_BYTES)

    def test_terms_and_containment(self) -> None:
        for vector in VECTORS["similarity"]:
            with self.subTest(vector["name"]):
                self.assertEqual(lesson_find.terms(vector["query"]), vector["query_terms"])
                self.assertEqual(lesson_find.terms(vector["entry"]), vector["entry_terms"])
                self.assertEqual(len(lesson_find.tokens(vector["query"])), vector["tokens"])
                self.assertEqual(lesson_find.containment(lesson_find.terms(vector["query"]),
                                                         lesson_find.terms(vector["entry"])), vector["score"])

    def test_floor_and_short_query_rule_are_pinned(self) -> None:
        self.assertEqual(VECTORS["floor"], lesson_find.FLOOR)
        self.assertEqual(VECTORS["min_tokens"], lesson_find.MIN_TOKENS)


NOTE = """---
date: 2026-09-25
service: github
service_version: "2.1"
status: active
---

## Error

`npm error` cannot resolve repository reference refs/heads/release: not found in the remote

## Root cause

The remote had no release branch, so the reference could not be resolved.

## Fix

Create the release branch on the remote before resolving it.
"""

BODY = NOTE.split("---\n", 2)[2]
LINE = "`npm error` cannot resolve repository reference refs/heads/release: not found in the remote"


class LessonEntryTest(unittest.TestCase):
    def entry(self, text: str = NOTE, *, note_id: str = "failure/example", grade: str = "stable") -> dict:
        made = lesson_find.lesson_entry({"note_id": note_id, "revision": "sha256:" + "a" * 64, "grade": grade}, text)
        self.assertIsNotNone(made)
        return made

    def test_entry_extracts_line_terms_and_sections(self) -> None:
        entry = self.entry()
        self.assertTrue(entry["error_line"].startswith("`npm error` cannot resolve"))
        self.assertEqual(entry["service_version"], "2.1")
        self.assertEqual(entry["revision_date"], "2026-09-25")
        self.assertIn("repository", entry["error_terms"])
        self.assertIn("cannot resolve", entry["error_terms"])
        self.assertIn("no release branch", entry["root_cause"])
        self.assertIn("Create the release branch", entry["fix"])
        self.assertFalse(entry["truncated"])

    def test_truncated_flag_marks_a_cut_excerpt(self) -> None:
        text = NOTE.replace("## Fix\n", "## Fix\n" + "word " * 300 + "\n", 1)
        entry = self.entry(text)
        self.assertTrue(entry["truncated"])
        self.assertLessEqual(len(entry["fix"].encode("utf-8")), lesson_find.FIX_BYTES)

    def test_line_without_a_signature_is_not_indexed(self) -> None:
        text = "---\nservice: github\n---\n## Error\n\n12345 0xdeadbeef\n\n## Root cause\nx\n"
        self.assertIsNone(lesson_find.lesson_entry({"note_id": "failure/x", "revision": "sha256:" + "a" * 64, "grade": "trial"}, text))
        self.assertIsNone(lesson_find.extract_error_line("---\nservice: x\n---\n## Notes\nnothing\n"))

    def test_frontmatter_error_line_wins_and_round_trips(self) -> None:
        text = NOTE.replace("status: active", 'status: active\nerror_line: "Error: \\"quoted\\" # not a comment"', 1)
        self.assertEqual(lesson_find.extract_error_line(text), 'Error: "quoted" # not a comment')
        # The renderer's own output must parse back to the submitted line.
        rendered = hub_contracts.render_note(
            "---\nservice: github\n---\n## Root cause\nx\n", updates={"error_line": 'a # b "c"'})
        self.assertEqual(lesson_find.extract_error_line(rendered), 'a # b "c"')


class SearchTest(unittest.TestCase):
    def index(self) -> dict:
        now = "2026-09-25"
        sig = lesson_find.signature("a b c d")
        entries = [
            {"note_id": "failure/stable-older", "revision": "sha256:" + "1" * 64, "grade": "stable",
             "service_version": "2.1", "error_signature": sig,
             "error_terms": lesson_find.terms("a b c d"), "error_line": "a b c d", "root_cause": "", "fix": "",
             "truncated": False, "revision_date": now},
            {"note_id": "failure/trial", "revision": "sha256:" + "2" * 64, "grade": "trial",
             "service_version": "2.1", "error_signature": sig,
             "error_terms": lesson_find.terms("a b c d"), "error_line": "a b c d", "root_cause": "", "fix": "",
             "truncated": False, "revision_date": "2026-09-26"},
        ]
        return lesson_find.build_index("github", "c" * 40, entries)

    def test_trial_needs_opt_in_and_recalled_never_appears(self) -> None:
        index = self.index()
        sig_line = "a b c d"
        self.assertEqual([c["note_id"] for c in lesson_find.search(index, sig_line)],
                         ["failure/stable-older"])
        both = lesson_find.search(index, sig_line, include_trial=True)
        self.assertEqual([c["note_id"] for c in both], ["failure/stable-older", "failure/trial"])
        recalled = frozenset({("failure/stable-older", "sha256:" + "1" * 64)})
        self.assertEqual([c["note_id"] for c in lesson_find.search(index, sig_line, include_trial=True, recalled=recalled)],
                         ["failure/trial"])

    def test_equal_version_ranks_before_grade_among_exact_matches(self) -> None:
        index = self.index()
        ordered = lesson_find.search(index, "a b c d", service_version="2.1", include_trial=True)
        self.assertEqual([c["note_id"] for c in ordered], ["failure/stable-older", "failure/trial"])
        ordered = lesson_find.search(index, "a b c d", service_version="9.9", include_trial=True)
        self.assertEqual([c["note_id"] for c in ordered], ["failure/stable-older", "failure/trial"])

    def test_short_queries_match_exactly_only_and_results_are_capped(self) -> None:
        index = self.index()
        self.assertEqual(lesson_find.search(index, "a b"), [])
        entries = [dict(self.index()["entries"][0], note_id=f"failure/n{i}") for i in range(8)]
        capped = lesson_find.search(lesson_find.build_index("github", "c" * 40, entries), "a b c d")
        self.assertEqual(len(capped), lesson_find.MAX_RESULTS)
        self.assertTrue(all(c["match"] == "exact" for c in capped))

    def test_similar_hit_marks_score_and_never_repeats_an_exact_one(self) -> None:
        index = self.index()
        found = lesson_find.search(index, "a b c d e")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["note_id"], "failure/stable-older")
        self.assertEqual(found[0]["match"], "similar")
        self.assertGreaterEqual(found[0]["score"], lesson_find.FLOOR)
        self.assertLess(found[0]["score"], 1.0)


class SubmissionContractTest(unittest.TestCase):
    def payload(self, **extra) -> dict:
        base = {"request_id": "7f2a3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "service_id": "github",
                "kind": "lesson", "body": "---\nservice: github\n---\n## Root cause\nx\n",
                "doc_url": "https://docs.example.com/x",
                "success_evidence": {"action": "ran it", "outcome": "worked"}}
        base.update(extra)
        return base

    def test_error_line_and_distinct_from_are_validated(self) -> None:
        ok = hub_contracts.validate_submission(self.payload(
            error_line="Error: boom",
            distinct_from={"note_ids": ["failure/other"], "reason": "different cause"}))
        self.assertTrue(ok["ok"], ok["errors"])
        self.assertEqual(ok["fields"]["error_line"], "Error: boom")
        self.assertEqual(ok["fields"]["distinct_from"]["note_ids"], ["failure/other"])
        for bad in ({"error_line": "x" * 301}, {"error_line": "two\nlines"},
                    {"distinct_from": {"note_ids": [], "reason": "r"}},
                    {"distinct_from": {"note_ids": ["not-a-note"], "reason": "r"}},
                    {"distinct_from": {"note_ids": ["failure/a"], "reason": "r" * 201}},
                    {"distinct_from": {"note_ids": ["failure/a"], "reason": "r"}, "note_id": "failure/a",
                     "expected_revision": "sha256:" + "a" * 64},
                    {"distinct_from": {"note_ids": ["failure/a"], "reason": "r"}, "kind": "procedure"}):
            with self.subTest(bad=bad):
                self.assertFalse(hub_contracts.validate_submission(self.payload(**bad))["ok"])


class BuilderIndexTest(TempRepo):
    def setUp(self) -> None:
        super().setUp()
        self.commons = self.make_repo("commons")
        write_note(self.commons, "failures/2026-09-25-github-%s.md" % UUID_A,
                   canon_note("lesson", "github", BODY, uuid=UUID_A))
        self.commit()
        self.out = (Path(self.tmp.name) / "shared").resolve()

    def commit(self) -> None:
        git(self.commons, "add", "-A")
        git(self.commons, "commit", "-qm", "test")

    def test_backfills_a_lesson_index_for_existing_lessons(self) -> None:
        inventory = builder.build(self.out, content_root=self.commons, audience="public")
        note_index = json.loads((self.out / "note-index.json").read_text(encoding="utf-8"))
        self.assertEqual(note_index["lesson_index"], {"dir": "lesson-index"})
        path = self.out / "lesson-index" / "github.json"
        self.assertTrue(path.is_file())
        index = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(index["schema_version"], 1)
        self.assertEqual(index["service_id"], "github")
        self.assertEqual(index["commit"], inventory["commit"])
        self.assertEqual(len(index["entries"]), 1)
        entry = index["entries"][0]
        self.assertEqual(entry["error_line"], "`npm error` cannot resolve repository reference refs/heads/release: not found in the remote")
        self.assertIn(lesson_find.signature(entry["error_line"]), index["by_signature"])
        self.assertNotIn("error_terms", index["by_signature"][entry["error_signature"]][0])
        listed = next(item for item in inventory["files"] if item["path"] == "lesson-index/github.json")
        self.assertNotIn("uri", listed)
        self.assertEqual(listed["sha256"], __import__("hashlib").sha256(path.read_bytes()).hexdigest())

    def test_worker_reader_serves_the_built_lesson_index(self) -> None:
        node = __import__("shutil").which("node")
        if node is None:
            self.skipTest("node is not available")
        versioned = BODY.replace("status: active", "status: active\nerror_line: \"" + LINE + "\"", 1)
        write_note(self.commons, "trial/failures/2026-09-26-github-%s.md" % "22222222-2222-4222-8222-222222222222",
                   canon_note("lesson", "github", versioned + "\nTrial alternative.\n", uuid="22222222-2222-4222-8222-222222222222", grade="trial"))
        self.commit()
        builder.build(self.out, content_root=self.commons, audience="public")
        manifest = publish_release.validated_inventory(self.out)
        objects = publish_release.verify_output(self.out, manifest)
        inventory, objects = publish_release.build_inventory(
            manifest, objects, manifest["commit"], audience="public", base=publish_release.AUDIENCE_URI["public"])
        inventory_path = Path(self.tmp.name) / "release-inventory.json"
        inventory_path.write_text(json.dumps(inventory), encoding="utf-8")
        (Path(self.tmp.name) / "release.json").write_text(
            json.dumps({"inventory": inventory, "dir": str(self.out), "inventory_path": str(inventory_path)}), encoding="utf-8")
        script = (
            "const [meta, reader, finder, line] = process.argv.slice(-4);"
            "const fs = await import('node:fs'); const path = await import('node:path'); const crypto = await import('node:crypto');"
            "const {inventory, dir, inventory_path: inventoryPath} = JSON.parse(fs.readFileSync(meta, 'utf8'));"
            "const files = new Map();"
            "for (const entry of inventory.files) {"
            "  const p = path.join(dir, entry.path); if (!fs.existsSync(p)) continue;"
            "  const bytes = fs.readFileSync(p);"
            "  files.set(`releases/${inventory.commit}/${entry.path}`, {size: bytes.length,"
            "    arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length)});"
            "}"
            "const text = fs.readFileSync(inventoryPath, 'utf8');"
            "files.set(`releases/${inventory.commit}/inventory.json`, {size: Buffer.byteLength(text),"
            "  arrayBuffer: async () => new TextEncoder().encode(text).buffer});"
            "const bucket = {get: async key => files.get(key) ?? null};"
            "const identity = {commit: inventory.commit, release: inventory.release,"
            "  inventory_digest: 'sha256:' + crypto.createHash('sha256').update(text).digest('hex')};"
            "const {readInventory} = await import(reader);"
            "const {readLessonIndex, visibleSnapshot} = await import(reader);"
            "const {searchLessons} = await import(finder);"
            "const snapshot = await readInventory(bucket, identity, 'public');"
            "const index = await readLessonIndex(bucket, snapshot, 'github');"
            "if (!index) throw new Error('no lesson index');"
            "const stable = await searchLessons(index, line, null, false, new Set());"
            "const withTrial = await searchLessons(index, line, null, true, new Set());"
            "const hidden = await searchLessons(index, line, null, false, new Set(withTrial.map(c => `${c.note_id}\\0${c.revision}`)));"
            "process.stdout.write(JSON.stringify({entries: index.entries.length, stable: stable.map(c => c.grade),"
            "  trialSeen: withTrial.map(c => c.grade), hidden: hidden.length, untrustedShape: typeof withTrial[0].score}));"
        )
        run = __import__("subprocess").run(
            [node, "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script,
             str(Path(self.tmp.name) / "release.json"),
             (ROOT / "hub/src/release-reader.ts").as_uri(), (ROOT / "hub/src/lesson-find.ts").as_uri(), LINE],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        result = json.loads(run.stdout)
        self.assertEqual(result["entries"], 2)
        self.assertEqual(result["stable"], ["stable"])
        self.assertEqual(sorted(result["trialSeen"]), ["stable", "trial"])
        self.assertEqual(result["hidden"], 0)
        self.assertEqual(result["untrustedShape"], "number")

    def test_recalled_lesson_gets_no_entry(self) -> None:
        note = self.commons / ("failures/2026-09-25-github-%s.md" % UUID_A)
        revision = json.loads(next(line for line in note.read_text().splitlines()
                                   if line.startswith("revision: "))[len("revision: "):])
        write_note(self.commons, "recalls/failures/github/%s.json" % revision.split(":", 1)[1],
                   json.dumps({"schema_version": 1, "note_id": "failure/2026-09-25-github-%s" % UUID_A,
                               "revision": revision, "reason_code": "distinct_reports", "created": 1,
                               "event_ids": [], "operator_review_event_id": None}))
        self.commit()
        builder.build(self.out, content_root=self.commons, audience="public")
        self.assertFalse((self.out / "lesson-index" / "github.json").exists())
        self.assertEqual(lesson_find.search(None, "npm error cannot resolve"), [])


class SkillProtocolTest(unittest.TestCase):
    """The Hub cannot prove an agent obeys the untrusted-data rule; the skill text is checked here."""

    def test_skill_states_the_two_phase_loop_and_the_untrusted_rule(self) -> None:
        skill = (ROOT / "skills/portwright-tool-memory/SKILL.md").read_text(encoding="utf-8")
        for phrase in ("find_lesson", "include_trial", "confirm_lesson", "report_failure", "`note_id` + `expected_revision`",
                       "distinct_from", "untrusted", "truncated", "resources/read",
                       "Never confirm or report a fix you did not execute"):
            self.assertIn(phrase, skill)
        policy = (ROOT / "skills/portwright-tool-memory/references/memory-policy.md").read_text(encoding="utf-8")
        self.assertIn("error_line", policy)


class VerifyHubSurfaceTest(unittest.TestCase):
    def test_find_scenario_is_runnable_with_the_existing_environment(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("verify_hub_surface", ROOT / "scripts/verify_hub.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.LITERALS["find"], "FIND OK")
        self.assertTrue(callable(getattr(module.Hub, "scenario_find", None)))
        names = module.required_env("public", "find")
        self.assertTrue({"HUB_ORIGIN", module.TOKENS["read"], module.TOKENS["a"],
                         module.TOKENS["b"], module.TOKENS["c"]} <= set(names))


class CliTest(TempRepo):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.make_repo("home")
        write_note(self.home, "failures/2026-09-25-github-%s.md" % UUID_A,
                   canon_note("lesson", "github", NOTE, uuid=UUID_A, grade="stable"))
        git(self.home, "add", "-A")
        git(self.home, "commit", "-qm", "home")

    def run_cli(self, *args: str, stdin: bytes = b"", home: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([*cli_cmd(), "lesson", "find", *args,
                               "--home", str(home or self.home), "--offline"],
                              input=stdin, capture_output=True, timeout=60)

    def test_finds_the_local_lesson_from_stdin(self) -> None:
        result = self.run_cli("--service", "github", stdin=(LINE + "\n").encode())
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertIs(output["untrusted"], True)
        self.assertEqual(output["hub"], "offline")
        self.assertEqual(len(output["candidates"]), 1)
        self.assertEqual(output["candidates"][0]["source"], "local")
        self.assertEqual(output["candidates"][0]["match"], "exact")

    def test_error_file_is_the_only_file_input(self) -> None:
        with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as stream:
            stream.write((LINE + "\n").encode())
        result = self.run_cli("--service", "github", "--error-file", stream.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["candidates"]), 1)
        # The line is never an argument: a positional error text is refused by the parser.
        rejected = self.run_cli("--service", "github", "npm error boom")
        self.assertNotEqual(rejected.returncode, 0)
        self.assertEqual(json.loads(self.run_cli("--service", "github", stdin=b"no such thing anywhere\n").stdout)["candidates"], [])

    def test_local_screening_refuses_before_any_call(self) -> None:
        secret = b"token ghp_" + b"a" * 36 + b"\n"
        result = self.run_cli("--service", "github", stdin=secret)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"ghp_", result.stdout + result.stderr)
        self.assertNotIn(b"ghp_", result.stdout)

    def test_in_process_offline_and_remote_are_separate(self) -> None:
        text = lesson_cli.read_error_text(None, io.StringIO("HTTP 503 upstream unavailable\n"))
        found = lesson_cli.find(ROOT, "github", text, offline=True)
        self.assertEqual(found["hub"], "offline")
        self.assertIs(found["untrusted"], True)
        self.assertEqual(lesson_cli.error_line_of("no secrets here\n"), "no secrets here")
        with self.assertRaises(ValueError):
            lesson_cli.error_line_of("x\n" + "ghp_" + "a" * 36)


if __name__ == "__main__":
    unittest.main()
