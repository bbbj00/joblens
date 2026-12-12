#!/usr/bin/env python3
"""GitHub Actions 용 파이프라인: 수집 → 요약 → 정적 사이트(_site) + 알림 본문(out/) 생성.

    python scripts/pipeline.py run            # 환경변수: GEMINI_API_KEY(Secret), LLM_PROVIDER, DAILY_LLM_CAP, ALLOW_MOCK
    python scripts/pipeline.py mark-notified  # Issue 게시에 성공한 뒤 호출

종료 코드: 0 정상 / 2 설정 오류(mock 게시 거부 등) / 3 요약이 중단됨(키·모델 오류) — 3 이면 배포하지 않는다.
공고 본문은 state 파일에 쓰지 않는다. 키는 환경변수로만 받고 출력하지 않는다.
"""

import argparse
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.stdout.reconfigure(encoding="utf-8")

from joblens import collector, notifier  # noqa: E402
from joblens.llm.factory import get_client  # noqa: E402
from joblens.static_export import MockSummaryError, export_jobs, load_boards  # noqa: E402
from joblens.store import FileStore  # noqa: E402


def _truthy(v):
    return str(v or "").strip().lower() in ("1", "true", "yes")


def _paths(a):
    return a.state, a.site, a.out


def cmd_run(a, env=os.environ):
    state, site, out = _paths(a)
    provider = env.get("LLM_PROVIDER", "gemini")
    allow_mock = _truthy(env.get("ALLOW_MOCK"))
    if provider == "mock" and not allow_mock:
        print("오류: mock 제공자로는 게시하지 않습니다 (로컬 미리보기만 ALLOW_MOCK=true).", file=sys.stderr)
        return 2
    try:
        with open(a.boards, encoding="utf-8") as f:
            boards = load_boards(f.read())
        cap = int(env.get("DAILY_LLM_CAP", collector.DEFAULT_DAILY_CAP))
        client = get_client({**env, "LLM_PROVIDER": provider})
    except Exception as exc:  # 키 누락 등: 값은 메시지에 없다
        print(f"오류: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    store = FileStore(state, keep_content=False)
    stats = collector.run(boards, store, client, daily_cap=cap)
    print(json.dumps(stats, ensure_ascii=False))

    try:
        data = export_jobs(store, collector.now_iso(), allow_mock=allow_mock)
    except MockSummaryError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 2
    if data["count"] == 0 and not allow_mock:
        print("오류: 요약이 끝난 공고가 아직 없어 게시하지 않습니다.", file=sys.stderr)
        return 2

    shutil.rmtree(site, ignore_errors=True)
    os.makedirs(os.path.join(site, "data"))
    for name in ("index.html", "filter.js"):
        shutil.copy(os.path.join(a.web, name), site)
    with open(os.path.join(site, "config.json"), "w", encoding="utf-8") as f:
        json.dump({"mode": "static", "dataUrl": "data/jobs.json"}, f)
    with open(os.path.join(site, "data", "jobs.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    open(os.path.join(site, ".nojekyll"), "w").close()

    os.makedirs(out, exist_ok=True)
    for name in ("digest.md", "digest_ids.json"):
        p = os.path.join(out, name)
        if os.path.exists(p):
            os.remove(p)
    fresh = [j for j in store.by_status("done") if not j.notified]
    if fresh:
        subject, body, picked = notifier.build_digest(fresh, collector.today())
        with open(os.path.join(out, "digest.md"), "w", encoding="utf-8") as f:
            f.write(f"{subject}\n\n{body}\n")
        with open(os.path.join(out, "digest_ids.json"), "w", encoding="utf-8") as f:
            json.dump({"subject": subject, "ids": [j.job_id for j in picked]}, f, ensure_ascii=False)
    if stats["aborted"]:
        print(f"요약이 중단되었습니다: {stats['aborted']}", file=sys.stderr)
        return 3
    return 0


def cmd_mark_notified(a):
    state, _, out = _paths(a)
    p = os.path.join(out, "digest_ids.json")
    if not os.path.isfile(p):
        print("알릴 공고 없음")
        return 0
    with open(p, encoding="utf-8") as f:
        ids = json.load(f)["ids"]
    store = FileStore(state, keep_content=False)
    n = 0
    for i in ids:
        job = store.get(i)
        if job is not None and not job.notified:
            job.notified = True
            store.put(job)
            n += 1
    print(f"notified 표시 {n}건")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run", "mark-notified"])
    ap.add_argument("--state", default=os.path.join(ROOT, "state", "store.json"))
    ap.add_argument("--site", default=os.path.join(ROOT, "_site"))
    ap.add_argument("--out", default=os.path.join(ROOT, "out"))
    ap.add_argument("--web", default=os.path.join(ROOT, "web"))
    ap.add_argument("--boards", default=os.path.join(ROOT, "config", "boards.txt"))
    a = ap.parse_args(argv)
    return cmd_run(a) if a.cmd == "run" else cmd_mark_notified(a)


if __name__ == "__main__":
    sys.exit(main())
