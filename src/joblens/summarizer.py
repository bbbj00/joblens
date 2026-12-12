"""공고 요약 프롬프트(버전 관리)와 응답 스키마 검증."""
import json
import re
from dataclasses import dataclass
from typing import List

from joblens.llm.base import LLMClient, LLMError
from joblens.models import Job

PROMPT_VERSION = "v1"
LEVELS = ("intern", "new_grad", "junior", "mid", "senior", "unknown")

SYSTEM = """당신은 채용공고를 정리하는 도우미입니다.
규칙:
- 공고 본문에 있는 사실만 사용합니다. 없는 내용을 추측하거나 지어내지 않습니다.
- 한국어로 작성합니다. 회사명·기술 이름은 원문 표기를 유지합니다.
- 오직 JSON 객체 하나만 출력합니다. 설명, 마크다운, 코드 블록은 쓰지 않습니다.
스키마:
{"summary": ["핵심 문장 1", "핵심 문장 2", "핵심 문장 3"],
 "tags": ["소문자 영문 또는 한글 짧은 태그", "... 최대 6개"],
 "experience_level": "intern | new_grad | junior | mid | senior | unknown 중 하나"}
summary 는 정확히 3개 문장(각 80자 이내): 하는 일 / 요구 역량 / 지원 시 알아둘 점(근무지·경력 등)."""


class SummaryError(Exception):
    """응답이 스키마를 만족하지 않을 때."""


@dataclass
class Summary:
    summary: List[str]
    tags: List[str]
    experience_level: str
    input_tokens: int = 0
    output_tokens: int = 0


def build_user_prompt(job: Job) -> str:
    return (
        f"회사: {job.company}\n직무: {job.title}\n근무지: {job.location or '미기재'}\n"
        f"--- 공고 본문 ---\n{job.content}\n--- 끝 ---"
    )


def parse_response(text: str) -> dict:
    """코드 블록이 섞여도 첫 JSON 객체를 꺼내 스키마를 검증한다."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise SummaryError("JSON 객체를 찾지 못함")
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise SummaryError(f"JSON 파싱 실패: {exc.msg}") from exc

    summary = data.get("summary")
    if not (isinstance(summary, list) and len(summary) == 3 and all(isinstance(s, str) and s.strip() for s in summary)):
        raise SummaryError("summary 는 비어 있지 않은 문자열 3개여야 함")
    tags = data.get("tags")
    if not (isinstance(tags, list) and all(isinstance(t, str) for t in tags)):
        raise SummaryError("tags 형식 오류")
    level = data.get("experience_level")
    if level not in LEVELS:
        raise SummaryError(f"experience_level 값 오류: {level!r}")

    clean_tags = []
    for t in tags:
        t = t.strip().lower()
        if t and t not in clean_tags:
            clean_tags.append(t[:30])
    return {"summary": [s.strip()[:200] for s in summary], "tags": clean_tags[:6], "experience_level": level}


def summarize(job: Job, client: LLMClient, max_retries: int = 1) -> Summary:
    """스키마 위반은 max_retries 만큼만 재시도한다. 제공자 오류(LLMError)는 그대로 올린다."""
    if not job.content.strip():
        raise SummaryError("본문이 비어 있음")
    last = None
    in_tok = out_tok = 0
    for _ in range(max_retries + 1):
        result = client.complete(SYSTEM, build_user_prompt(job))
        in_tok += result.input_tokens
        out_tok += result.output_tokens
        try:
            parsed = parse_response(result.text)
            return Summary(parsed["summary"], parsed["tags"], parsed["experience_level"], in_tok, out_tok)
        except SummaryError as exc:
            last = exc
    raise SummaryError(f"재시도 후에도 스키마 위반: {last}")
