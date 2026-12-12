"""요약 품질 평가 (PRD F9, 8.3): 표본 추출 → 사람이 직접 채점 → 측정값 리포트.

원칙
- **실제 LLM 요약만 평가한다.** mock(개발용)·제공자 미기록 요약은 표본에서 제외하고, 채점 파일에 섞여 있으면 거부한다.
- **채점은 사람이 한다** (사실 오류, 누락, 태그). 이 모듈은 채점을 대신하지 않는다.
- **표본이 작으면 수치 주장을 하지 않는다** (MIN_CLAIMABLE 미만이면 claimable=False).
"""

import csv
import random
from typing import Dict, Iterable, List

MIN_CLAIMABLE = (
    5  # 이보다 적게 채점하면 비율을 주장하지 않는다 (docs/designs: 5건 필수, 20건은 목표)
)
NON_EVALUABLE_PROVIDERS = ("", "mock", "none")
EXCERPT_CHARS = 800

COLUMNS = [
    "job_id",
    "company",
    "title",
    "url",
    "content_excerpt",
    "summary_1",
    "summary_2",
    "summary_3",
    "tags",
    "experience_level",
    "llm_provider",
    "llm_model",
    "prompt_version",
    # 아래는 사람이 채운다: 0 또는 1
    "fact_error",  # 1 = 요약에 원문에 없는 내용(사실 오류)이 있다
    "omission",  # 1 = 지원 판단에 중요한 내용이 빠졌다
    "tags_ok",  # 1 = 태그가 적절하다, 0 = 부적절 (태그가 없으면 비워 둔다)
    "notes",
]
HUMAN_COLUMNS = ("fact_error", "omission", "tags_ok")


class EvaluationError(Exception):
    """사용자가 고쳐야 하는 입력 문제 (메시지에 해결 방법을 담는다)."""


def evaluable(job) -> bool:
    return (
        job.status == "done"
        and (job.llm_provider or "") not in NON_EVALUABLE_PROVIDERS
        and len(job.summary) == 3
    )


def select_sample(
    jobs: Iterable, n: int, seed: int = 1, prompt_version: str = "", model: str = ""
) -> List:
    """실제 LLM 요약만 대상으로 재현 가능한 무작위 표본을 뽑는다.

    prompt_version / model 을 주면 그 조합만 뽑는다 (v1 기준선과 v2 를 섞어 채점하지 않기 위해).
    """
    pool = sorted(
        (
            j
            for j in jobs
            if evaluable(j)
            and (not prompt_version or j.prompt_version == prompt_version)
            and (not model or j.llm_model == model)
        ),
        key=lambda j: j.job_id,
    )
    if not pool and (prompt_version or model):
        raise EvaluationError(
            f"조건에 맞는 실제 LLM 요약이 없습니다 (프롬프트 버전={prompt_version or '전체'}, 모델={model or '전체'}). "
            "해당 버전으로 수집·요약한 뒤 다시 시도하세요."
        )
    if not pool:
        raise EvaluationError(
            "평가할 실제 LLM 요약이 없습니다 (mock 은 제외됩니다). 키를 이 터미널의 환경변수로 설정한 뒤 "
            "`python scripts/local.py collect <보드> --provider gemini --limit 5` (GEMINI_API_KEY 필요) 로 수집·요약하세요."
        )
    if n < 1:
        raise EvaluationError("표본 크기는 1 이상이어야 합니다")
    return random.Random(seed).sample(pool, min(n, len(pool)))


def write_sample_csv(path: str, jobs: Iterable) -> int:
    rows = 0
    with open(
        path, "w", newline="", encoding="utf-8-sig"
    ) as f:  # utf-8-sig: 엑셀에서 한글이 깨지지 않는다
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for j in jobs:
            w.writerow(
                {
                    "job_id": j.job_id,
                    "company": j.company,
                    "title": j.title,
                    "url": j.url,
                    "content_excerpt": " ".join(j.content.split())[:EXCERPT_CHARS],
                    "summary_1": j.summary[0],
                    "summary_2": j.summary[1],
                    "summary_3": j.summary[2],
                    "tags": ", ".join(j.tags),
                    "experience_level": j.experience_level,
                    "llm_provider": j.llm_provider,
                    "llm_model": j.llm_model,
                    "prompt_version": j.prompt_version,
                    "fact_error": "",
                    "omission": "",
                    "tags_ok": "",
                    "notes": "",
                }
            )
            rows += 1
    return rows


def read_graded_csv(path: str) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in COLUMNS if rows and c not in rows[0]]
    if missing:
        raise EvaluationError(f"채점 파일에 열이 없습니다: {', '.join(missing)}")
    return rows


def compute_report(rows: List[Dict[str, str]]) -> Dict[str, object]:
    """채점된 행만 집계한다. 형식 오류·mock 이 섞여 있으면 EvaluationError."""
    problems = []
    for r in rows:
        if (r.get("llm_provider") or "").strip().lower() in NON_EVALUABLE_PROVIDERS:
            problems.append(f"{r['job_id']}: mock/미기록 요약은 평가 대상이 아닙니다")
        for col in HUMAN_COLUMNS:
            v = (r.get(col) or "").strip()
            if v not in ("", "0", "1"):
                problems.append(f"{r['job_id']}: {col} 은 0 또는 1 이어야 합니다 (현재 {v!r})")
    if problems:
        raise EvaluationError("채점 파일을 고쳐 주세요:\n  " + "\n  ".join(problems))

    graded = [
        r
        for r in rows
        if (r.get("fact_error") or "").strip() != "" and (r.get("omission") or "").strip() != ""
    ]
    tags_graded = [r for r in graded if (r.get("tags_ok") or "").strip() != ""]
    n = len(graded)

    def count(rs, col, val):
        return sum(1 for r in rs if r[col].strip() == val)

    report = {
        "total_rows": len(rows),
        "graded": n,
        "ungraded": len(rows) - n,
        "claimable": n >= MIN_CLAIMABLE,
        "fact_ok": count(graded, "fact_error", "0"),
        "fact_errors": count(graded, "fact_error", "1"),
        "omissions": count(graded, "omission", "1"),
        "tags_graded": len(tags_graded),
        "tags_ok": count(tags_graded, "tags_ok", "1"),
        "models": sorted({f"{r['llm_provider']}/{r['llm_model']}" for r in graded}),
        "prompt_versions": sorted({r["prompt_version"] for r in graded}),
        "fact_error_titles": [
            f"{r['company']} — {r['title']}" for r in graded if r["fact_error"].strip() == "1"
        ],
    }
    return report


def _pct(num, den):
    return f"{num}/{den} ({100 * num / den:.0f}%)" if den else "해당 없음"


def render_markdown(report: Dict[str, object], date: str) -> str:
    n = report["graded"]
    lines = [f"# 요약 품질 평가 ({date})", ""]
    lines.append(
        f"- 채점한 건수: **{n}건** (표본 {report['total_rows']}건 중, 미채점 {report['ungraded']}건)"
    )
    lines.append(
        f"- 평가한 모델: {', '.join(report['models']) or '없음'} / 프롬프트 버전: {', '.join(report['prompt_versions']) or '없음'}"
    )
    if len(report["prompt_versions"]) > 1 or len(report["models"]) > 1:
        lines.append(
            "- **주의: 프롬프트 버전 또는 모델이 섞여 있습니다.** 아래 합산 수치는 버전 간 비교가 아닙니다. 버전별로 따로 채점하세요."
        )
    lines.append("- 채점자: 프로젝트 소유자 본인 (LLM 이 대신 채점하지 않음)")
    lines.append("")
    if not report["claimable"]:
        lines += [
            f"> **수치 주장을 하지 않습니다.** 채점이 {n}건이라 최소 기준({MIN_CLAIMABLE}건)에 못 미칩니다. "
            "아래 값은 참고용이며 README·이력서에 비율로 쓰면 안 됩니다.",
            "",
        ]
    lines += [
        "| 지표 | 결과 |",
        "|---|---|",
        f"| 사실 오류 없음 | {_pct(report['fact_ok'], n)} |",
        f"| 사실 오류 있음 | {_pct(report['fact_errors'], n)} |",
        f"| 중요한 내용 누락 | {_pct(report['omissions'], n)} |",
        f"| 태그 적절 | {_pct(report['tags_ok'], report['tags_graded'])} |",
        "",
    ]
    if report["fact_error_titles"]:
        lines += ["## 사실 오류가 있던 공고", *[f"- {t}" for t in report["fact_error_titles"]], ""]
    lines += [
        "## 한계",
        f"- 표본이 작다 ({n}건). 신뢰구간을 주장하지 않는다.",
        "- 채점 기준은 본인의 판단이며 다른 채점자와의 일치도는 측정하지 않았다.",
        "- 원문 앞부분(800자)을 기준으로 보여 주므로, 뒤쪽 내용과의 비교는 공고 링크를 열어 확인해야 한다.",
        "",
    ]
    return "\n".join(lines)
