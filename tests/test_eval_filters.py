"""평가 표본을 프롬프트 버전·모델별로 나눠 뽑기 (v1 기준선과 v2 를 섞어 채점하지 않기 위해)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import evaluation as ev  # noqa: E402
from test_evaluation import job  # noqa: E402


def jb(i, version, model="m-1"):
    j = job(i, provider="gemini")
    j.prompt_version, j.llm_model = version, model
    return j


class Filters(unittest.TestCase):
    def test_filter_by_prompt_version(self):
        jobs = [jb(1, "v1"), jb(2, "v2"), jb(3, "v2")]
        picked = ev.select_sample(jobs, 10, prompt_version="v2")
        self.assertEqual(sorted(j.job_id for j in picked), ["j002", "j003"])

    def test_filter_by_model(self):
        jobs = [jb(1, "v2", "a"), jb(2, "v2", "b")]
        self.assertEqual([j.job_id for j in ev.select_sample(jobs, 5, model="b")], ["j002"])

    def test_both_filters_combine(self):
        jobs = [jb(1, "v1", "a"), jb(2, "v2", "a"), jb(3, "v2", "b")]
        picked = ev.select_sample(jobs, 5, prompt_version="v2", model="a")
        self.assertEqual([j.job_id for j in picked], ["j002"])

    def test_no_filter_keeps_old_behaviour(self):
        jobs = [jb(1, "v1"), jb(2, "v2")]
        self.assertEqual(len(ev.select_sample(jobs, 5)), 2)

    def test_empty_after_filter_explains_the_filter(self):
        with self.assertRaises(ev.EvaluationError) as ctx:
            ev.select_sample([jb(1, "v1")], 5, prompt_version="v2")
        self.assertIn("v2", str(ctx.exception))

    def test_same_seed_gives_same_sample_with_filter(self):
        jobs = [jb(i, "v2") for i in range(1, 30)]
        a = [j.job_id for j in ev.select_sample(jobs, 5, seed=7, prompt_version="v2")]
        b = [j.job_id for j in ev.select_sample(jobs, 5, seed=7, prompt_version="v2")]
        self.assertEqual(a, b)


class MixedReportWarning(unittest.TestCase):
    def _report(self, versions):
        path = os.path.join(tempfile.mkdtemp(), "s.csv")
        ev.write_sample_csv(path, [jb(i, v) for i, v in enumerate(versions)])
        rows = ev.read_graded_csv(path)
        for r in rows:
            r["fact_error"], r["omission"], r["tags_ok"] = "0", "0", "1"
        return ev.render_markdown(ev.compute_report(rows), "2026-12-12")

    def test_mixed_versions_are_flagged(self):
        self.assertIn("섞여", self._report(["v1"] * 3 + ["v2"] * 3))

    def test_single_version_has_no_warning(self):
        self.assertNotIn("섞여", self._report(["v2"] * 6))


if __name__ == "__main__":
    unittest.main()
