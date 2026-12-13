"""정적 사이트 내보내기·파이프라인 스크립트·클라이언트 필터 테스트."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pipeline  # noqa: E402
from joblens import api  # noqa: E402
from joblens.models import Job  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.static_export import MockSummaryError, export_jobs, load_boards  # noqa: E402
from joblens.store import InMemoryStore  # noqa: E402
from test_pipeline import raw_job  # noqa: E402


def done(i, provider="gemini", tags=("aws",), level="intern", title="Cloud Intern", company="Acme"):
    return Job(
        f"id{i}",
        "greenhouse",
        company,
        title,
        "Seoul",
        f"https://x/{i}",
        "SECRET BODY TEXT",
        posted_at=f"2026-12-{i:02d}",
        status="done",
        summary=["가", "나", "다"],
        tags=list(tags),
        experience_level=level,
        llm_provider=provider,
        llm_model="m",
    )


class Boards(unittest.TestCase):
    def test_load_with_comments_and_dedupe(self):
        self.assertEqual(
            load_boards("# c\nstripe\n\ndatabricks # 주석\nstripe\n"), ["stripe", "databricks"]
        )

    def test_bad_names_and_empty_are_errors(self):
        for bad in ("../evil\n", "a b\n", "# only comment\n", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                load_boards(bad)


class Export(unittest.TestCase):
    def test_public_fields_only_and_no_body(self):
        s = InMemoryStore()
        s.put(done(1))
        data = export_jobs(s, "2026-12-12T00:00:00Z")
        self.assertEqual(data["count"], 1)
        self.assertEqual(set(data["jobs"][0]), set(api.PUBLIC_FIELDS))
        self.assertNotIn("SECRET BODY TEXT", json.dumps(data))

    def test_mock_is_refused_unless_allowed(self):
        s = InMemoryStore()
        s.put(done(1, provider="mock"))
        with self.assertRaises(MockSummaryError):
            export_jobs(s, "t")
        self.assertTrue(export_jobs(s, "t", allow_mock=True)["mock"])

    def test_only_done_jobs_are_exported(self):
        s = InMemoryStore()
        s.put(done(1))
        for st in ("pending", "failed", "closed"):
            j = done(2)
            j.job_id, j.status = "x" + st, st
            s.put(j)
        self.assertEqual(export_jobs(s, "t")["count"], 1)


class PipelineScript(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.boards = os.path.join(self.d, "boards.txt")
        with open(self.boards, "w", encoding="utf-8") as f:
            f.write("acme\n")
        self.args = SimpleNamespace(
            state=os.path.join(self.d, "state", "store.json"),
            site=os.path.join(self.d, "_site"),
            out=os.path.join(self.d, "out"),
            web=os.path.join(ROOT, "web"),
            boards=self.boards,
        )

    def run_cmd(self, env):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = pipeline.cmd_run(self.args, env=env)
        return code, err.getvalue()

    def test_mock_provider_is_refused_without_override(self):
        code, err = self.run_cmd({"LLM_PROVIDER": "mock"})
        self.assertEqual(code, 2)
        self.assertIn("mock", err)
        self.assertFalse(os.path.exists(self.args.site))

    def test_missing_key_is_a_config_error(self):
        code, err = self.run_cmd({"LLM_PROVIDER": "gemini"})
        self.assertEqual(code, 2)
        self.assertIn("GEMINI_API_KEY", err)

    def test_mock_preview_builds_site_with_flag_and_no_body_then_notifies_once(self):
        def fake_fetch(board, ts, log=print):
            return [greenhouse.normalize(board, raw_job(i), ts) for i in (1, 2)]

        env = {"LLM_PROVIDER": "mock", "ALLOW_MOCK": "true"}
        with mock.patch.object(
            pipeline.collector.greenhouse, "fetch_board", fake_fetch
        ), mock.patch.object(pipeline.collector.run, "__defaults__", (50, fake_fetch, print, True)):
            code, err = self.run_cmd(env)
        self.assertEqual(code, 0, err)
        with open(os.path.join(self.args.site, "data", "jobs.json"), encoding="utf-8") as f:
            data = json.load(f)
        self.assertTrue(data["mock"])
        self.assertEqual(data["count"], 2)
        with open(os.path.join(self.args.site, "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["mode"], "static")
        for name in ("index.html", "filter.js", ".nojekyll"):
            self.assertTrue(os.path.exists(os.path.join(self.args.site, name)), name)
        with open(self.args.state, encoding="utf-8") as f:
            self.assertNotIn("We build things on AWS", f.read())
        self.assertTrue(os.path.exists(os.path.join(self.args.out, "digest.md")))
        pipeline.cmd_mark_notified(self.args)
        with mock.patch.object(
            pipeline.collector.run, "__defaults__", (50, fake_fetch, print, True)
        ):
            code2, _ = self.run_cmd(env)
        self.assertEqual(code2, 0)
        self.assertFalse(os.path.exists(os.path.join(self.args.out, "digest.md")))


# 예전에는 이 자리에 "화면 필터 결과 == 서버 API 필터 결과" 패리티 테스트가 있었다. UI 개편(2026-12-13)으로 화면 검색은
# 단어 시작 일치·태그 정규화처럼 의도적으로 서버와 달라졌다. 화면 규칙 자체는 tests/test_web_logic.py 가 검증한다.
# 여기서는 파이프라인이 내보내는 공개 데이터와 화면의 계약(필드)이 맞는지만 확인한다.


@unittest.skipUnless(shutil.which("node"), "node 가 없어 건너뜀")
class ExportContract(unittest.TestCase):
    UI_FIELDS = {
        "job_id", "company", "title", "location", "url", "posted_at", "summary", "tags", "experience_level", "llm_provider",
    }

    def test_ui_reads_only_fields_the_export_publishes(self):
        self.assertTrue(self.UI_FIELDS <= set(api.PUBLIC_FIELDS))

    def test_real_export_payload_runs_through_the_ui_logic(self):
        s = InMemoryStore()
        s.put(done(1, tags=("python", "stripe"), title="Cloud Intern", company="Stripe"))
        s.put(done(2, tags=("python",), level="new_grad", title="Cloud Intern", company="Stripe"))
        jobs = export_jobs(s, "t")["jobs"]
        script = (
            "const f=require(process.argv[1]);const jobs=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "const st={q:'cl',level:'',companies:new Set(),tags:new Set()};"
            "const vis=jobs.filter(j=>f.matches(j,st));const g=f.groupJobs(vis,'new');"
            "console.log(JSON.stringify({n:vis.length,groups:g.length,tags:f.jobTags(jobs[0])}));"
        )
        p = subprocess.run(
            ["node", "-e", script, os.path.join(ROOT, "web", "filter.js")],
            input=json.dumps(jobs), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout)
        self.assertEqual((got["n"], got["groups"]), (2, 1))   # 같은 회사·제목 2건이 한 행으로 묶인다
        self.assertEqual(got["tags"], ["python"])             # 회사명 태그(stripe)는 표시에서 빠진다


class IndexHtml(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8") as f:
            self.html = f.read()
        with open(os.path.join(ROOT, "web", "filter.js"), encoding="utf-8") as f:
            self.js = f.read()

    def test_external_text_is_never_parsed_as_html(self):
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            with self.subTest(bad=bad):
                self.assertNotIn(bad, self.html)
                self.assertNotIn(bad, self.js)

    def test_filter_logic_is_loaded_before_the_inline_script_and_has_no_dom(self):
        self.assertLess(self.html.index('src="filter.js"'), self.html.index("window.JobLensFilter"))
        self.assertNotIn("document.", self.js)   # 순수 로직: node 테스트 가능해야 한다

    def test_both_data_modes_are_kept(self):
        self.assertIn("cfg.mode", self.html)     # 정적 모드(GitHub Pages)
        self.assertIn("cfg.apiBase", self.html)  # API 모드(로컬 서버·AWS)

    def test_external_links_are_safe(self):
        self.assertIn('rel = "noopener noreferrer"', self.html)
        self.assertIn("safeUrl", self.html)      # http/https 만 링크로 허용

    def test_no_third_party_resources(self):
        for needle in ("http://", "https://cdn", "<link rel=\"stylesheet\""):
            self.assertNotIn(needle, self.html)

    def test_search_term_is_not_shown_as_a_filter_chip(self):
        # 검색어는 검색창이 이미 보여 준다. 칩으로 또 만들면 목록 위에 어색한 중복이 생긴다 (2026-12-13 지적)
        chips = self.html[self.html.index("function renderActive"):self.html.index("function rowFor")]
        self.assertNotIn("state.q", chips)

    def test_browser_storage_failures_are_tolerated(self):
        self.assertGreaterEqual(self.html.count("catch (_)"), 3)   # localStorage 접근은 모두 try/catch


if __name__ == "__main__":
    unittest.main()
