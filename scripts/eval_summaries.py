#!/usr/bin/env python3
"""요약 품질 평가 도구 (PRD F9). `eval-summaries` Skill 이 호출한다.

# 1) 실제 LLM 요약에서 표본을 뽑아 채점 파일을 만든다 (mock 은 제외)
python scripts/eval_summaries.py sample --n 5 --out docs/evaluation/sample-2026-12-12.csv

# 2) 사람이 CSV 의 fact_error / omission / tags_ok 열(0 또는 1)을 직접 채운다 (엑셀 가능)

# 3) 채점 결과로 리포트를 만든다
python scripts/eval_summaries.py report --graded docs/evaluation/sample-2026-12-12.csv --out docs/evaluation.md
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.stdout.reconfigure(encoding="utf-8")

from joblens import evaluation as ev  # noqa: E402
from joblens.store import FileStore  # noqa: E402

DEFAULT_STORE = os.path.join(ROOT, "data", "local-store.json")


def cmd_sample(a):
    store = FileStore(a.store)
    jobs = ev.select_sample(store.all(), a.n, a.seed, a.prompt_version, a.model)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    n = ev.write_sample_csv(a.out, jobs)
    print(f"표본 {n}건 → {a.out}")
    print(
        "다음: CSV 의 fact_error / omission / tags_ok 열을 0 또는 1 로 직접 채운 뒤 `report` 를 실행하세요."
    )
    if n < ev.MIN_CLAIMABLE:
        print(
            f"주의: {n}건이라 최소 기준({ev.MIN_CLAIMABLE}건)에 못 미칩니다. 수치 주장은 할 수 없습니다."
        )


def cmd_report(a):
    report = ev.compute_report(ev.read_graded_csv(a.graded))
    text = ev.render_markdown(report, time.strftime("%Y-%m-%d"))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"저장: {a.out}")


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--store", default=DEFAULT_STORE)
    s.add_argument("--n", type=int, default=5)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--prompt-version", default="", help="이 프롬프트 버전의 요약만 (예: v2)")
    s.add_argument("--model", default="", help="이 모델의 요약만 (예: gemini-3.5-flash-lite)")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_sample)
    r = sub.add_parser("report")
    r.add_argument("--graded", required=True)
    r.add_argument("--out", default=os.path.join(ROOT, "docs", "evaluation.md"))
    r.set_defaults(fn=cmd_report)
    a = ap.parse_args()
    try:
        a.fn(a)
    except ev.EvaluationError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
