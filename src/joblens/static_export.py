"""정적 사이트(GitHub Pages)용 공개 데이터 내보내기.

공개하는 것은 요약·메타·원문 링크뿐이다. 공고 본문은 저장소에도 사이트에도 넣지 않는다 (PUBLIC_FIELDS).
mock(개발용 샘플) 요약은 실수로 게시되지 않도록 기본적으로 거부한다.
"""

import re
from typing import Dict, Iterable, List

from joblens.api import PUBLIC_FIELDS, _public


class MockSummaryError(Exception):
    """mock 요약이 공개 데이터에 섞여 있다."""


BOARD_RE = re.compile(r"[A-Za-z0-9_\-]+")


def load_boards(text: str) -> List[str]:
    """config/boards.txt 내용을 보드 이름 목록으로. 잘못된 이름은 조용히 넘기지 않고 오류로 알린다."""
    boards: List[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        name = line.split("#", 1)[0].strip()
        if not name:
            continue
        if not BOARD_RE.fullmatch(name):
            raise ValueError(f"boards.txt {n}번째 줄: 잘못된 보드 이름 {name!r}")
        if name not in boards:
            boards.append(name)
    if not boards:
        raise ValueError("boards.txt 에 보드가 하나도 없습니다")
    return boards


def export_jobs(store, generated_at: str, allow_mock: bool = False) -> Dict[str, object]:
    jobs = sorted(store.by_status("done"), key=lambda j: (j.posted_at, j.collected_at), reverse=True)
    mock = [j for j in jobs if j.llm_provider == "mock"]
    if mock and not allow_mock:
        raise MockSummaryError(f"mock 요약 {len(mock)}건이 있어 게시를 거부합니다 (ALLOW_MOCK=true 는 로컬 미리보기 전용)")
    models: Iterable[str] = sorted({f"{j.llm_provider}/{j.llm_model}" for j in jobs})
    return {
        "generated_at": generated_at,
        "count": len(jobs),
        "mock": bool(mock),
        "models": list(models),
        "jobs": [_public(j) for j in jobs],
    }


__all__ = ["PUBLIC_FIELDS", "MockSummaryError", "export_jobs", "load_boards"]
