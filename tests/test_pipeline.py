"""수집·요약 파이프라인 테스트 (네트워크/LLM 은 가짜로 대체)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import collector  # noqa: E402
from joblens.llm.base import LLMClient, LLMError, LLMResult  # noqa: E402
from joblens.llm import factory  # noqa: E402
from joblens.llm.anthropic_client import AnthropicClient  # noqa: E402
from joblens.llm.bedrock_client import BedrockClient  # noqa: E402
from joblens.models import Job, html_to_text, make_job_id  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.store import InMemoryStore  # noqa: E402
from joblens.summarizer import SummaryError, parse_response, summarize  # noqa: E402

GOOD = json.dumps(
    {
        "summary": [
            "클라우드 인프라를 운영합니다.",
            "AWS와 Python 경험이 필요합니다.",
            "서울 근무, 인턴 과정입니다.",
        ],
        "tags": ["AWS", "python", "aws", "Cloud"],
        "experience_level": "intern",
    },
    ensure_ascii=False,
)


class FakeLLM(LLMClient):
    provider, model = "fake", "fake-1"

    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    def complete(self, system, user, max_tokens=600):
        self.calls += 1
        r = self.replies.pop(0) if self.replies else GOOD
        if isinstance(r, Exception):
            raise r
        return LLMResult(r, 100, 50)


def raw_job(i, title="Cloud Engineer Intern", content="&lt;p&gt;We build things on AWS.&lt;/p&gt;"):
    return {
        "id": i,
        "title": title,
        "absolute_url": f"https://boards.greenhouse.io/x/jobs/{i}",
        "location": {"name": "Seoul"},
        "content": content,
        "updated_at": "2026-12-01T00:00:00Z",
    }


def fake_fetch_factory(jobs_by_board):
    def fetch(board, ts, log=print):
        return [greenhouse.normalize(board, r, ts) for r in jobs_by_board.get(board, [])]

    return fetch


class Models(unittest.TestCase):
    def test_html_to_text(self):
        t = html_to_text(
            "&lt;p&gt;Hello&lt;br&gt;World&lt;/p&gt;&lt;script&gt;x()&lt;/script&gt;&amp;amp; AWS"
        )
        self.assertIn("Hello", t)
        self.assertIn("World", t)
        self.assertNotIn("x()", t)
        self.assertNotIn("<", t)

    def test_job_id_is_stable_and_distinct(self):
        self.assertEqual(make_job_id("gh", "a", 1), make_job_id("gh", "a", 1))
        self.assertNotEqual(make_job_id("gh", "a", 1), make_job_id("gh", "b", 1))


class GreenhouseAdapter(unittest.TestCase):
    def test_normalize_requires_fields(self):
        with self.assertRaises(ValueError):
            greenhouse.normalize("x", {"id": 1, "title": "", "absolute_url": "u"}, "t")

    def test_matches_target(self):
        self.assertTrue(greenhouse.matches_target("Cloud Engineer Intern"))
        self.assertTrue(greenhouse.matches_target("Software Engineer, New Grad"))
        self.assertFalse(greenhouse.matches_target("Senior Staff Engineer"))
        self.assertFalse(greenhouse.matches_target("Marketing Intern"))
        # 실제 수집 데이터에서 발견된 오탐 회귀 테스트
        self.assertFalse(greenhouse.matches_target("Software Engineer - Database Engine Internals"))
        self.assertFalse(
            greenhouse.matches_target("Engineering Manager - Internal Systems Platform")
        )
        self.assertFalse(
            greenhouse.matches_target("Operations Associate, Financial Crimes (AML Investigations)")
        )
        self.assertFalse(greenhouse.matches_target("Senior Software Engineer, Associate Program"))
        self.assertTrue(
            greenhouse.matches_target("Software Engineering Intern (2027 Start) - Berlin")
        )
        self.assertTrue(greenhouse.matches_target("Master's Machine Learning Engineer, Intern"))

    def test_fetch_board_isolates_errors(self):
        def boom(url):
            raise OSError("network down")

        # 빈 목록이 아니라 예외로 알려야 '공고 0건'과 '가져오기 실패'가 구분된다
        with self.assertRaises(greenhouse.BoardFetchError):
            greenhouse.fetch_board("acme", "t", get_json=boom, log=lambda m: None)

    def test_fetch_board_skips_bad_items_and_bad_names(self):
        data = {"jobs": [raw_job(1), {"id": 2, "title": "", "absolute_url": ""}]}
        jobs = greenhouse.fetch_board("acme", "t", get_json=lambda u: data, log=lambda m: None)
        self.assertEqual(len(jobs), 1)
        with self.assertRaises(greenhouse.BoardFetchError):
            greenhouse.fetch_board("../evil", "t", get_json=lambda u: data, log=lambda m: None)
        for bad in ({}, {"jobs": "x"}, []):
            with self.subTest(bad=bad), self.assertRaises(greenhouse.BoardFetchError):
                greenhouse.fetch_board("acme", "t", get_json=lambda u, b=bad: b, log=lambda m: None)


class Summarizer(unittest.TestCase):
    def job(self):
        return Job("id1", "greenhouse", "Acme", "Cloud Intern", "Seoul", "u", "We use AWS.")

    def test_parse_good_and_dedupes_tags(self):
        d = parse_response(GOOD)
        self.assertEqual(d["tags"], ["aws", "python", "cloud"])
        self.assertEqual(len(d["summary"]), 3)

    def test_parse_accepts_code_fence(self):
        self.assertEqual(parse_response("```json\n" + GOOD + "\n```")["experience_level"], "intern")

    def test_parse_rejects_bad_schema(self):
        for bad in [
            "not json",
            json.dumps({"summary": ["a", "b"], "tags": [], "experience_level": "intern"}),
            json.dumps({"summary": ["a", "b", ""], "tags": [], "experience_level": "intern"}),
            json.dumps({"summary": ["a", "b", "c"], "tags": "x", "experience_level": "intern"}),
            json.dumps({"summary": ["a", "b", "c"], "tags": [], "experience_level": "ceo"}),
        ]:
            with self.subTest(bad=bad[:30]):
                with self.assertRaises(SummaryError):
                    parse_response(bad)

    def test_retry_then_success_sums_tokens(self):
        llm = FakeLLM(["garbage", GOOD])
        s = summarize(self.job(), llm)
        self.assertEqual(llm.calls, 2)
        self.assertEqual((s.input_tokens, s.output_tokens), (200, 100))

    def test_gives_up_after_retries(self):
        llm = FakeLLM(["garbage", "still garbage"])
        with self.assertRaises(SummaryError):
            summarize(self.job(), llm)
        self.assertEqual(llm.calls, 2)

    def test_empty_content_not_sent_to_llm(self):
        j = self.job()
        j.content = "  "
        llm = FakeLLM([])
        with self.assertRaises(SummaryError):
            summarize(j, llm)
        self.assertEqual(llm.calls, 0)


class CollectorRun(unittest.TestCase):
    def run_once(self, store, llm, jobs, cap=50):
        return collector.run(
            ["acme"],
            store,
            llm,
            daily_cap=cap,
            fetch=fake_fetch_factory({"acme": jobs}),
            log=lambda m: None,
        )

    def test_new_jobs_summarized_and_duplicates_ignored(self):
        store, llm = InMemoryStore(), FakeLLM([])
        s1 = self.run_once(store, llm, [raw_job(1), raw_job(2)])
        self.assertEqual((s1["new"], s1["summarized"]), (2, 2))
        s2 = self.run_once(store, llm, [raw_job(1), raw_job(2)])  # 같은 공고를 다시 수집
        self.assertEqual((s2["new"], s2["summarized"]), (0, 0))
        self.assertEqual(len(store.all()), 2)
        j = store.all()[0]
        self.assertEqual((j.status, j.llm_provider, j.prompt_version), ("done", "fake", "v2"))

    def test_non_target_titles_are_skipped(self):
        store = InMemoryStore()
        s = self.run_once(store, FakeLLM([]), [raw_job(1, title="Senior Staff Engineer")])
        self.assertEqual(s["new"], 0)

    def test_daily_cap_skips_the_rest_instead_of_carrying_over(self):
        store, llm = InMemoryStore(), FakeLLM([])
        s1 = self.run_once(store, llm, [raw_job(1), raw_job(2), raw_job(3)], cap=2)
        self.assertEqual((s1["summarized"], s1["skipped"]), (2, 1))
        self.assertEqual(len(store.by_status("pending")), 0)
        self.assertEqual(len(store.by_status("skipped")), 1)
        # 상한이 이미 소진된 날에는 호출하지 않는다
        s2 = self.run_once(store, llm, [], cap=2)
        self.assertEqual(s2["summarized"], 0)
        self.assertEqual(llm.calls, 2)

    def test_transient_error_is_isolated_and_job_stays_pending(self):
        # 일시적 LLM 오류는 그 공고만 건너뛰고(다른 공고는 계속), 공고는 영구 실패가 아니라 pending 으로 남는다.
        store = InMemoryStore()
        llm = FakeLLM([LLMError("boom"), GOOD])
        s = self.run_once(store, llm, [raw_job(1), raw_job(2)])
        self.assertEqual((s["failed"], s["retried"], s["summarized"]), (0, 1, 1))
        self.assertEqual(len(store.by_status("failed")), 0)
        pending = store.by_status("pending")
        self.assertEqual((len(pending), pending[0].attempts), (1, 1))
        self.assertIn("boom", pending[0].fail_reason)

    def test_failed_call_still_counts_toward_cap(self):
        store = InMemoryStore()
        self.run_once(store, FakeLLM([LLMError("boom")]), [raw_job(1)], cap=5)
        self.assertEqual(store.get_usage(collector.today()), 1)


class Providers(unittest.TestCase):
    def test_factory_defaults_to_gemini(self):
        c = factory.get_client({"GEMINI_API_KEY": "k"})
        self.assertEqual(c.provider, "gemini")

    def test_factory_anthropic_is_an_explicit_option(self):
        c = factory.get_client({"LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "k"})
        self.assertEqual((c.provider, c.model), ("anthropic", factory.DEFAULT_ANTHROPIC_MODEL))

    def test_factory_switches_to_bedrock_via_env(self):
        class Fake:
            def converse(self, **kw):
                self.kw = kw
                return {
                    "output": {"message": {"content": [{"text": GOOD}]}},
                    "usage": {"inputTokens": 3, "outputTokens": 4},
                }

        c = BedrockClient("model-x", "us-east-1", client=Fake())
        r = c.complete("sys", "user")
        self.assertEqual((r.input_tokens, r.output_tokens), (3, 4))
        self.assertEqual(c.provider, "bedrock")

    def test_factory_rejects_unknown_provider(self):
        with self.assertRaises(LLMError):
            factory.get_client({"LLM_PROVIDER": "nope"})

    def test_anthropic_requires_key(self):
        with self.assertRaises(LLMError):
            factory.get_client({"LLM_PROVIDER": "anthropic"})

    def test_anthropic_client_parses_response_and_hides_key_on_error(self):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(
                    {
                        "content": [{"type": "text", "text": "hi"}],
                        "usage": {"input_tokens": 5, "output_tokens": 2},
                    }
                ).encode()

        c = AnthropicClient("test-key", "m", opener=lambda req, timeout: Resp())
        r = c.complete("s", "u")
        self.assertEqual((r.text, r.input_tokens, r.output_tokens), ("hi", 5, 2))

        import urllib.error

        def deny(req, timeout):
            raise urllib.error.HTTPError("u", 401, "x", {}, None)

        with self.assertRaises(LLMError) as ctx:
            AnthropicClient("test-key", "m", opener=deny).complete("s", "u")
        self.assertNotIn("test-key", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
