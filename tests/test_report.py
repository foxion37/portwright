"""`portwright report`: ledger lesson tracking, the plain-language report, Lesson summaries and their check rules."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from portwright.contracts import ContractCatalog  # noqa: E402
from portwright.mcp import serve  # noqa: E402
from portwright.memory import MemoryLifecycle  # noqa: E402
from portwright.report import collect_report, lesson_summary, render_report_text  # noqa: E402
from portwright.status_page import render_status  # noqa: E402
from tests._v2 import write_service  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _launcher import cli_cmd, home_env, launcher_text  # noqa: E402

TODAY = date(2026, 12, 4)
KO = "벨셀 환경변수는 범위를 맞춰서 넣어요"
EN = "Vercel env: match the scope"


def lesson(home: Path, relative: str, *, service: str = "vercel", stamp: str = "2026-12-03", private: bool = False,
           summary: str | None = KO, summary_en: str | None = EN, extra: str = "") -> str:
    lines = ["---", f'date: "{stamp}"', f"service: {service}", 'service_version: "v1"', "status: active",
             f"distributable: {'false' if private else 'true'}"]
    if summary is not None:
        lines.append(f'summary: "{summary}"')
    if summary_en is not None:
        lines.append(f'summary_en: "{summary_en}"')
    if extra:
        lines.append(extra)
    lines += ["---", "## 진짜 원인", "범위가 달랐다", "", "## 해결", "범위를 맞춘다", ""]
    path = home / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return relative


def ledger(home: Path, rows: list[dict]) -> None:
    directory = home / "_sessions" / "2026-12-04" / "mini_claude-code_abc123"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "session.json").write_text(json.dumps({"id": "abc123", "host": "mini", "client": "claude-code"}), encoding="utf-8")
    with (directory / "ledger.jsonl").open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def row(day: date = TODAY, **fields: object) -> dict:
    return {"date": day.isoformat(), "ts": day.isoformat() + "T00:00:00Z", "service": "vercel", **fields}


def cli(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    merged = {key: value for key, value in os.environ.items() if key not in {"TYPESAFE_API_KEY", "LANG"}}
    merged.update(env)
    return subprocess.run([*cli_cmd(), *args], capture_output=True, text=True, env=merged)


class Home(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)


class ReportTextTests(Home):
    def test_an_empty_home_prints_one_line_in_each_language(self) -> None:
        report = collect_report(self.home, today=TODAY)
        self.assertEqual(report["tool_uses"], 0)
        self.assertEqual(render_report_text(report, "ko"), "아직 기록이 없습니다. 에이전트로 작업을 한 번 하면 여기에 결과가 쌓입니다.")
        self.assertEqual(render_report_text(report, "en"), "No activity yet. Use your agent once and results will show up here.")

    def test_report_has_exactly_the_documented_keys(self) -> None:
        self.assertEqual(set(collect_report(self.home, today=TODAY)), {
            "window_days", "tool_uses", "untracked", "lesson_reads", "lessons_used", "derive_needed",
            "new_lessons", "top_lessons", "services"})

    def test_rows_without_lesson_tracking_are_counted_and_noted_last(self) -> None:
        ledger(self.home, [row(), row(lessons=[], state="ready")])
        report = collect_report(self.home, today=TODAY)
        self.assertEqual((report["tool_uses"], report["untracked"], report["lesson_reads"]), (2, 1, 0))
        ko = render_report_text(report, "ko").splitlines()
        self.assertEqual(ko[0], "지난 7일 동안 에이전트가 도구를 쓰기 전에 Portwright 노트를 2번 확인했습니다.")
        self.assertEqual(ko[-1], "(이전 버전 기록 1건은 교훈 추적이 없습니다)")
        self.assertEqual(render_report_text(report, "en").splitlines()[-1], "(1 older record(s) have no lesson tracking)")

    def test_window_is_inclusive_of_both_ends(self) -> None:
        ledger(self.home, [row(TODAY), row(TODAY - timedelta(days=6)), row(TODAY - timedelta(days=7)), row(TODAY + timedelta(days=1))])
        self.assertEqual(collect_report(self.home, days=7, today=TODAY)["tool_uses"], 2)
        self.assertEqual(collect_report(self.home, days=1, today=TODAY)["tool_uses"], 1)

    def test_counts_reads_derives_and_new_lessons(self) -> None:
        one = lesson(self.home, "failures/2026-12-03-vercel-env-scope.md")
        two = lesson(self.home, "failures/2026-11-01-vercel-old.md", stamp="2026-11-01")
        lesson(self.home, "failures/_drafts/2026-12-04-vercel-draft.md", stamp="2026-12-04")
        lesson(self.home, "failures/_private/2026-12-02-vercel-mine.md", stamp="2026-12-02", private=True)
        ledger(self.home, [row(lessons=[one, two], state="ready"), row(lessons=[one], state="ready"),
                           row(lessons=[], state="derive-required", service="github")])
        report = collect_report(self.home, today=TODAY)
        self.assertEqual((report["tool_uses"], report["lesson_reads"], report["lessons_used"]), (3, 2, 2))
        self.assertEqual(report["derive_needed"], 1)
        self.assertEqual(report["new_lessons"], 2)  # the in-window tracked and private notes; not the old one, not the draft
        self.assertEqual(report["services"], [{"service": "vercel", "uses": 2}, {"service": "github", "uses": 1}])
        lines = render_report_text(report, "ko").splitlines()
        self.assertEqual(lines[1], "그중 2번은 예전에 겪은 실패의 교훈을 먼저 읽고 시작했습니다 (교훈 2개).")
        self.assertEqual(lines[2], "새로 배운 교훈 2개 · 절차를 새로 만든 경우 1번")

    def test_top_lessons_sort_by_reads_then_service_then_path(self) -> None:
        a = lesson(self.home, "failures/2026-12-01-zeta-a.md", service="zeta", summary="제타 하나", summary_en="Zeta one")
        b = lesson(self.home, "failures/2026-12-01-alpha-b.md", service="alpha", summary="알파 둘", summary_en="Alpha two")
        c = lesson(self.home, "failures/2026-12-01-alpha-a.md", service="alpha", summary="알파 하나", summary_en="Alpha one")
        d = lesson(self.home, "failures/2026-12-01-busy-a.md", service="busy", summary="많이 읽음", summary_en="Busy")
        ledger(self.home, [row(lessons=[a, b, c, d]), row(lessons=[a, b, c, d]), row(lessons=[d])])
        top = collect_report(self.home, today=TODAY)["top_lessons"]
        self.assertEqual([item["summary_en"] for item in top], ["Busy", "Alpha one", "Alpha two", "Zeta one"])
        self.assertEqual([item["reads"] for item in top], [3, 2, 2, 2])
        text = render_report_text(collect_report(self.home, today=TODAY), "ko")
        self.assertIn("미리 읽은 교훈:\n- 많이 읽음 (3번 읽음)\n- 알파 하나 (2번 읽음)", text)
        self.assertIn("Lessons read ahead:\n- Busy (read 3x)", render_report_text(collect_report(self.home, today=TODAY), "en"))

    def test_top_lessons_are_capped_at_five(self) -> None:
        paths = [lesson(self.home, f"failures/2026-12-01-svc{i}-x.md", service=f"svc{i}") for i in range(7)]
        ledger(self.home, [row(lessons=paths)])
        self.assertEqual(len(collect_report(self.home, today=TODAY)["top_lessons"]), 5)

    def test_a_missing_or_foreign_lesson_path_falls_back_to_its_name(self) -> None:
        ledger(self.home, [row(lessons=["failures/2026-12-01-gone-note.md", "../../etc/passwd.md"])])
        top = collect_report(self.home, today=TODAY)["top_lessons"]
        self.assertEqual({item["summary_en"] for item in top}, {"2026-12-01-gone-note", "passwd"})
        self.assertEqual({item["service"] for item in top}, {"unknown"})

    def test_a_summary_that_trips_local_screening_is_redacted(self) -> None:
        path = lesson(self.home, "failures/2026-12-01-vercel-mail.md", summary="ops@example.com 계정으로 로그인해요", summary_en="Log in as ops@example.com")
        ledger(self.home, [row(lessons=[path])])
        (item,) = collect_report(self.home, today=TODAY)["top_lessons"]
        self.assertEqual((item["summary_ko"], item["summary_en"]), ("[redacted]", "[redacted]"))

    def test_private_lessons_show_here_but_are_masked_when_asked(self) -> None:
        path = lesson(self.home, "failures/_private/2026-12-02-vercel-mine.md", private=True,
                      summary="ㅇㅇㅇ 프로젝트는 aaa@bbb.com 계정으로 써요", summary_en="Project X: use aaa@bbb.com")
        ledger(self.home, [row(lessons=[path])])
        report = collect_report(self.home, today=TODAY)
        self.assertTrue(report["top_lessons"][0]["private"])
        self.assertIn("- ㅇㅇㅇ 프로젝트는 aaa@bbb.com 계정으로 써요 (1번 읽음)", render_report_text(report, "ko"))
        self.assertIn("- 비공개 교훈 (1번 읽음)", render_report_text(report, "ko", show_private=False))
        masked = render_report_text(report, "en", show_private=False)
        self.assertIn("- private lesson (read 1x)", masked)
        self.assertNotIn("aaa@bbb.com", masked)


class LessonSummaryTests(unittest.TestCase):
    def test_prefers_the_requested_language_then_the_other_then_root_cause_then_stem(self) -> None:
        meta = {"summary": KO, "summary_en": EN}
        self.assertEqual(lesson_summary(meta, "", "ko"), KO)
        self.assertEqual(lesson_summary(meta, "", "en"), EN)
        self.assertEqual(lesson_summary({"summary": KO}, "", "en"), KO)
        self.assertEqual(lesson_summary({"summary_en": EN}, "", "ko"), EN)
        body = "## 진짜 원인\n" + "가" * 100 + "\n둘째 줄\n"
        self.assertEqual(lesson_summary({}, body, "ko"), "가" * 80)
        self.assertEqual(lesson_summary({"summary": "  "}, "## 해결\n없음\n", "ko", stem="the-stem"), "the-stem")


class CheckRuleTests(Home):
    def issues(self, relative: str) -> dict[str, str]:
        report = ContractCatalog(self.home).validate_workspace()
        (note,) = [result for result in report.results if result.relative_path == relative]
        return {issue.field: issue.message for issue in note.issues}

    def test_a_tracked_lesson_needs_both_summaries(self) -> None:
        both = lesson(self.home, "failures/2026-12-03-vercel-ok.md")
        none = lesson(self.home, "failures/2026-12-03-vercel-none.md", summary=None, summary_en=None)
        only = lesson(self.home, "failures/2026-12-03-vercel-ko.md", summary_en=None)
        self.assertEqual(self.issues(both), {})
        self.assertEqual(set(self.issues(none)), {"summary", "summary_en"})
        self.assertEqual(set(self.issues(only)), {"summary_en"})
        self.assertIn("missing", self.issues(only)["summary_en"])

    def test_length_limits_count_characters(self) -> None:
        fits = lesson(self.home, "failures/2026-12-03-vercel-fits.md", summary="가" * 60, summary_en="e" * 50)
        long_ko = lesson(self.home, "failures/2026-12-03-vercel-longko.md", summary="가" * 61)
        long_en = lesson(self.home, "failures/2026-12-03-vercel-longen.md", summary_en="e" * 51)
        self.assertEqual(self.issues(fits), {})
        self.assertEqual(set(self.issues(long_ko)), {"summary"})
        self.assertEqual(set(self.issues(long_en)), {"summary_en"})

    def test_a_block_scalar_is_not_a_single_line(self) -> None:
        path = self.home / "failures" / "2026-12-03-vercel-block.md"
        lesson(self.home, "failures/2026-12-03-vercel-block.md", summary=None)
        path.write_text(path.read_text(encoding="utf-8").replace("---\n## 진짜", "summary: |\n  한 줄\n  두 줄\n---\n## 진짜", 1), encoding="utf-8")
        self.assertIn("summary", self.issues("failures/2026-12-03-vercel-block.md"))

    def test_distributable_summaries_are_screened_and_never_echoed(self) -> None:
        bad = lesson(self.home, "failures/2026-12-03-vercel-mail.md", summary="ops@example.com 계정으로 로그인해요")
        found = self.issues(bad)
        self.assertEqual(set(found), {"summary"})
        self.assertNotIn("ops@example.com", found["summary"])

    def test_private_lessons_are_only_format_checked_when_the_fields_exist(self) -> None:
        bare = lesson(self.home, "failures/_private/2026-12-03-vercel-bare.md", private=True, summary=None, summary_en=None)
        mail = lesson(self.home, "failures/_private/2026-12-03-vercel-mail.md", private=True,
                      summary="ㅇㅇㅇ 프로젝트는 aaa@bbb.com 계정으로 써요", summary_en="Project X: use aaa@bbb.com")
        long = lesson(self.home, "failures/_private/2026-12-03-vercel-long.md", private=True, summary="가" * 61)
        self.assertEqual(self.issues(bare), {})
        self.assertEqual(self.issues(mail), {})
        self.assertEqual(set(self.issues(long)), {"summary"})

    def test_drafts_and_the_runtime_catalog_do_not_require_summaries(self) -> None:
        lesson(self.home, "failures/_drafts/2026-12-03-vercel-draft.md", summary=None, summary_en=None, private=True)
        write_service(self.home, "vercel")
        old = lesson(self.home, "failures/2026-12-03-vercel-none.md", summary=None, summary_en=None)
        self.assertTrue(all(result.ok for result in ContractCatalog(self.home).notes("failure")))
        self.assertIn("summary", self.issues(old))


class PreflightSurfaceTests(Home):
    def setUp(self) -> None:
        super().setUp()
        write_service(self.home, "vercel")
        lesson(self.home, "failures/2026-12-03-vercel-env-scope.md")

    def test_preflight_prints_the_summary_under_each_active_lesson_in_the_users_language(self) -> None:
        ko = cli("preflight", "vercel", "--home", str(self.home), LANG="ko_KR.UTF-8").stdout.splitlines()
        en = cli("preflight", "vercel", "--home", str(self.home), LANG="en_US.UTF-8").stdout.splitlines()
        index = ko.index("  - failures/2026-12-03-vercel-env-scope.md")
        self.assertEqual(ko[index + 1], f"  → {KO}")
        self.assertEqual(en[en.index("  - failures/2026-12-03-vercel-env-scope.md") + 1], f"  → {EN}")

    def test_preflight_records_state_and_lessons_for_the_report(self) -> None:
        self.assertEqual(cli("preflight", "vercel", "--home", str(self.home)).returncode, 0)
        self.assertEqual(cli("preflight", "github", "--home", str(self.home)).returncode, 0)
        rows = [json.loads(line) for path in (self.home / "_sessions").rglob("ledger.jsonl")
                for line in path.read_text(encoding="utf-8").splitlines()]
        by_service = {r["service"]: r for r in rows}
        self.assertEqual(by_service["vercel"]["lessons"], ["failures/2026-12-03-vercel-env-scope.md"])
        self.assertEqual(by_service["vercel"]["state"], "ready")
        self.assertEqual((by_service["github"]["state"], by_service["github"]["lessons"]), ("derive-required", []))
        report = json.loads(cli("report", "--home", str(self.home), "--json").stdout)
        self.assertEqual((report["tool_uses"], report["untracked"], report["lesson_reads"], report["derive_needed"]), (2, 0, 1, 1))
        self.assertEqual(report["top_lessons"][0]["summary_ko"], KO)

    def test_report_cli_reads_in_plain_words(self) -> None:
        self.assertEqual(cli("report", "--home", str(self.home), "--lang", "ko").stdout.strip(),
                         "아직 기록이 없습니다. 에이전트로 작업을 한 번 하면 여기에 결과가 쌓입니다.")
        cli("preflight", "vercel", "--home", str(self.home))
        out = cli("report", "--home", str(self.home), "--lang", "ko").stdout
        self.assertTrue(out.startswith("지난 7일 동안 에이전트가 도구를 쓰기 전에 Portwright 노트를 1번 확인했습니다."))
        self.assertEqual(cli("report", "--home", str(self.home), "--days", "91").returncode, 2)
        self.assertTrue(cli("report", "--home", str(self.home), LANG="ko_KR.UTF-8").stdout.startswith("지난 7일"))
        self.assertTrue(cli("report", "--home", str(self.home), LANG="en_US.UTF-8").stdout.startswith("In the last 7 days"))


class McpAndPageTests(Home):
    def setUp(self) -> None:
        super().setUp()
        self.private = lesson(self.home, "failures/_private/2026-12-02-vercel-mine.md", private=True,
                              summary="ㅇㅇㅇ 프로젝트는 aaa@bbb.com 계정으로 써요", summary_en="Project X: use aaa@bbb.com")
        self.public = lesson(self.home, "failures/2026-12-03-vercel-env-scope.md")
        today = date.today()
        ledger(self.home, [row(today, lessons=[self.private, self.public], state="ready")])

    def call(self, **arguments: object) -> dict:
        import io

        requests = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "report", "arguments": arguments}}]
        stdout = io.StringIO()
        serve(self.home, stdin=io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n"), stdout=stdout)
        replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertIn("report", [tool["name"] for tool in replies[0]["result"]["tools"]])
        return replies[1]["result"]

    def test_mcp_report_hides_private_summaries_by_default(self) -> None:
        result = self.call()
        self.assertFalse(result["isError"])
        self.assertIn("private lesson", result["content"][0]["text"])
        self.assertNotIn("aaa@bbb.com", json.dumps(result))
        private = [item for item in result["structuredContent"]["top_lessons"] if item["private"]]
        self.assertEqual([(i["summary_ko"], i["summary_en"]) for i in private], [("", "")])
        public = [item for item in result["structuredContent"]["top_lessons"] if not item["private"]]
        self.assertEqual(public[0]["summary_en"], EN)

    def test_mcp_report_shows_private_summaries_only_when_asked(self) -> None:
        result = self.call(include_private=True, days=30)
        self.assertIn("Project X: use aaa@bbb.com", result["content"][0]["text"])
        self.assertIn("Project X: use aaa@bbb.com", json.dumps(result["structuredContent"], ensure_ascii=False))

    def test_mcp_report_rejects_bad_arguments(self) -> None:
        import io

        for arguments in ({"days": 0}, {"days": 91}, {"days": True}, {"include_private": "yes"}):
            request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "report", "arguments": arguments}}
            stdout = io.StringIO()
            serve(self.home, stdin=io.StringIO(json.dumps(request) + "\n"), stdout=stdout)
            self.assertIn("error", json.loads(stdout.getvalue()), arguments)

    def test_status_page_leads_with_the_lessons_section_and_escapes_summaries(self) -> None:
        lesson(self.home, "failures/2026-12-03-vercel-xss.md", summary="<b>굵게</b> 하지 마요", summary_en="No <b>")
        ledger(self.home, [row(date.today(), lessons=["failures/2026-12-03-vercel-xss.md"], state="ready")])
        english = render_status(self.home)
        self.assertLess(english.index("<h2>Lessons read ahead</h2>"), english.index("<h2>Summary</h2>"))
        self.assertIn("<th>Lesson</th><th>Service</th><th>Reads</th>", english)
        self.assertIn("No &lt;b&gt;", english)
        self.assertNotIn("No <b>", english)
        page = render_status(self.home, lang="ko")
        self.assertLess(page.index("미리 읽은 교훈"), page.index("<h2>요약</h2>"))
        self.assertIn("<th>교훈</th><th>서비스</th><th>읽은 횟수</th>", page)
        self.assertIn("ㅇㅇㅇ 프로젝트는 aaa@bbb.com 계정으로 써요", page)  # private summaries stay visible on this machine
        self.assertIn("&lt;b&gt;굵게&lt;/b&gt; 하지 마요", page)
        self.assertNotIn("<b>굵게", page)


class DraftSummaryTests(Home):
    """`memory draft` lessons start with summary placeholders; promotion lands only notes that pass `check`."""

    def draft(self, *, distributable: bool = True, summary: str | None = KO, summary_en: str | None = EN) -> Path:
        path = MemoryLifecycle(self.home).create_lesson_draft("vercel", "env-scope").path
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"(?m)^summary(_en)?: .*\n", "", text)
        extra = "".join(f'{key}: "{value}"\n' for key, value in (("summary", summary), ("summary_en", summary_en)) if value is not None)
        text = text.replace("status: active\n", f"status: active\n{extra}", 1)
        text = text.replace("distributable: false", f"distributable: {'true' if distributable else 'false'}")
        text = re.sub(r"<TODO[^>]*>", "filled", text).replace("unconfirmed", "stale token")
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_lesson_draft_template_carries_both_summary_placeholders(self) -> None:
        path = MemoryLifecycle(self.home).create_lesson_draft("vercel", "env-scope").path
        text = path.read_text(encoding="utf-8")
        self.assertRegex(text, r'(?m)^summary: "<TODO [^>]*>"$')
        self.assertRegex(text, r'(?m)^summary_en: "<TODO [^>]*>"$')

    def test_promotion_is_blocked_while_only_the_summary_placeholders_remain(self) -> None:
        path = MemoryLifecycle(self.home).create_lesson_draft("vercel", "env-scope").path
        lines = [line if line.startswith("summary") else re.sub(r"<TODO[^>]*>", "filled", line)
                 for line in path.read_text(encoding="utf-8").replace("unconfirmed", "stale token").splitlines(keepends=True)]
        path.write_text("".join(lines), encoding="utf-8")
        result = MemoryLifecycle(self.home).promote(path)
        self.assertFalse(result.promoted)
        self.assertTrue(path.exists())
        self.assertEqual({issue.field for issue in result.issues}, {"draft"})

    def test_a_public_lesson_without_summaries_cannot_be_promoted(self) -> None:
        path = self.draft(summary=None, summary_en=None)
        result = MemoryLifecycle(self.home).promote(path)
        self.assertFalse(result.promoted)
        self.assertEqual({issue.field for issue in result.issues}, {"summary", "summary_en"})
        self.assertTrue(path.exists())

    def test_promoted_public_lesson_passes_check_and_over_long_or_leaky_ones_do_not(self) -> None:
        for summary in ("가" * 61, "ops@example.com 계정으로 써요"):
            with self.subTest(summary=summary[:8]):
                path = self.draft(summary=summary)
                result = MemoryLifecycle(self.home).promote(path)
                self.assertFalse(result.promoted)
                self.assertEqual({issue.field for issue in result.issues}, {"summary"})
                path.unlink()
        result = MemoryLifecycle(self.home).promote(self.draft())
        self.assertTrue(result.promoted, result.issues)
        self.assertEqual(result.path.parent, self.home.resolve() / "failures")
        self.assertTrue(ContractCatalog(self.home).validate_workspace().ok)

    def test_a_private_lesson_may_omit_summaries_but_a_present_one_must_fit(self) -> None:
        bare = MemoryLifecycle(self.home).promote(self.draft(distributable=False, summary=None, summary_en=None))
        self.assertTrue(bare.promoted, bare.issues)
        self.assertEqual(bare.path.parent, self.home.resolve() / "failures" / "_private")
        self.assertTrue(ContractCatalog(self.home).validate_workspace().ok)
        bare.path.unlink()
        long = MemoryLifecycle(self.home).promote(self.draft(distributable=False, summary_en="e" * 51))
        self.assertFalse(long.promoted)
        self.assertEqual({issue.field for issue in long.issues}, {"summary_en"})


if __name__ == "__main__":
    unittest.main()
