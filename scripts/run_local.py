#!/usr/bin/env python3
"""로컬 샘플 실행: 공고를 수집·요약해 JSON 으로 출력한다 (AWS 불필요, 메모리 저장).

사용법 (키는 채팅이 아니라 이 터미널에서만 설정):
    # PowerShell
    $env:ANTHROPIC_API_KEY = "<발급받은 키>"
    python scripts/run_local.py stripe airbnb --limit 5

옵션:
    --limit N   요약할 최대 건수 (기본 5, 비용 보호)
    --all       제목 필터(신입·인턴 + 개발/클라우드/AI)를 끄고 모두 대상으로
    --dry       LLM 을 호출하지 않고 수집·필터 결과만 출력
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.stdout.reconfigure(encoding="utf-8")

from joblens import collector  # noqa: E402
from joblens.llm.base import LLMClient, LLMResult  # noqa: E402
from joblens.llm.factory import get_client  # noqa: E402
from joblens.store import InMemoryStore  # noqa: E402


class NoLLM(LLMClient):
    provider, model = "none", "dry-run"

    def complete(self, system, user, max_tokens=600):
        raise RuntimeError("dry-run 에서는 호출되지 않아야 함")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("boards", nargs="+", help="Greenhouse 보드 이름 (예: stripe)")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    store = InMemoryStore()
    client = NoLLM() if args.dry else get_client()
    cap = 0 if args.dry else args.limit
    stats = collector.run(args.boards, store, client, daily_cap=cap, only_targets=not args.all)

    print("\n=== 통계 ===")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print("\n=== 결과 ===")
    for j in store.all():
        print(json.dumps({"company": j.company, "title": j.title, "status": j.status, "summary": j.summary,
                          "tags": j.tags, "level": j.experience_level, "url": j.url}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
