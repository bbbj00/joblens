"""공개 저장소용 수집 동작: 본문 비저장, 보드별 오류 격리, 내려간 공고 closed 처리."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import collector  # noqa: E402
from joblens.llm.base import LLMError  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.store import FileStore, InMemoryStore  # noqa: E402
from test_pipeline import FakeLLM, raw_job  # noqa: E402


def fetcher(boards, failing=()):
    def fetch(board, ts, log=print):
        if board in failing:
            raise greenhouse.BoardFetchError(f"{board} 수집 실패")
        return [greenhouse.normalize(board, r, ts) for r in boards.get(board, [])]

    return fetch


def run(store, boards, failing=(), llm=None, cap=50):
    return collector.run(
        list(boards),
        store,
        llm or FakeLLM([]),
        daily_cap=cap,
        fetch=fetcher(boards, failing),
        log=lambda m: None,
    )


class BoardIsolation(unittest.TestCase):
    def test_one_failing_board_does_not_stop_the_others(self):
        store = InMemoryStore()
        s = run(store, {"a": [raw_job(1)], "b": [raw_job(2)]}, failing=("a",))
        self.assertEqual((s["board_errors"], s["new"], s["summarized"]), (1, 1, 1))

    def test_job_remembers_its_board(self):
        store = InMemoryStore()
        run(store, {"a": [raw_job(1)]})
        self.assertEqual(store.all()[0].board, "a")


class ClosedJobs(unittest.TestCase):
    def test_removed_posting_becomes_closed(self):
        store = InMemoryStore()
        run(store, {"a": [raw_job(1), raw_job(2)]})
        s = run(store, {"a": [raw_job(1)]})
        self.assertEqual(s["closed"], 1)
        self.assertEqual(sorted(j.status for j in store.all()), ["closed", "done"])

    def test_failed_board_never_closes_its_jobs(self):
        store = InMemoryStore()
        run(store, {"a": [raw_job(1)]})
        s = run(store, {"a": []}, failing=("a",))
        self.assertEqual(s["closed"], 0)
        self.assertEqual(store.all()[0].status, "done")

    def test_empty_board_response_is_not_treated_as_everything_closed(self):
        store = InMemoryStore()
        run(store, {"a": [raw_job(1)]})
        s = run(store, {"a": []})
        self.assertEqual(s["closed"], 0)

    def test_other_boards_jobs_are_untouched(self):
        store = InMemoryStore()
        run(store, {"a": [raw_job(1)], "b": [raw_job(2)]})
        run(store, {"a": [raw_job(1)], "b": [raw_job(3)]})
        self.assertEqual(sum(j.status == "closed" for j in store.all()), 1)


class ContentNotStored(unittest.TestCase):
    def test_file_has_no_body_but_pending_jobs_are_refetched(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            # 치명 오류(키 문제)로 요약이 중단되면 공고는 pending 으로 남는다 (한도로 못 한 공고는 skipped 라 해당 없음)
            run(
                FileStore(path, keep_content=False),
                {"a": [raw_job(1), raw_job(2)]},
                llm=FakeLLM([LLMError("key bad", fatal=True)]),
            )
            with open(path, encoding="utf-8") as f:
                raw = f.read()
            self.assertNotIn("We build things on AWS", raw)
            self.assertTrue(all(j["content"] == "" for j in json.loads(raw)["jobs"].values()))
            # 다음 실행: 저장소에 본문이 없어도 다시 가져와서 pending 공고를 요약한다
            store = FileStore(path, keep_content=False)
            self.assertEqual({j.status for j in store.all()}, {"pending"})
            s = run(store, {"a": [raw_job(1), raw_job(2)]})
            self.assertEqual(s["summarized"], 2)
            self.assertEqual({j.status for j in store.all()}, {"done"})

    def test_pending_without_body_waits_when_board_unavailable(self):
        store = InMemoryStore()
        run(
            store, {"a": [raw_job(1)]}, llm=FakeLLM([LLMError("key bad", fatal=True)])
        )  # pending 으로 남긴다
        j = store.all()[0]
        j.content = ""
        store.put(j)  # 본문을 저장하지 않는 저장소(FileStore keep_content=False)를 다시 읽은 상태
        llm = FakeLLM([])
        s = run(store, {"a": []}, failing=("a",), llm=llm)
        self.assertEqual((s["summarized"], s["failed"], llm.calls), (0, 0, 0))
        self.assertEqual(store.all()[0].status, "pending")


class FileStoreSaveRetry(unittest.TestCase):
    def test_transient_permission_error_is_retried(self):
        from unittest import mock

        real = os.replace
        calls = {"n": 0}

        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise PermissionError("locked")
            return real(src, dst)

        with tempfile.TemporaryDirectory() as d:
            store = FileStore(os.path.join(d, "s.json"))
            with mock.patch("joblens.store.os.replace", flaky):
                store.add_usage("2026-12-12")
            self.assertEqual(calls["n"], 3)
            self.assertEqual(FileStore(os.path.join(d, "s.json")).get_usage("2026-12-12"), 1)

    def test_persistent_permission_error_still_raises(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as d:
            store = FileStore(os.path.join(d, "s.json"))
            with mock.patch("joblens.store.os.replace", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    store.add_usage("2026-12-12")


class SourceHygiene(unittest.TestCase):
    def test_no_stray_control_characters_in_sources(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for base in ("src", "scripts", os.path.join(".claude", "hooks")):
            for dp, _, files in os.walk(os.path.join(root, base)):
                for fn in files:
                    if fn.endswith(".py"):
                        with open(os.path.join(dp, fn), "rb") as f:
                            data = f.read()
                        bad = [c for c in data if c < 32 and c not in (9, 10, 13, 12)]
                        self.assertFalse(bad, f"제어문자 포함: {fn}")


if __name__ == "__main__":
    unittest.main()
