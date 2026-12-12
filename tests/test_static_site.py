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


@unittest.skipUnless(shutil.which("node"), "node 가 없어 건너뜀")
class ClientFilterParity(unittest.TestCase):
    def test_client_filter_matches_api(self):
        s = InMemoryStore()
        specs = [
            (1, ("aws", "python"), "intern", "Cloud Intern", "Acme"),
            (2, ("python",), "new_grad", "Data Engineer, New Grad", "Beta Corp"),
            (3, ("aws",), "junior", "Junior DevOps", "Acme"),
            (4, ("go", "aws", "k8s"), "intern", "Platform Intern", "Gamma"),
        ]
        for i, tags, lvl, title, comp in specs:
            s.put(done(i, tags=tags, level=lvl, title=title, company=comp))
        queries = [
            {},
            {"tag": "aws"},
            {"q": "DEVOPS"},
            {"level": "intern"},
            {"company": "acme"},
            {"tag": "aws", "level": "intern", "q": "platform"},
            {"q": "없는검색어"},
        ]
        want = [
            [j["job_id"] for j in api.list_jobs(s, {**q, "limit": "100"})["jobs"]] for q in queries
        ]
        want_tags = api.list_tags(s)["tags"]
        jobs = export_jobs(s, "t")["jobs"]
        script = (
            "const f=require(process.argv[1]);"
            "const d=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "console.log(JSON.stringify({r:d.q.map(q=>f.filterJobs(d.jobs,q).map(j=>j.job_id)),"
            "t:f.topTags(d.jobs,30)}));"
        )
        p = subprocess.run(
            ["node", "-e", script, os.path.join(ROOT, "web", "filter.js")],
            input=json.dumps({"jobs": jobs, "q": queries}),
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout)
        self.assertEqual(got["r"], want)
        self.assertEqual(got["t"], want_tags)


class IndexHtml(unittest.TestCase):
    def test_static_mode_uses_text_content_only(self):
        with open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn('src="filter.js"', html)
        self.assertNotIn("innerHTML", html)
        self.assertIn("cfg.mode", html)


if __name__ == "__main__":
    unittest.main()
