// 정적 모드용 클라이언트 필터. src/joblens/api.py 의 list_jobs / list_tags 와 같은 규칙이어야 한다
// (tests/test_static_site.py 가 node 로 두 구현의 결과를 비교한다).
(function (root) {
  function filterJobs(jobs, params) {
    const tag = String(params.tag || "").trim().toLowerCase();
    const q = String(params.q || "").trim().toLowerCase();
    const company = String(params.company || "").trim().toLowerCase();
    const level = String(params.level || "").trim().toLowerCase();
    let out = jobs.slice();
    if (tag) out = out.filter((j) => (j.tags || []).includes(tag));
    if (company) out = out.filter((j) => String(j.company).toLowerCase().includes(company));
    if (level) out = out.filter((j) => j.experience_level === level);
    if (q) {
      out = out.filter((j) =>
        [j.title, j.company, ...(j.summary || []), ...(j.tags || [])].join(" ").toLowerCase().includes(q));
    }
    return out;
  }

  function topTags(jobs, limit) {
    const c = new Map();
    jobs.forEach((j) => (j.tags || []).forEach((t) => c.set(t, (c.get(t) || 0) + 1)));
    // 개수 내림차순, 같으면 먼저 나온 순서 (python Counter.most_common 과 같은 안정 정렬)
    return Array.from(c.entries())
      .map(([tag, count], i) => ({ tag, count, i }))
      .sort((a, b) => b.count - a.count || a.i - b.i)
      .slice(0, limit || 30)
      .map(({ tag, count }) => ({ tag, count }));
  }

  const api = { filterJobs, topTags };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.JobLensFilter = api;
})(typeof window !== "undefined" ? window : globalThis);
