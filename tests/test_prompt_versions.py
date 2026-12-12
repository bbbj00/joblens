"""프롬프트 버전 관리: v1 은 기준선으로 고정하고, v2 는 첫 채점(2026-12-12)에서 드러난 문제를 겨냥한다.

첫 채점(5건)에서 사실 오류 2건·누락 3건이 나왔다. 진단:
  - v1 의 3번째 줄 규칙이 "지원 시 알아둘 점(근무지·경력 등)" 이라 근무지(메타 정보)와 자격 요건(본문)이 한 문장에 섞였다.
  - "Familiarity with Python" 같은 약한 요구가 "역량이 요구된다"로 부풀려졌다.
  - 원문에 없는 라벨("초기 경력 단계")이 붙었고, 졸업 시기·근무지가 줄마다 들쭉날쭉하게 빠졌다.
"""

import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import summarizer  # noqa: E402
from joblens.llm.base import LLMClient, LLMResult  # noqa: E402
from joblens.models import Job  # noqa: E402
from test_pipeline import GOOD  # noqa: E402

V1_SHA256 = "110750a20f3c7aeec9753b6e4efd639adcf7433df11c375e8a52a81740b2ac1a"


class Capture(LLMClient):
    provider, model = "fake", "fake-1"

    def __init__(self):
        self.systems = []

    def complete(self, system, user, max_tokens=600):
        self.systems.append(system)
        return LLMResult(GOOD, 1, 1)


def job():
    return Job("id1", "greenhouse", "Acme", "Cloud Intern", "Seoul", "u", "We use AWS.")


class Versions(unittest.TestCase):
    def test_v1_is_frozen_as_the_baseline(self):
        # 이 해시가 바뀌면 첫 채점 결과(v1, 사실 오류 없음 3/5)를 재현할 수 없게 된다. 수정하지 말고 새 버전을 만든다.
        self.assertEqual(
            hashlib.sha256(summarizer.PROMPTS["v1"].encode("utf-8")).hexdigest(), V1_SHA256
        )

    def test_current_version_is_v2_and_used_by_default(self):
        self.assertEqual(summarizer.PROMPT_VERSION, "v2")
        cap = Capture()
        summarizer.summarize(job(), cap)
        self.assertEqual(cap.systems, [summarizer.PROMPTS["v2"]])

    def test_old_version_can_still_be_requested(self):
        cap = Capture()
        summarizer.summarize(job(), cap, version="v1")
        self.assertEqual(cap.systems, [summarizer.PROMPTS["v1"]])

    def test_unknown_version_is_rejected(self):
        with self.assertRaises(ValueError):
            summarizer.summarize(job(), Capture(), version="v999")


class V2Rules(unittest.TestCase):
    def setUp(self):
        self.p = summarizer.PROMPTS["v2"]

    def test_lines_have_separate_roles_and_location_is_not_mixed_with_requirements(self):
        for needle in ("1번째", "2번째", "3번째", "필수 자격", "근무지"):
            self.assertIn(needle, self.p)
        self.assertNotIn(
            "지원 시 알아둘 점(근무지·경력 등)", self.p
        )  # v1 의 섞이는 규칙이 없어야 한다
        self.assertIn("한 문장에 섞지", self.p)

    def test_strength_of_requirements_is_preserved(self):
        for needle in ("우대", "익숙", "부풀리지"):
            self.assertIn(needle, self.p)

    def test_numbers_and_timing_are_copied_not_rephrased(self):
        for needle in ("연차", "졸업", "원문 그대로"):
            self.assertIn(needle, self.p)

    def test_no_invented_labels(self):
        self.assertIn("라벨", self.p)

    def test_keeps_the_json_contract(self):
        for needle in ('"summary"', '"tags"', '"experience_level"', "JSON"):
            self.assertIn(needle, self.p)
        for level in summarizer.LEVELS:
            self.assertIn(level, self.p)

    def test_prompt_is_not_absurdly_long(self):
        self.assertLess(len(self.p), 2500)  # 무료 티어 토큰·지연 부담을 키우지 않는다


if __name__ == "__main__":
    unittest.main()
