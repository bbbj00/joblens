"""Greenhouse 공개 보드 API 어댑터 (인증 불필요, 공개 데이터만 사용)."""
import json
import re
import urllib.error
import urllib.request
from typing import Callable, List

from joblens.models import MAX_CONTENT_CHARS, Job, html_to_text, make_job_id

API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
USER_AGENT = "JobLens/0.1 (student portfolio project)"

# 제목 기준 1차 필터 (단어 경계 매칭: "Internals", "AML" 같은 부분 일치 오탐 방지)
LEVEL_RE = re.compile(
    r"\b(intern(ship)?s?|new[- ]grad(uate)?s?|graduate|entry[- ]level|junior|early[- ]career|"
    r"associate|university|apprentice(ship)?)\b",
    re.IGNORECASE,
)
ROLE_RE = re.compile(
    r"\b(cloud|devops|sre|site reliability|platform|infrastructure|back-?end|software|"
    r"machine learning|ml|ai|genai|data|solutions architect|engineer(ing)?|developer)\b",
    re.IGNORECASE,
)
EXCLUDE_RE = re.compile(r"\b(senior|sr|staff|principal|manager|director|head|vp|lead)\b", re.IGNORECASE)


def http_get_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize(board: str, raw: dict, collected_at: str) -> Job:
    """원본 공고 하나를 Job 으로 정규화한다. 필수 필드가 없으면 ValueError."""
    ext_id, title, url = raw.get("id"), (raw.get("title") or "").strip(), raw.get("absolute_url") or ""
    if ext_id is None or not title or not url:
        raise ValueError("필수 필드 누락 (id/title/absolute_url)")
    location = ((raw.get("location") or {}).get("name") or "").strip()
    content = html_to_text(raw.get("content", ""))[:MAX_CONTENT_CHARS]
    return Job(
        job_id=make_job_id("greenhouse", board, ext_id),
        source="greenhouse",
        company=raw.get("company_name") or board,
        title=title,
        location=location,
        url=url,
        content=content,
        posted_at=raw.get("first_published") or raw.get("updated_at") or "",
        collected_at=collected_at,
        board=board,
    )


def matches_target(title: str) -> bool:
    """신입·인턴급 + 개발/클라우드/AI/데이터 직무 공고만 통과시킨다. 시니어 계열은 제외."""
    return bool(LEVEL_RE.search(title) and ROLE_RE.search(title) and not EXCLUDE_RE.search(title))


class BoardFetchError(Exception):
    """보드 하나를 가져오지 못했다 (네트워크·잘못된 이름·응답 형식 오류).

    '공고가 0건'과 '가져오기 실패'를 구분하기 위해 빈 목록 대신 예외로 알린다.
    실패한 보드의 공고를 closed 로 오판하지 않으려면 이 구분이 필요하다.
    """


def fetch_board(board: str, collected_at: str,
                get_json: Callable[[str], dict] = http_get_json,
                log: Callable[[str], None] = print) -> List[Job]:
    """보드 하나를 수집한다. 보드 단위 실패는 BoardFetchError 로 알린다 (호출자가 보드별로 격리)."""
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", board):
        raise BoardFetchError(f"잘못된 보드 이름: {board!r}")
    try:
        data = get_json(API.format(board=board))
        raw_jobs = data["jobs"]
        if not isinstance(raw_jobs, list):
            raise TypeError("jobs 가 목록이 아님")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, KeyError, TypeError) as exc:
        raise BoardFetchError(f"{board} 수집 실패: {exc}") from exc
    jobs: List[Job] = []
    for raw in raw_jobs:
        try:
            jobs.append(normalize(board, raw, collected_at))
        except (ValueError, AttributeError) as exc:
            log(f"[greenhouse] {board} 공고 건너뜀: {exc}")
    return jobs
