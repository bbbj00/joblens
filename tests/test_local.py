"""AWS 없는 로컬 실행 환경 테스트: FileStore, mock 요약기, 로컬 서버, 파일 메일함."""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from joblens import collector, localdev, notifier  # noqa: E402
from joblens.llm.factory import get_client  # noqa: E402
from joblens.llm.mock_client import MockClient  # noqa: E402
from joblens.models import Job  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.store import FileStore  # noqa: E402
from joblens.summarizer import build_user_prompt, parse_response, summarize  # noqa: E402

CONTENT = (
    "<p>We are looking for an intern to build data pipelines on AWS using Python and SQL. "
    "You will work with a small team on cloud infrastructure.</p>"
)


def raw(i, title="Cloud Engineer Intern"):
    return {
        "id": i,
        "title": title,
        "absolute_url": f"https://boards.greenhouse.io/x/jobs/{i}",
        "location": {"name": "Seoul"},
        "content": CONTENT.replace("<", "&lt;").replace(">", "&gt;"),
        "updated_at": "2026-12-01T00:00:00Z",
    }


def fake_fetch(jobs):
    return lambda board, ts, log=print: [greenhouse.normalize(board, r, ts) for r in jobs]


class FileStoreTests(unittest.TestCase):
    def test_persists_across_instances(self):
        path = os.path.join(tempfile.mkdtemp(), "sub", "store.json")
        s1 = FileStore(path)
        s1.put(Job("a1", "gh", "Acme", "T", "Seoul", "u", "c", status="done"))
        s1.add_usage("2026-12-12", 3)
        s2 = FileStore(path)  # 새 인스턴스(= 프로세스 재시작)
        self.assertEqual(s2.get("a1").company, "Acme")
        self.assertEqual(s2.get_usage("2026-12-12"), 3)
        self.assertFalse(os.path.exists(path + ".tmp"))

    def test_missing_file_starts_empty(self):
        self.assertEqual(FileStore(os.path.join(tempfile.mkdtemp(), "none.json")).all(), [])


class MockClientTests(unittest.TestCase):
    def test_output_passes_real_schema_validation(self):
        job = greenhouse.normalize("acme", raw(1), "t")
        s = summarize(job, MockClient())
        self.assertEqual(len(s.summary), 3)
        self.assertEqual(s.experience_level, "intern")
        self.assertIn("aws", s.tags)
        self.assertIn("python", s.tags)

    def test_factory_returns_mock_and_marks_provider(self):
        self.assertEqual(get_client({"LLM_PROVIDER": "mock"}).provider, "mock")

    def test_end_to_end_collect_marks_jobs_as_mock(self):
        store = FileStore(os.path.join(tempfile.mkdtemp(), "s.json"))
        stats = collector.run(
            ["acme"],
            store,
            MockClient(),
            daily_cap=10,
            fetch=fake_fetch([raw(1), raw(2)]),
            log=lambda m: None,
        )
        self.assertEqual((stats["new"], stats["summarized"]), (2, 2))
        self.assertTrue(all(j.llm_provider == "mock" for j in store.by_status("done")))


class LocalServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.store = FileStore(os.path.join(cls.tmp, "s.json"))
        collector.run(
            ["acme"],
            cls.store,
            MockClient(),
            daily_cap=10,
            fetch=fake_fetch([raw(1), raw(2, "ML Engineer Intern")]),
            log=lambda m: None,
        )
        cls.srv = localdev.make_server(
            cls.store, os.path.join(ROOT, "web"), 0
        )  # 포트 0: 빈 포트 자동 선택
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as r:
                return r.status, r.read().decode("utf-8"), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8"), e.headers

    def test_binds_only_to_loopback(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_serves_index_and_config(self):
        code, body, _ = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn("JobLens", body)
        self.assertEqual(json.loads(self.get("/config.json")[1]), {"apiBase": ""})

    def test_api_routes_match_deployed_handler(self):
        self.assertEqual(json.loads(self.get("/health")[1]), {"ok": True})
        body = json.loads(self.get("/jobs?limit=10")[1])
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["jobs"][0]["llm_provider"], "mock")
        self.assertNotIn("content", body["jobs"][0])
        job_id = body["jobs"][0]["job_id"]
        self.assertEqual(self.get(f"/jobs/{job_id}")[0], 200)
        self.assertEqual(self.get("/jobs/nope")[0], 404)
        self.assertGreaterEqual(len(json.loads(self.get("/tags")[1])["tags"]), 1)
        self.assertEqual(json.loads(self.get("/jobs?tag=aws")[1])["count"], 2)

    def test_path_traversal_blocked(self):
        for p in (
            "/../src/joblens/api.py",
            "/..%2f..%2fCLAUDE.md",
            "/%2e%2e/template.yaml",
            "/index.html/../../CLAUDE.md",
        ):
            with self.subTest(path=p):
                code, body, _ = self.get(p)
                self.assertEqual(code, 404)
                self.assertNotIn("def ", body)

    def test_unknown_extension_and_missing_file_404(self):
        self.assertEqual(self.get("/config.example.json")[0], 200)  # web/ 안의 허용 확장자
        self.assertEqual(self.get("/nothing.html")[0], 404)
        self.assertEqual(self.get("/a.py")[0], 404)


class OutboxTests(unittest.TestCase):
    def test_notifier_writes_mail_file(self):
        store = FileStore(os.path.join(tempfile.mkdtemp(), "s.json"))
        collector.run(
            ["acme"],
            store,
            MockClient(),
            daily_cap=10,
            fetch=fake_fetch([raw(1)]),
            log=lambda m: None,
        )
        box = localdev.FileOutbox(os.path.join(tempfile.mkdtemp(), "outbox"))
        n = notifier.run(
            store, box, "me@example.com", "me@example.com", "2026-12-12", log=lambda m: None
        )
        self.assertEqual(n, 1)
        files = os.listdir(box.directory)
        self.assertEqual(len(files), 1)
        text = open(os.path.join(box.directory, files[0]), encoding="utf-8").read()
        self.assertIn("Subject: [JobLens] 2026-12-12 새 공고 1건", text)
        self.assertIn("AI가 요약한", text)
        # 두 번째 실행은 새 공고가 없으므로 파일이 늘지 않는다
        notifier.run(
            store, box, "me@example.com", "me@example.com", "2026-12-12", log=lambda m: None
        )
        self.assertEqual(len(os.listdir(box.directory)), 1)


if __name__ == "__main__":
    unittest.main()
