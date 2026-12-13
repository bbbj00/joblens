"""한도(하루 상한·429)로 요약하지 못한 공고는 다음 실행으로 쌓아 두지 않고 skipped 로 버린다.

단순히 상태에서 지우면 공고가 보드에 계속 있으므로 다음 실행에서 "신규"로 다시 잡힌다.
그래서 skipped 상태로 기록해 다시 요약하지 않는다. 키·모델 오류(fatal)는 공고 탓이 아니므로 pending 으로 남긴다.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import collector  # noqa: E402
from joblens.llm.base import LLMError  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.static_export import export_jobs  # noqa: E402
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
    e = LLMError("Gemini HTTP 429")
    e.rate_limited = True
    return e


def statuses(store):
    return sorted(j.status for j in store.all())


class DailyCapSkips(unittest.TestCase):
    def test_jobs_over_the_cap_become_skipped_not_pending(self):
        store, llm = InMemoryStore(), FakeLLM([])
        s = run(store, llm, [raw_job(1), raw_job(2), raw_job(3)], cap=2)
        self.assertEqual((s["summarized"], s["skipped"]), (2, 1))
        self.assertEqual(statuses(store), ["done", "done", "skipped"])
        self.assertEqual(store.by_status("pending"), [])

    def test_skipped_jobs_are_not_picked_up_again_next_run(self):
        store = InMemoryStore()
        run(store, FakeLLM([]), [raw_job(1), raw_job(2), raw_job(3)], cap=2)
        llm = FakeLLM([])
        s = run(
            store, llm, [raw_job(1), raw_job(2), raw_job(3)], cap=50
        )  # 같은 공고가 보드에 그대로 있다
        self.assertEqual((s["new"], s["summarized"], llm.calls), (0, 0, 0))
        self.assertEqual(statuses(store), ["done", "done", "skipped"])

    def test_newest_are_summarized_and_oldest_are_the_ones_skipped(self):
        store = InMemoryStore()
        jobs = [raw_job(i) for i in (1, 2, 3)]
        for j, d in zip(jobs, ("2026-12-01", "2026-12-02", "2026-12-03")):
            j["updated_at"] = d + "T00:00:00Z"
        run(store, FakeLLM([]), jobs, cap=2)
        skipped = [j for j in store.all() if j.status == "skipped"]
        self.assertEqual(len(skipped), 1)
        self.assertTrue(skipped[0].posted_at.startswith("2026-12-01"))

    def test_skipped_reason_is_recorded(self):
        store = InMemoryStore()
        run(store, FakeLLM([]), [raw_job(1), raw_job(2)], cap=1)
        self.assertIn("상한", [j for j in store.all() if j.status == "skipped"][0].fail_reason)


class RateLimitSkips(unittest.TestCase):
    def test_429_skips_the_rest_and_stops_calling(self):
        store = InMemoryStore()
        llm = FakeLLM([GOOD, rate_limited(), GOOD, GOOD])
        s = run(store, llm, [raw_job(i) for i in range(1, 5)])
        self.assertEqual(llm.calls, 2)
        self.assertEqual((s["summarized"], s["skipped"], s["rate_limited"]), (1, 3, True))
        self.assertEqual(statuses(store), ["done", "skipped", "skipped", "skipped"])

    def test_the_job_that_hit_429_is_skipped_too(self):
        store = InMemoryStore()
        run(store, FakeLLM([rate_limited()]), [raw_job(1)])
        job = store.all()[0]
        self.assertEqual((job.status, job.attempts), ("skipped", 0))


class FatalAndTransientAreUnchanged(unittest.TestCase):
    def test_fatal_error_keeps_jobs_pending_so_fixing_the_key_resumes(self):
        store = InMemoryStore()
        s = run(store, FakeLLM([LLMError("key bad", fatal=True)]), [raw_job(1), raw_job(2)])
        self.assertTrue(s["aborted"])
        self.assertEqual(s["skipped"], 0)
        self.assertEqual(statuses(store), ["pending", "pending"])

    def test_transient_error_still_retries_up_to_the_limit(self):
        store = InMemoryStore()
        run(store, FakeLLM([LLMError("boom")]), [raw_job(1)])
        job = store.all()[0]
        self.assertEqual((job.status, job.attempts), ("pending", 1))

    def test_legacy_pending_jobs_are_processed_first_then_skipped_if_over_cap(self):
        store = InMemoryStore()
        run(
            store, FakeLLM([LLMError("fatal", fatal=True)]), [raw_job(1), raw_job(2), raw_job(3)]
        )  # 3건 pending
        # 첫 실행에서 치명 오류로 실패한 호출 1번이 오늘 사용량에 들어 있으므로, 상한 2 = 남은 호출 1번
        s = run(store, FakeLLM([]), [raw_job(1), raw_job(2), raw_job(3)], cap=2)
        self.assertEqual((s["summarized"], s["skipped"]), (1, 2))
        self.assertEqual(store.by_status("pending"), [])


class SkippedNeverPublished(unittest.TestCase):
    def test_skipped_jobs_are_not_exported_and_not_closed_or_reopened(self):
        store = InMemoryStore()
        run(store, FakeLLM([]), [raw_job(1), raw_job(2)], cap=1)
        self.assertEqual(export_jobs(store, "t")["count"], 1)
        run(store, FakeLLM([]), [raw_job(1)], cap=50)  # 2번 공고가 보드에서 내려가도
        self.assertIn("skipped", statuses(store))  # skipped 는 그대로 (closed 로 바뀌지 않는다)


if __name__ == "__main__":
    unittest.main()
