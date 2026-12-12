"""요약 품질 평가 모듈 테스트: 표본 추출(mock 제외), 채점 검증, 리포트 계산, 표본 크기 규칙."""

import csv
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from joblens import evaluation as ev  # noqa: E402
from joblens.models import Job  # noqa: E402
from joblens.store import FileStore  # noqa: E402


def job(i, provider="anthropic", status="done", summary=("가", "나", "다")):
    return Job(
        f"j{i:03d}",
        "gh",
        f"Co{i}",
        f"Intern {i}",
        "Seoul",
        f"https://x/{i}",
        "We build things.\n   Using AWS.",
        status=status,
        summary=list(summary),
        tags=["aws"],
        experience_level="intern",
        llm_provider=provider,
        llm_model="m-1",
        prompt_version="v1",
    )


def graded_rows(n, fact_errors=0, provider="anthropic"):
    path = os.path.join(tempfile.mkdtemp(), "s.csv")
    ev.write_sample_csv(path, [job(i, provider=provider) for i in range(n)])
    rows = ev.read_graded_csv(path)
    for k, r in enumerate(rows):
        r["fact_error"] = "1" if k < fact_errors else "0"
        r["omission"] = "0"
        r["tags_ok"] = "1"
    return rows


class SampleSelection(unittest.TestCase):
    def test_mock_and_unrecorded_providers_are_excluded(self):
        jobs = [
            job(1),
            job(2, provider="mock"),
            job(3, provider=""),
            job(4, status="pending"),
            job(5, summary=("가",)),
            job(6),
        ]
        picked = ev.select_sample(jobs, 10)
        self.assertEqual(sorted(j.job_id for j in picked), ["j001", "j006"])

    def test_only_mock_data_is_an_actionable_error(self):
        with self.assertRaises(ev.EvaluationError) as ctx:
            ev.select_sample([job(1, provider="mock")], 5)
        self.assertIn("--provider gemini", str(ctx.exception))

    def test_sample_is_reproducible_and_bounded(self):
        jobs = [job(i) for i in range(30)]
        a = [j.job_id for j in ev.select_sample(jobs, 5, seed=7)]
        b = [j.job_id for j in ev.select_sample(list(reversed(jobs)), 5, seed=7)]
        self.assertEqual(a, b)  # 입력 순서와 무관하게 같은 표본
        self.assertEqual(len(a), 5)
        self.assertEqual(len(ev.select_sample(jobs[:3], 10)), 3)  # 가진 것보다 많이 뽑지 않는다
        self.assertNotEqual(a, [j.job_id for j in ev.select_sample(jobs, 5, seed=8)])

    def test_invalid_size_rejected(self):
        with self.assertRaises(ev.EvaluationError):
            ev.select_sample([job(1)], 0)


class CsvRoundTrip(unittest.TestCase):
    def test_columns_and_blank_grading_cells(self):
        path = os.path.join(tempfile.mkdtemp(), "s.csv")
        self.assertEqual(ev.write_sample_csv(path, [job(1), job(2)]), 2)
        with open(path, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(list(rows[0].keys()), ev.COLUMNS)
        for r in rows:
            self.assertEqual([r[c] for c in ev.HUMAN_COLUMNS], ["", "", ""])  # 채점은 사람이 채운다
        self.assertNotIn("\n", rows[0]["content_excerpt"])
        self.assertEqual(rows[0]["summary_2"], "나")

    def test_excerpt_is_bounded(self):
        j = job(1)
        j.content = "word " * 2000
        path = os.path.join(tempfile.mkdtemp(), "s.csv")
        ev.write_sample_csv(path, [j])
        self.assertLessEqual(len(ev.read_graded_csv(path)[0]["content_excerpt"]), ev.EXCERPT_CHARS)

    def test_missing_columns_rejected(self):
        path = os.path.join(tempfile.mkdtemp(), "bad.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("job_id,company\nj1,A\n")
        with self.assertRaises(ev.EvaluationError):
            ev.read_graded_csv(path)


class ReportMath(unittest.TestCase):
    def test_counts_and_rates(self):
        r = ev.compute_report(graded_rows(10, fact_errors=2))
        self.assertEqual(
            (r["graded"], r["fact_ok"], r["fact_errors"], r["omissions"]), (10, 8, 2, 0)
        )
        self.assertEqual((r["tags_graded"], r["tags_ok"]), (10, 10))
        self.assertTrue(r["claimable"])
        self.assertEqual(r["models"], ["anthropic/m-1"])

    def test_ungraded_rows_are_not_counted(self):
        rows = graded_rows(6)
        rows[0]["fact_error"] = rows[0]["omission"] = ""
        r = ev.compute_report(rows)
        self.assertEqual((r["graded"], r["ungraded"]), (5, 1))

    def test_small_sample_is_not_claimable(self):
        r = ev.compute_report(graded_rows(ev.MIN_CLAIMABLE - 1))
        self.assertFalse(r["claimable"])
        md = ev.render_markdown(r, "2026-12-12")
        self.assertIn("수치 주장을 하지 않습니다", md)

    def test_boundary_sample_is_claimable(self):
        self.assertTrue(ev.compute_report(graded_rows(ev.MIN_CLAIMABLE))["claimable"])

    def test_invalid_grade_values_rejected_with_row_ids(self):
        rows = graded_rows(5)
        rows[2]["fact_error"] = "yes"
        with self.assertRaises(ev.EvaluationError) as ctx:
            ev.compute_report(rows)
        self.assertIn("j002", str(ctx.exception))

    def test_mock_rows_in_graded_file_are_rejected(self):
        rows = graded_rows(5, provider="anthropic")
        rows[0]["llm_provider"] = "mock"
        with self.assertRaises(ev.EvaluationError):
            ev.compute_report(rows)

    def test_report_lists_fact_error_titles_and_limits(self):
        md = ev.render_markdown(ev.compute_report(graded_rows(6, fact_errors=1)), "2026-12-12")
        self.assertIn("사실 오류가 있던 공고", md)
        self.assertIn("Co0 — Intern 0", md)
        self.assertIn("LLM 이 대신 채점하지 않음", md)
        self.assertIn("## 한계", md)

    def test_no_tags_graded_is_not_a_division_error(self):
        rows = graded_rows(5)
        for r in rows:
            r["tags_ok"] = ""
        self.assertIn("해당 없음", ev.render_markdown(ev.compute_report(rows), "d"))


class CliEndToEnd(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "eval_summaries.py"), *args],
            capture_output=True,
            timeout=60,
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        )

    def test_sample_then_report(self):
        d = tempfile.mkdtemp()
        store = FileStore(os.path.join(d, "store.json"))
        for i in range(8):
            store.put(job(i))
        store.put(job(99, provider="mock"))
        out = os.path.join(d, "sample.csv")
        p = self.run_cli(
            "sample", "--store", os.path.join(d, "store.json"), "--n", "6", "--out", out
        )
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        rows = ev.read_graded_csv(out)
        self.assertEqual(len(rows), 6)
        self.assertNotIn("j099", [r["job_id"] for r in rows])  # mock 제외
        # 채점 전에는 0건 → 수치 주장 불가
        md_path = os.path.join(d, "eval.md")
        p = self.run_cli("report", "--graded", out, "--out", md_path)
        self.assertEqual(p.returncode, 0)
        self.assertIn("수치 주장을 하지 않습니다", open(md_path, encoding="utf-8").read())

    def test_only_mock_store_fails_with_guidance(self):
        d = tempfile.mkdtemp()
        store = FileStore(os.path.join(d, "store.json"))
        store.put(job(1, provider="mock"))
        p = self.run_cli(
            "sample", "--store", os.path.join(d, "store.json"), "--out", os.path.join(d, "s.csv")
        )
        self.assertEqual(p.returncode, 1)
        self.assertIn("--provider gemini", p.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
