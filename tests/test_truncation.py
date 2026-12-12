"""문장 중간 절단 방지.

v2 채점(2026-12-12, 16건)에서 summary_2 가 문장 중간에서 끊긴 건이 6건 나왔다. 6건 모두 정확히 200자였고,
원인은 parse_response 가 문장마다 [:200] 으로 무조건 자른 것이었다. 지금은 길면 재시도하고, 그래도 길면 경계에서 "…" 로 줄인다.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import summarizer  # noqa: E402
from joblens.llm.base import LLMClient, LLMResult  # noqa: E402
from joblens.models import Job  # noqa: E402


def reply(s1="가" * 20, s2="나" * 20, s3="다" * 20):
    return json.dumps(
        {"summary": [s1, s2, s3], "tags": ["aws"], "experience_level": "intern"}, ensure_ascii=False
    )


class Scripted(LLMClient):
    provider, model = "fake", "fake-1"

    def __init__(self, replies):
        self.replies, self.users, self.systems = list(replies), [], []

    def complete(self, system, user, max_tokens=600):
        self.systems.append(system)
        self.users.append(user)
        return LLMResult(self.replies.pop(0), 100, 50)


def job():
    return Job("id1", "greenhouse", "Acme", "Cloud Intern", "Seoul", "u", "We use AWS.")


LONG = ("원문에 있는 긴 문장입니다 " * 30).strip()  # 200자를 훌쩍 넘는 한국어 문장


class NoSilentCut(unittest.TestCase):
    def test_parse_response_does_not_cut_at_200(self):
        d = summarizer.parse_response(reply(s2="가" * 250))
        self.assertEqual(len(d["summary"][1]), 250)


class RetryWhenTooLong(unittest.TestCase):
    def test_short_enough_needs_a_single_call(self):
        llm = Scripted([reply(s2="나" * summarizer.SOFT_MAX_CHARS)])  # 경계값은 허용
        s = summarizer.summarize(job(), llm)
        self.assertEqual(len(llm.users), 1)
        self.assertEqual(len(s.summary[1]), summarizer.SOFT_MAX_CHARS)

    def test_too_long_triggers_one_retry_with_a_hint(self):
        llm = Scripted([reply(s2="가" * 400), reply(s2="나" * 50)])
        s = summarizer.summarize(job(), llm)
        self.assertEqual(len(llm.users), 2)
        self.assertNotIn("너무 길", llm.users[0])
        self.assertIn("너무 길", llm.users[1])  # 두 번째 요청에만 힌트
        self.assertEqual(s.summary[1], "나" * 50)
        self.assertEqual((s.input_tokens, s.output_tokens), (200, 100))  # 재시도 토큰도 합산

    def test_system_prompt_is_unchanged_on_retry(self):
        llm = Scripted([reply(s2="가" * 400), reply()])
        summarizer.summarize(job(), llm)
        self.assertEqual(llm.systems[0], llm.systems[1])
        self.assertEqual(llm.systems[0], summarizer.PROMPTS[summarizer.PROMPT_VERSION])

    def test_retry_is_bounded(self):
        llm = Scripted([reply(s2=LONG)] * 5)
        summarizer.summarize(job(), llm)
        self.assertEqual(len(llm.users), 2)  # 기본 max_retries=1


class FallbackShortening(unittest.TestCase):
    def test_still_too_long_is_shortened_at_a_boundary_with_ellipsis(self):
        llm = Scripted([reply(s2=LONG), reply(s2=LONG)])
        s = summarizer.summarize(job(), llm)
        out = s.summary[1]
        self.assertLessEqual(len(out), summarizer.HARD_MAX_CHARS)
        self.assertTrue(out.endswith("…"))
        self.assertTrue(LONG.startswith(out[:-1].rstrip()))  # 원문의 앞부분 그대로
        self.assertFalse(out[:-1].endswith("원문에 있는 긴 문장입니다 원"))  # 단어 중간이 아니다

    def test_in_between_length_after_retry_is_kept_whole(self):
        mid = "다" * (summarizer.SOFT_MAX_CHARS + 20)
        self.assertLessEqual(len(mid), summarizer.HARD_MAX_CHARS)
        llm = Scripted([reply(s2=mid), reply(s2=mid)])
        self.assertEqual(summarizer.summarize(job(), llm).summary[1], mid)

    def test_shorten_helper(self):
        self.assertEqual(summarizer.shorten("짧다", 10), "짧다")
        out = summarizer.shorten("alpha beta gamma delta", 12)
        self.assertEqual(out, "alpha beta…")
        self.assertLessEqual(
            len(summarizer.shorten("x" * 50, 12)), 12
        )  # 공백이 없어도 상한을 지킨다


class SchemaViolationsStillWork(unittest.TestCase):
    def test_schema_error_still_retries_then_fails(self):
        llm = Scripted(["garbage", "still garbage"])
        with self.assertRaises(summarizer.SummaryError):
            summarizer.summarize(job(), llm)
        self.assertEqual(len(llm.users), 2)


if __name__ == "__main__":
    unittest.main()
