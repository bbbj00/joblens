// JobLens 화면의 순수 로직 (DOM 을 쓰지 않는다 → node 로 테스트: tests/test_web_logic.py).
// 규칙의 근거와 결정 기록: docs/designs/ui-redesign-2026-12-13.md
// 주의: 서버 API(src/joblens/api.py)의 q 검색은 부분 일치이고, 이 파일의 검색은 단어 시작 일치다 (의도된 차이).
(function (root) {
  "use strict";

  const LEVELS = [["intern", "인턴"], ["new_grad", "신입"], ["junior", "주니어"]];

  // ---------- 태그 정규화·분류 (표시 전용, 저장 데이터는 그대로) ----------
  const ALIAS = {
    software_engineer: "software engineer", "software engineering": "software engineer", "data analysis": "data analyst",
    "forward deployed engineer": "fde", internship: "intern", new_grad: "new grad", fullstack: "full-stack", "full stack": "full-stack",
  };
  const NOISE = new Set(["intern", "new grad", "junior", "entry level", "remote"]); // 경력·근무 형태는 다른 필터가 담당
  const CATS = [
    ["언어", ["java", "python", "javascript", "typescript", "go", "ruby", "sql", "scala", "kotlin", "swift", "rust", "php", "c++", "c#", "r"]],
    ["직무", ["software engineer", "frontend", "backend", "full-stack", "machine learning", "data science", "data analyst", "security", "fde", "devops", "sre", "technical operations"]],
    ["분야", ["ai", "cloud", "fintech", "llm", "mlops", "a/b testing"]],
    ["학력", ["phd", "master", "high school"]],
  ];
  const PRETTY = {
    javascript: "JavaScript", typescript: "TypeScript", sql: "SQL", ai: "AI", fde: "FDE", phd: "PhD", "c++": "C++", "c#": "C#",
    "a/b testing": "A/B 테스트", mlops: "MLOps", llm: "LLM", sre: "SRE", devops: "DevOps", php: "PHP", "full-stack": "Full-stack", go: "Go", r: "R",
  };
  const canon = (t) => { const x = String(t).trim().toLowerCase(); return ALIAS[x] || x; };
  const pretty = (t) => PRETTY[t] || String(t).replace(/\b\w/g, (m) => m.toUpperCase());

  // ---------- 근무지·날짜 ----------
  const places = (loc) => String(loc || "").split(/[,;]/).map((s) => s.trim()).filter(Boolean);
  function placeLabel(loc) {
    const p = places(loc);
    if (!p.length) return "근무지 미기재";
    return p[0] + (p.length > 1 ? " 외 " + (p.length - 1) + "곳" : "");
  }
  function relDate(iso, now) {
    const t = Date.parse(iso);
    if (isNaN(t)) return { text: "", old: false };
    const d = Math.floor((now - t) / 86400000);
    if (d < 1) return { text: "오늘", old: false };
    if (d < 7) return { text: d + "일 전", old: false };
    if (d < 30) return { text: Math.floor(d / 7) + "주 전", old: false };
    if (d < 365) return { text: Math.floor(d / 30) + "개월 전", old: false };
    return { text: Math.floor(d / 365) + "년 전", old: true }; // 1년 이상은 "오래된 공고"
  }

  function jobTags(j) { // 정규화 + 회사명·경력·근무지와 겹치는 태그 제외
    const co = String(j.company).toLowerCase();
    const ps = new Set(places(j.location).map((p) => p.toLowerCase()));
    const out = [];
    for (const raw of j.tags || []) {
      const t = canon(raw);
      if (NOISE.has(t) || t === co || ps.has(t) || out.includes(t)) continue;
      out.push(t);
    }
    return out;
  }

  // ---------- 검색: 단어 시작 일치 ----------
  const norm = (x) => String(x).toLowerCase().replace(/[^\p{L}\p{N}+#]+/gu, " ").trim();
  const tokensOf = (q) => norm(q).split(" ").filter(Boolean);
  const wordStart = (text, tok) => (" " + norm(text)).includes(" " + tok);
  const coreHit = (j, tok) => [j.title, j.company, j.location, ...(j.tags || [])].some((t) => wordStart(t, tok));
  const sumHit = (j, tok) => tok.length >= 2 && (j.summary || []).some((t) => wordStart(t, tok)); // 요약은 2글자부터
  const searchOk = (j, q) => tokensOf(q).every((t) => coreHit(j, t) || sumHit(j, t));

  function markRanges(text, toks) { // 강조할 [시작, 끝) 구간 (단어 앞부분만)
    const src = String(text), out = [];
    if (!toks.length) return out;
    for (const m of src.matchAll(/[\p{L}\p{N}+#]+/gu)) {
      const w = m[0].toLowerCase();
      for (const t of toks) if (w.startsWith(t)) { out.push([m.index, m.index + t.length]); break; }
    }
    return out;
  }

  function matches(j, s) {
    if (s.level && j.experience_level !== s.level) return false;
    if (s.companies && s.companies.size && !s.companies.has(j.company)) return false;
    if (s.tags && s.tags.size) { const jt = jobTags(j); for (const t of s.tags) if (!jt.includes(t)) return false; }
    if (String(s.q || "").trim() && !searchOk(j, s.q)) return false;
    return true;
  }

  // ---------- 묶기·정렬 ----------
  function groupJobs(jobs, sort) { // 같은 회사+제목은 한 행으로 (표시 단계에서만)
    const map = new Map();
    for (const j of jobs) { const k = j.company + "\u0000" + j.title; if (!map.has(k)) map.set(k, []); map.get(k).push(j); }
    const key = (g) => g.head.posted_at || "";
    const groups = [...map.entries()].map(([k, items]) => {
      items.sort((a, b) => (b.posted_at || "").localeCompare(a.posted_at || ""));
      return { key: k, items, head: items[0] };
    });
    groups.sort((a, b) => (sort === "old" ? key(a).localeCompare(key(b)) : key(b).localeCompare(key(a))));
    return groups;
  }
  function tagCounts(jobs) {
    const m = new Map();
    for (const j of jobs) for (const t of jobTags(j)) m.set(t, (m.get(t) || 0) + 1);
    return m;
  }
  // R8 즐겨찾기 먼저 → R4 건수 내림차순 → 이름순
  const sortTags = (items, counts, fav) => items.slice().sort((x, y) => (fav.has(y) - fav.has(x)) || (counts.get(y) || 0) - (counts.get(x) || 0) || x.localeCompare(y));
  const sortNames = (names, fav) => names.slice().sort((x, y) => (fav.has(y) - fav.has(x)) || x.localeCompare(y));

  // 화면에 보이지 않는 곳(숨은 근무지·태그·요약)에서만 걸렸을 때 그 근거 (S5)
  function whyLines(g, toks) {
    const multi = g.items.length > 1;
    const mj = g.items.find((it) => toks.every((t) => coreHit(it, t) || sumHit(it, t))) || g.head;
    const shown = [mj.title, mj.company, multi ? "" : placeLabel(mj.location)].join(" ");
    const out = [], seen = new Set();
    for (const t of toks) {
      if (wordStart(shown, t)) continue;
      let r = null;
      if (wordStart(mj.location, t)) r = { label: "근무지", text: places(mj.location).join(" · ") };
      else {
        const tg = (mj.tags || []).filter((x) => wordStart(x, t));
        if (tg.length) r = { label: "태그", text: tg.map((x) => pretty(canon(x))).join(", ") };
      }
      if (!r && t.length >= 2) { const line = (mj.summary || []).find((x) => wordStart(x, t)); if (line) r = { label: "요약", text: line }; }
      if (r && !seen.has(r.label + r.text)) { seen.add(r.label + r.text); out.push(r); }
    }
    return out.slice(0, 2);
  }

  const api = {
    LEVELS, CATS, canon, pretty, places, placeLabel, relDate, jobTags,
    norm, tokensOf, wordStart, coreHit, sumHit, searchOk, markRanges, matches,
    groupJobs, tagCounts, sortTags, sortNames, whyLines,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.JobLensFilter = api;
})(typeof window !== "undefined" ? window : globalThis);
