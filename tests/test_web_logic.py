"""web/filter.js 순수 로직 테스트 (node). 이번 UI 개편에서 실제로 문제가 됐던 사례를 고정한다.

서버 API(api.list_jobs)의 q 검색은 부분 일치이고 화면 검색은 단어 시작 일치다. 의도된 차이라서 둘이 같은 결과를 내는지는
검사하지 않는다 (예전 패리티 테스트는 이 규칙 변경으로 이 파일의 테스트로 대체됨).
"""

import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILTER_JS = os.path.join(ROOT, "web", "filter.js")

RUNNER = r"""
const F = require(process.argv[1]);
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const jobs = input.jobs;
const ids = (list) => list.map((j) => j.job_id);
const S = (o) => Object.assign({ q: '', level: '', companies: new Set(), tags: new Set() }, o || {});
const out = {};
for (const [name, spec] of Object.entries(input.cases)) {
  switch (spec.fn) {
    case 'search': out[name] = ids(jobs.filter((j) => F.matches(j, S({ q: spec.q })))); break;
    case 'filter': out[name] = ids(jobs.filter((j) => F.matches(j, S({ level: spec.level || '', companies: new Set(spec.companies || []), tags: new Set(spec.tags || []) })))); break;
    case 'jobTags': out[name] = F.jobTags(jobs.find((j) => j.job_id === spec.id)); break;
    case 'relDate': out[name] = F.relDate(spec.iso, Date.parse(spec.now)); break;
    case 'group': out[name] = F.groupJobs(jobs, spec.sort).map((g) => ({ n: g.items.length, head: g.head.job_id, items: ids(g.items) })); break;
    case 'why': { const toks = F.tokensOf(spec.q); const g = F.groupJobs(jobs.filter((j) => F.searchOk(j, spec.q)), 'new').find((x) => x.items.some((i) => i.job_id === spec.id)); out[name] = F.whyLines(g, toks); break; }
    case 'marks': out[name] = F.markRanges(spec.text, F.tokensOf(spec.q)); break;
    case 'sortTags': out[name] = F.sortTags(spec.items, new Map(Object.entries(spec.counts)), new Set(spec.fav)); break;
    case 'sortNames': out[name] = F.sortNames(spec.names, new Set(spec.fav)); break;
    case 'tagCounts': out[name] = Object.fromEntries(F.tagCounts(jobs)); break;
    case 'misc': out[name] = { placeLabel: spec.locs.map((l) => F.placeLabel(l)), pretty: spec.pretty.map((t) => F.pretty(t)), canon: spec.canon.map((t) => F.canon(t)) }; break;
  }
}
console.log(JSON.stringify(out));
"""


def job(i, **kw):
    base = dict(
        job_id=i,
        company="Acme",
        title="Software Engineer",
        location="Seoul",
        url="https://x/" + i,
        posted_at="2026-12-01T00:00:00Z",
        summary=["하는 일", "필수 자격", "근무지"],
        tags=[],
        experience_level="intern",
        llm_provider="gemini",
    )
    base.update(kw)
    return base


JOBS = [
    job(
        "cloud",
        title="Cloud Engineer Intern",
        tags=["intern", "cloud", "python"],
        summary=["클라우드 인프라를 운영합니다.", "Kubernetes 경험", "서울 근무"],
    ),
    job(
        "databricks",
        company="Databricks",
        title="Data Engineer",
        tags=["databricks", "spark"],
        summary=["데이터 플랫폼", "Scala 경험", "근무지는 Seoul"],
    ),
    job(
        "california",
        company="Stripe",
        title="Frontend Engineer",
        location="Mountain View, California",
        tags=["javascript", "frontend"],
    ),
    job(
        "cpp",
        company="Stripe",
        title="Systems Engineer",
        tags=["c++", "software_engineer"],
        summary=["시스템", "C++ 숙련", "서울"],
    ),
    job(
        "korean",
        company="네이버",
        title="백엔드 개발자",
        location="서울 강남구",
        tags=["java"],
        experience_level="new_grad",
    ),
    # 같은 회사+제목, 근무지만 다른 공고 3건 (묶기 대상)
    job(
        "g1",
        company="Stripe",
        title="PhD Data Scientist, Intern",
        location="Toronto",
        posted_at="2026-10-01T00:00:00Z",
        tags=["python", "sql", "data science", "toronto", "stripe", "phd"],
    ),
    job(
        "g2",
        company="Stripe",
        title="PhD Data Scientist, Intern",
        location="New York, Seattle",
        posted_at="2026-11-05T00:00:00Z",
        tags=["python", "software engineering"],
    ),
    # 제목은 g1·g2 와 같지만 회사가 다르다: 묶이면 안 된다
    job(
        "dbx_ds",
        company="Databricks",
        title="PhD Data Scientist, Intern",
        location="Toronto",
        posted_at="2026-11-20T00:00:00Z",
    ),
    job(
        "old",
        company="Databricks",
        title="Software Engineering Intern (2027)",
        location="Bellevue",
        posted_at="2023-08-04T00:00:00Z",
        tags=["python"],
        experience_level="junior",
    ),
]

CASES = {
    # ---- 검색 ----
    "c": dict(fn="search", q="c"),
    "ca": dict(fn="search", q="ca"),
    "cl": dict(fn="search", q="Cl"),
    "py": dict(fn="search", q="py"),
    "and": dict(fn="search", q="stripe python"),
    "cpp": dict(fn="search", q="c++"),
    "ko": dict(fn="search", q="서"),
    "ko2": dict(fn="search", q="백엔"),
    "mid": dict(fn="search", q="ython"),  # 단어 중간부터는 안 걸린다
    "sum1": dict(fn="search", q="k"),  # 요약은 1글자 검색 대상이 아니다
    "sum2": dict(fn="search", q="ku"),  # 요약은 2글자부터
    "none": dict(fn="search", q="zzzz"),
    "empty": dict(fn="search", q="   "),
    # ---- 필터 ----
    "lv": dict(fn="filter", level="new_grad"),
    "co": dict(fn="filter", companies=["Databricks"]),
    "tag_alias": dict(
        fn="filter", tags=["software engineer"]
    ),  # software_engineer·software engineering 가 하나로
    "tag_and": dict(fn="filter", tags=["python", "sql"]),
    # ---- 태그 표시 ----
    "tags_g1": dict(fn="jobTags", id="g1"),
    "tags_cpp": dict(fn="jobTags", id="cpp"),
    "tags_cloud": dict(fn="jobTags", id="cloud"),
    "counts": dict(fn="tagCounts"),
    # ---- 날짜 ----
    "d0": dict(fn="relDate", iso="2026-12-13T01:00:00Z", now="2026-12-13T09:00:00Z"),
    "d6": dict(fn="relDate", iso="2026-12-07T09:00:00Z", now="2026-12-13T09:00:00Z"),
    "d7": dict(fn="relDate", iso="2026-12-06T09:00:00Z", now="2026-12-13T09:00:00Z"),
    "d29": dict(fn="relDate", iso="2026-11-14T09:00:00Z", now="2026-12-13T09:00:00Z"),
    "d30": dict(fn="relDate", iso="2026-11-13T09:00:00Z", now="2026-12-13T09:00:00Z"),
    "d364": dict(fn="relDate", iso="2025-12-14T09:00:00Z", now="2026-12-13T09:00:00Z"),
    "d365": dict(fn="relDate", iso="2025-12-13T09:00:00Z", now="2026-12-13T09:00:00Z"),
    "d3y": dict(fn="relDate", iso="2023-08-04T00:00:00Z", now="2026-12-13T09:00:00Z"),
    "dbad": dict(fn="relDate", iso="", now="2026-12-13T09:00:00Z"),
    # ---- 묶기 ----
    "group_new": dict(fn="group", sort="new"),
    "group_old": dict(fn="group", sort="old"),
    # ---- 근거 줄 / 강조 ----
    "why_loc": dict(fn="why", q="ca", id="california"),
    "why_title": dict(fn="why", q="cl", id="cloud"),
    "why_sum": dict(fn="why", q="ku", id="cloud"),
    "marks": dict(fn="marks", text="Software Engineer, Early Career", q="ca"),
    "marks_two": dict(fn="marks", text="Stripe Python Engineer", q="st py"),
    "marks_none": dict(fn="marks", text="Databricks", q="c"),
    # ---- 정렬 ----
    "sort_tags": dict(
        fn="sortTags",
        items=["java", "python", "go", "ruby"],
        counts={"java": 16, "python": 15, "go": 5, "ruby": 11},
        fav=["go"],
    ),
    "sort_tags_tie": dict(
        fn="sortTags", items=["b", "a", "c"], counts={"a": 2, "b": 2, "c": 1}, fav=[]
    ),
    "sort_names": dict(fn="sortNames", names=["Databricks", "Stripe", "Acme"], fav=["Stripe"]),
    # ---- 표기 ----
    "misc": dict(
        fn="misc",
        locs=["", "Seoul", "San Francisco, New York City, Seattle", "A;B"],
        pretty=["javascript", "phd", "machine learning", "a/b testing"],
        canon=["Software_Engineer", " SQL ", "Internship"],
    ),
}


def run():
    p = subprocess.run(
        ["node", "-e", RUNNER, FILTER_JS],
        input=json.dumps({"jobs": JOBS, "cases": CASES}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@unittest.skipUnless(shutil.which("node"), "node 가 없어 건너뜀")
class WebLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run()

    def assertSet(self, name, expected):
        self.assertEqual(sorted(self.r[name]), sorted(expected), name)

    # ---- 검색 (이번 개편의 핵심 사례) ----
    def test_one_letter_matches_only_words_that_start_with_it(self):
        # 예전 부분 일치는 'c' 가 Databricks·Stripe 처럼 단어 가운데에 있어도 걸려 31건 중 29건이 나왔다
        self.assertSet("c", ["cloud", "california", "cpp"])  # Cloud · California · C++ 만

    def test_c_does_not_match_inside_words(self):
        for jid in ("databricks", "old", "g1", "g2", "korean"):  # Databricks 의 가운데 c 등
            self.assertNotIn(jid, self.r["c"])

    def test_two_letters_narrow_further(self):
        self.assertSet("ca", ["california"])

    def test_case_insensitive(self):
        self.assertSet("cl", ["cloud"])

    def test_python_prefix_and_midword(self):
        self.assertSet("py", ["cloud", "g1", "g2", "old"])
        self.assertEqual(self.r["mid"], [])  # 'ython' 은 단어 중간이라 안 걸린다

    def test_multiple_words_are_anded(self):
        self.assertSet("and", ["g1", "g2"])  # cloud 는 python 은 있지만 Stripe 가 아니다

    def test_cplusplus_is_searchable(self):
        self.assertEqual(self.r["cpp"], ["cpp"])

    def test_korean_word_start(self):
        self.assertEqual(
            self.r["ko"], ["korean"]
        )  # 근무지 '서울 강남구'. 다른 공고 요약의 '서울'은 1글자라 제외
        self.assertEqual(self.r["ko2"], ["korean"])  # '백엔드' 의 '백엔'

    def test_summary_is_searched_only_from_two_letters(self):
        self.assertEqual(
            self.r["sum1"], []
        )  # 요약에만 있는 'Kubernetes' 는 1글자('k')로는 안 걸린다
        self.assertEqual(self.r["sum2"], ["cloud"])  # 2글자('ku')부터 걸린다

    def test_no_match_and_blank_query(self):
        self.assertEqual(self.r["none"], [])
        self.assertEqual(len(self.r["empty"]), len(JOBS))  # 공백만 입력하면 필터하지 않는다

    # ---- 필터 ----
    def test_level_company_and_tag_filters(self):
        self.assertEqual(self.r["lv"], ["korean"])
        self.assertSet("co", ["databricks", "dbx_ds", "old"])
        self.assertEqual(self.r["tag_and"], ["g1"])  # 선택한 태그는 모두 가져야 한다 (AND)

    def test_aliased_tags_are_one_filter(self):
        # software_engineer(cpp) 와 software engineering(g2) 가 'software engineer' 하나로 합쳐진다
        self.assertSet("tag_alias", ["cpp", "g2"])

    # ---- 태그 표시 ----
    def test_display_tags_hide_company_level_and_place(self):
        self.assertEqual(
            self.r["tags_g1"], ["python", "sql", "data science", "phd"]
        )  # stripe(회사)·toronto(근무지) 제외
        self.assertEqual(self.r["tags_cpp"], ["c++", "software engineer"])  # 별칭 정리
        self.assertEqual(self.r["tags_cloud"], ["cloud", "python"])  # intern(경력) 제외

    def test_tag_counts_use_normalized_tags(self):
        self.assertEqual(self.r["counts"]["software engineer"], 2)
        self.assertNotIn("intern", self.r["counts"])
        self.assertNotIn("toronto", self.r["counts"])

    # ---- 날짜 ----
    def test_relative_dates_and_old_flag(self):
        e = lambda k, text, old: self.assertEqual(self.r[k], {"text": text, "old": old}, k)
        e("d0", "오늘", False)
        e("d6", "6일 전", False)
        e("d7", "1주 전", False)
        e("d29", "4주 전", False)
        e("d30", "1개월 전", False)
        e("d364", "12개월 전", False)
        e("d365", "1년 전", True)  # 정확히 1년부터 '오래된 공고'
        e("d3y", "3년 전", True)
        e("dbad", "", False)  # 날짜가 없거나 깨져도 오류 없이 빈 문자열

    # ---- 묶기 ----
    def test_same_company_and_title_are_grouped_newest_first(self):
        g = {x["head"]: x for x in self.r["group_new"]}
        self.assertEqual(g["g2"]["items"], ["g2", "g1"])  # 대표는 가장 최근 게시 공고
        self.assertEqual(g["g2"]["n"], 2)
        self.assertEqual(len(self.r["group_new"]), len(JOBS) - 1)  # g1·g2 만 합쳐진다
        self.assertEqual(g["dbx_ds"]["n"], 1)  # 같은 제목이어도 다른 회사는 따로 둔다

    def test_group_sort_order(self):
        new = [x["head"] for x in self.r["group_new"]]
        old = [x["head"] for x in self.r["group_old"]]
        self.assertEqual(new[-1], "old")  # 2023 공고가 최신순에서 맨 끝
        self.assertEqual(old[0], "old")  # 오래된순에서는 맨 앞

    # ---- 근거 줄 / 강조 ----
    def test_why_line_for_hidden_location(self):
        self.assertEqual(
            self.r["why_loc"], [{"label": "근무지", "text": "Mountain View · California"}]
        )

    def test_no_why_line_when_match_is_visible(self):
        self.assertEqual(self.r["why_title"], [])  # 제목에 보이는 'Cloud'

    def test_why_line_for_summary_only_hit(self):
        self.assertEqual(self.r["why_sum"], [{"label": "요약", "text": "Kubernetes 경험"}])

    def test_mark_ranges_cover_only_word_starts(self):
        self.assertEqual(self.r["marks"], [[25, 27]])  # 'Career' 의 'Ca' 만
        self.assertEqual(self.r["marks_two"], [[0, 2], [7, 9]])
        self.assertEqual(self.r["marks_none"], [])  # Databricks 의 가운데 c 는 강조하지 않는다

    # ---- 정렬 ----
    def test_favorites_first_then_count_then_name(self):
        self.assertEqual(self.r["sort_tags"], ["go", "java", "python", "ruby"])
        self.assertEqual(self.r["sort_tags_tie"], ["a", "b", "c"])
        self.assertEqual(self.r["sort_names"], ["Stripe", "Acme", "Databricks"])

    # ---- 표기 ----
    def test_labels(self):
        m = self.r["misc"]
        self.assertEqual(
            m["placeLabel"], ["근무지 미기재", "Seoul", "San Francisco 외 2곳", "A 외 1곳"]
        )
        self.assertEqual(m["pretty"], ["JavaScript", "PhD", "Machine Learning", "A/B 테스트"])
        self.assertEqual(m["canon"], ["software engineer", "sql", "intern"])


if __name__ == "__main__":
    unittest.main()
