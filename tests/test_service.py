"""조회 API 와 알림 메일 테스트."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from joblens import api, notifier  # noqa: E402
from joblens.models import Job  # noqa: E402
from joblens.store import InMemoryStore  # noqa: E402


def job(
    i,
    company="Acme",
    title="Cloud Intern",
    tags=("aws", "python"),
    level="intern",
    status="done",
    posted="2026-12-01",
    notified=False,
):
    return Job(
        job_id=f"id{i}",
        source="greenhouse",
        company=company,
        title=title,
        location="Seoul",
        url=f"https://example.com/{i}",
        content="SECRET-FULL-TEXT",
        posted_at=posted,
        collected_at="2026-12-02",
        status=status,
        summary=[f"요약 {i}-1", f"요약 {i}-2", f"요약 {i}-3"] if status == "done" else [],
        tags=list(tags),
        experience_level=level,
        notified=notified,
    )


def store_with(*jobs):
    s = InMemoryStore()
    for j in jobs:
        s.put(j)
    return s


def get(store, route, params=None, path=None):
    ev = {"routeKey": route, "queryStringParameters": params, "pathParameters": path}
    r = api.handle(ev, store)
    return r["statusCode"], json.loads(r["body"]), r


class Api(unittest.TestCase):
    def setUp(self):
        self.s = store_with(
            job(1, posted="2026-12-01"),
            job(2, company="Beta", title="ML Intern", tags=("ml", "python"), posted="2026-12-05"),
            job(3, status="pending"),
            job(4, status="failed"),
        )

    def test_lists_only_done_newest_first(self):
        code, body, _ = get(self.s, "GET /jobs")
        self.assertEqual(code, 200)
        self.assertEqual([j["job_id"] for j in body["jobs"]], ["id2", "id1"])

    def test_does_not_expose_full_content_or_internal_fields(self):
        _, body, _ = get(self.s, "GET /jobs")
        for j in body["jobs"]:
            self.assertNotIn("content", j)
            self.assertNotIn("fail_reason", j)
            self.assertNotIn("SECRET-FULL-TEXT", json.dumps(j))

    def test_filters(self):
        self.assertEqual(get(self.s, "GET /jobs", {"tag": "ml"})[1]["count"], 1)
        self.assertEqual(get(self.s, "GET /jobs", {"company": "beta"})[1]["count"], 1)
        self.assertEqual(get(self.s, "GET /jobs", {"q": "요약 1-2"})[1]["count"], 1)
        self.assertEqual(get(self.s, "GET /jobs", {"level": "senior"})[1]["count"], 0)

    def test_limit_is_clamped_and_bad_values_ignored(self):
        self.assertEqual(len(get(self.s, "GET /jobs", {"limit": "1"})[1]["jobs"]), 1)
        self.assertEqual(len(get(self.s, "GET /jobs", {"limit": "abc"})[1]["jobs"]), 2)
        self.assertEqual(len(get(self.s, "GET /jobs", {"limit": "-5"})[1]["jobs"]), 1)

    def test_single_job_and_404s(self):
        self.assertEqual(get(self.s, "GET /jobs/{id}", path={"id": "id1"})[0], 200)
        self.assertEqual(
            get(self.s, "GET /jobs/{id}", path={"id": "id3"})[0], 404
        )  # pending 은 비공개
        self.assertEqual(get(self.s, "GET /jobs/{id}", path={"id": "nope"})[0], 404)
        self.assertEqual(get(self.s, "GET /unknown")[0], 404)

    def test_tags_counts(self):
        _, body, _ = get(self.s, "GET /tags")
        counts = {t["tag"]: t["count"] for t in body["tags"]}
        self.assertEqual(counts["python"], 2)
        self.assertEqual(counts["ml"], 1)

    def test_health_not_cached(self):
        code, _, r = get(self.s, "GET /health")
        self.assertEqual(code, 200)
        self.assertEqual(r["headers"]["cache-control"], "public, max-age=0")
        # 목록은 60초 캐시, 오류 응답은 캐시하지 않는다
        self.assertEqual(
            get(self.s, "GET /jobs")[2]["headers"]["cache-control"], "public, max-age=60"
        )
        self.assertEqual(get(self.s, "GET /nope")[2]["headers"]["cache-control"], "no-store")


class FakeSes:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send_email(self, **kw):
        if self.fail:
            raise RuntimeError("ses down")
        self.sent.append(kw)


class Notifier(unittest.TestCase):
    def test_no_new_jobs_sends_nothing(self):
        ses = FakeSes()
        n = notifier.run(
            store_with(job(1, notified=True), job(2, status="pending")),
            ses,
            "a@x.com",
            "b@x.com",
            "2026-12-12",
            log=lambda m: None,
        )
        self.assertEqual(n, 0)
        self.assertEqual(ses.sent, [])

    def test_sends_one_mail_and_marks_notified(self):
        s = store_with(job(1), job(2), job(3, notified=True))
        ses = FakeSes()
        n = notifier.run(s, ses, "a@x.com", "b@x.com", "2026-12-12", log=lambda m: None)
        self.assertEqual((n, len(ses.sent)), (2, 1))  # 두 건이어도 메일은 한 통
        msg = ses.sent[0]
        self.assertEqual(msg["Destination"]["ToAddresses"], ["b@x.com"])
        self.assertIn("새 공고 2건", msg["Message"]["Subject"]["Data"])
        body = msg["Message"]["Body"]["Text"]["Data"]
        self.assertIn("AI가 요약한", body)
        self.assertIn("https://example.com/1", body)
        self.assertNotIn("SECRET-FULL-TEXT", body)
        self.assertTrue(all(j.notified for j in s.by_status("done")))

    def test_second_run_does_not_resend(self):
        s, ses = store_with(job(1)), FakeSes()
        notifier.run(s, ses, "a@x.com", "b@x.com", "d", log=lambda m: None)
        notifier.run(s, ses, "a@x.com", "b@x.com", "d", log=lambda m: None)
        self.assertEqual(len(ses.sent), 1)

    def test_send_failure_keeps_jobs_unnotified(self):
        s = store_with(job(1))
        with self.assertRaises(RuntimeError):
            notifier.run(s, FakeSes(fail=True), "a@x.com", "b@x.com", "d", log=lambda m: None)
        self.assertFalse(s.get("id1").notified)  # 다음 실행에서 다시 시도된다

    def test_digest_is_capped(self):
        jobs = [job(i, posted=f"2026-11-{i % 28 + 1:02d}") for i in range(40)]
        subject, body, picked = notifier.build_digest(jobs, "d")
        self.assertEqual(len(picked), notifier.MAX_ITEMS)
        self.assertIn("외 10건은 다음 메일", body)


if __name__ == "__main__":
    unittest.main()
