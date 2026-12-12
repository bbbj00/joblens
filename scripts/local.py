#!/usr/bin/env python3
"""AWS 없이 JobLens 전체 흐름을 로컬에서 실행한다.

    python scripts/local.py collect stripe databricks --provider mock --limit 10
    python scripts/local.py serve                 # http://127.0.0.1:8000
    python scripts/local.py notify --to me@example.com
    python scripts/local.py status

LLM 제공자: --provider mock(기본, 키 불필요) | gemini(GEMINI_API_KEY, 무료 티어) | anthropic | bedrock
데이터는 data/local-store.json, 메일은 data/outbox/ 에 저장된다 (둘 다 git 에서 제외).
키는 채팅이 아니라 이 터미널의 환경변수로만 설정한다.
"""

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.stdout.reconfigure(encoding="utf-8")

from joblens import collector, localdev, notifier  # noqa: E402
from joblens.llm.factory import get_client  # noqa: E402
from joblens.store import FileStore  # noqa: E402

DATA = os.path.join(ROOT, "data")
STORE_PATH = os.path.join(DATA, "local-store.json")


def cmd_collect(a):
    store = FileStore(STORE_PATH)
    client = get_client({**os.environ, "LLM_PROVIDER": a.provider})
    stats = collector.run(a.boards, store, client, daily_cap=a.limit, only_targets=not a.all)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"저장: {STORE_PATH}")


def cmd_serve(a):
    store = FileStore(STORE_PATH)
    srv = localdev.make_server(store, os.path.join(ROOT, "web"), a.port)
    print(f"http://127.0.0.1:{a.port}  (Ctrl+C 로 종료)  공고 {len(store.by_status('done'))}건")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n종료")


def cmd_notify(a):
    store = FileStore(STORE_PATH)
    box = localdev.FileOutbox(os.path.join(DATA, "outbox"))
    n = notifier.run(store, box, a.sender or a.to, a.to, collector.today())
    print(f"{n}건 → {box.directory}")


def cmd_status(a):
    store = FileStore(STORE_PATH)
    jobs = store.all()
    by = {}
    for j in jobs:
        by[j.status] = by.get(j.status, 0) + 1
    print(
        json.dumps(
            {
                "total": len(jobs),
                "by_status": by,
                "usage_today": store.get_usage(collector.today()),
            },
            ensure_ascii=False,
        )
    )


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("boards", nargs="+")
    c.add_argument("--provider", default="mock", choices=["mock", "gemini", "anthropic", "bedrock"])
    c.add_argument("--limit", type=int, default=10, help="요약할 최대 건수(하루 상한 역할)")
    c.add_argument("--all", action="store_true", help="제목 필터를 끈다")
    c.set_defaults(fn=cmd_collect)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)
    n = sub.add_parser("notify")
    n.add_argument("--to", required=True)
    n.add_argument("--sender")
    n.set_defaults(fn=cmd_notify)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
