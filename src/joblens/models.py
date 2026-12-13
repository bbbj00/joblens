"""공고 데이터 모델과 정규화 유틸."""

import hashlib
import html
import re
from dataclasses import asdict, dataclass, field
from typing import List, Optional

MAX_CONTENT_CHARS = 6000


def make_job_id(source: str, board: str, external_id) -> str:
    raw = f"{source}:{board}:{external_id}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def html_to_text(raw: str) -> str:
    """Greenhouse 의 content 는 HTML 이 이스케이프된 문자열이다."""
    text = html.unescape(raw or "")
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h[1-6]>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


@dataclass
class Job:
    job_id: str
    source: str
    company: str
    title: str
    location: str
    url: str
    content: str
    posted_at: str = ""
    collected_at: str = ""
    board: str = ""  # 수집한 보드 이름 (게시판에서 사라진 공고를 closed 로 표시할 때 사용)
    # 요약 단계에서 채워진다
    status: str = "pending"  # pending | done | failed | closed (게시판에서 내려감) | skipped (한도로 건너뜀, 다시 요약하지 않음)
    summary: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    experience_level: str = ""
    llm_provider: str = ""
    llm_model: str = ""
    prompt_version: str = ""
    notified: bool = False
    fail_reason: Optional[str] = None
    attempts: int = 0  # 일시적 LLM 오류로 요약에 실패한 횟수 (MAX_ATTEMPTS 에 도달하면 failed)

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        known = {k: v for k, v in d.items() if k in Job.__dataclass_fields__}
        return Job(**known)
