"""무료 티어 한도 초과(429) 대응: 실행을 멈추고 이월하며, 한도 때문에 공고를 영구 실패로 만들지 않는다.

첫 실제 실행(2026-12-12)에서 429 가 14건 연달아 발생했고, 당시 코드는 계속 호출하며 시도 횟수를 올렸다.
"""

import io
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import collector  # noqa: E402
from joblens.llm.anthropic_client import AnthropicClient  # noqa: E402
from joblens.llm.base import LLMError  # noqa: E402
from joblens.llm.gemini_client import GeminiClient  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.store import InMemoryStore  # noqa: E402
from test_pipeline import GOOD, FakeLLM, raw_job  # noqa: E402


def fetcher(jobs):
    def fetch(board, ts, log=print):
        return [greenhouse.normalize(board, r, ts) for r in jobs]

    return fetch


def run(store, llm, jobs, cap=50):
    return collector.run(
        ["acme"], store, llm, daily_cap=cap, fetch=fetcher(jobs), log=lambda m: None
    )


def rate_limited():
    e = LLMError("Gemini HTTP 429 (RESOURCE_EXHAUSTED)")
    e.rate_limited = True
    return e


class Collector429(unittest.TestCase):
    def test_run_stops_at_first_429_and_skips_the_rest(self):
        store = InMemoryStore()
        llm = FakeLLM([GOOD, rate_limited(), GOOD, GOOD])  # 2번째 호출에서 한도 초과
        s = run(store, llm, [raw_job(i) for i in range(1, 5)])
        self.assertEqual(llm.calls, 2)  # 한도 초과 뒤에는 더 호출하지 않는다
        self.assertEqual((s["summarized"], s["skipped"]), (1, 3))
        self.assertTrue(s["rate_limited"])

    def test_429_does_not_count_as_an_attempt_or_fail_the_job(self):
        store = InMemoryStore()
        for _ in range(collector.MAX_ATTEMPTS + 2):  # 여러 번 실행해도
            run(store, FakeLLM([rate_limited()]), [raw_job(1)])
        job = store.all()[0]
        # 429 는 실패(failed)로 굳지 않고 시도 횟수도 올리지 않는다. 한도로 못 한 공고는 건너뜀(skipped)으로 기록된다
        self.assertEqual((job.status, job.attempts), ("skipped", 0))

    def test_normal_run_reports_not_rate_limited(self):
        s = run(InMemoryStore(), FakeLLM([]), [raw_job(1)])
        self.assertFalse(s["rate_limited"])

    def test_other_transient_errors_still_count_as_attempts(self):
        store = InMemoryStore()
        run(store, FakeLLM([LLMError("boom")]), [raw_job(1)])
        self.assertEqual(store.all()[0].attempts, 1)


class ClientsFlag429(unittest.TestCase):
    def _err(self, code):
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b"{}"))

        return opener

    def test_gemini_flags_only_429(self):
        for code, expected in ((429, True), (500, False), (401, False)):
            with self.subTest(code=code), self.assertRaises(LLMError) as ctx:
                GeminiClient("k", opener=self._err(code)).complete("s", "u")
            self.assertEqual(getattr(ctx.exception, "rate_limited", False), expected)
            if code == 429:
                self.assertFalse(ctx.exception.fatal)

    def test_anthropic_flags_429(self):
        with self.assertRaises(LLMError) as ctx:
            AnthropicClient("k", "m", opener=self._err(429)).complete("s", "u")
        self.assertTrue(getattr(ctx.exception, "rate_limited", False))

    def test_gemini_error_reason_keeps_enough_text_to_tell_the_quota(self):
        long_msg = "You exceeded your current quota. " + "x" * 250 + " per-minute"
        body = json.dumps({"error": {"status": "RESOURCE_EXHAUSTED", "message": long_msg}}).encode()

        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(body))

        with self.assertRaises(LLMError) as ctx:
            GeminiClient("k", opener=opener).complete("s", "u")
        self.assertIn("per-minute", str(ctx.exception))


class QuotaDetails(unittest.TestCase):
    """분당/일일 한도를 가리려면 오류 상세(어떤 quota 인지, 얼마 뒤 재시도인지)가 로그에 있어야 한다."""

    def _raise(self, payload):
        body = json.dumps(payload).encode()

        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(body))

        with self.assertRaises(LLMError) as ctx:
            GeminiClient("k", opener=opener).complete("s", "u")
        return str(ctx.exception)

    def test_quota_id_value_and_retry_delay_are_logged(self):
        msg = self._raise(
            {
                "error": {
                    "status": "RESOURCE_EXHAUSTED",
                    "message": "You exceeded your current quota " + "y" * 300,
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                            "violations": [
                                {
                                    "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                                    "quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier",
                                    "quotaValue": "15",
                                }
                            ],
                        },
                        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"},
                    ],
                }
            }
        )
        self.assertIn("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", msg)
        self.assertIn("15", msg)
        self.assertIn("37s", msg)

    def test_details_come_before_the_long_message_so_truncation_keeps_them(self):
        msg = self._raise(
            {
                "error": {
                    "status": "RESOURCE_EXHAUSTED",
                    "message": "z" * 900,
                    "details": [
                        {"violations": [{"quotaId": "PerDayQuota-FreeTier", "quotaValue": "50"}]},
                        {"retryDelay": "3600s"},
                    ],
                }
            }
        )
        self.assertLess(msg.index("PerDayQuota-FreeTier"), msg.index("zzz"))

    def test_malformed_details_never_break_error_handling(self):
        for details in ("text", 5, [None, 3, {"violations": "x"}, {"violations": [None, 7]}]):
            with self.subTest(details=details):
                msg = self._raise({"error": {"status": "RESOURCE_EXHAUSTED", "message": "m", "details": details}})
                self.assertIn("429", msg)


if __name__ == "__main__":
    unittest.main()
