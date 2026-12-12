"""공고 요약 프롬프트(버전 관리)와 응답 스키마 검증."""

import json
import re
from dataclasses import dataclass
from typing import List

from joblens.llm.base import LLMClient, LLMError
from joblens.models import Job

PROMPT_VERSION = "v2"
LEVELS = ("intern", "new_grad", "junior", "mid", "senior", "unknown")

# v1 은 첫 채점(2026-12-12, 5건)의 기준선이다. 내용을 바꾸지 말고(해시 테스트가 지킨다) 새 버전을 추가한다.
_SYSTEM_V1 = """당신은 채용공고를 정리하는 도우미입니다.
규칙:
- 공고 본문에 있는 사실만 사용합니다. 없는 내용을 추측하거나 지어내지 않습니다.
- 한국어로 작성합니다. 회사명·기술 이름은 원문 표기를 유지합니다.
- 오직 JSON 객체 하나만 출력합니다. 설명, 마크다운, 코드 블록은 쓰지 않습니다.
스키마:
{"summary": ["핵심 문장 1", "핵심 문장 2", "핵심 문장 3"],
 "tags": ["소문자 영문 또는 한글 짧은 태그", "... 최대 6개"],
 "experience_level": "intern | new_grad | junior | mid | senior | unknown 중 하나"}
summary 는 정확히 3개 문장(각 80자 이내): 하는 일 / 요구 역량 / 지원 시 알아둘 점(근무지·경력 등)."""

# v2: 첫 채점에서 드러난 문제(근무지와 자격 요건이 한 문장에 섞임, 약한 요구의 부풀림, 원문에 없는 라벨, 졸업 시기·근무지 누락)를 겨냥한다.
_SYSTEM_V2 = """당신은 채용공고를 정리하는 도우미입니다.
공통 규칙:
- 공고 본문(과 입력의 회사·직무·근무지)에 있는 사실만 사용합니다. 없는 내용을 추측하거나 지어내지 않습니다.
- 원문에 없는 직급·경력 수준 라벨(예: "초기 경력", "시니어급")을 붙이지 않습니다.
- 한국어로 작성합니다. 회사명·기술 이름은 원문 표기를 유지합니다.
- 오직 JSON 객체 하나만 출력합니다. 설명, 마크다운, 코드 블록은 쓰지 않습니다.
summary 는 정확히 3개 문장(각 100자 이내)이고 번호마다 역할이 다릅니다:
 1번째: 하는 일 (회사와 직무가 무엇을 하는지).
 2번째: 필수 자격만. 학위, 연차, 졸업 시기, 기술을 원문 그대로 옮깁니다.
   - 연차·연도·졸업 시기·숫자는 바꾸거나 요약하지 말고 원문 그대로 씁니다.
   - 우대(preferred, nice to have) 사항은 필수처럼 쓰지 않습니다. 필수가 아닌 것은 "우대"라고 밝히거나 생략합니다.
   - "익숙함(familiarity)", "~일 수 있음" 같은 약한 요구를 "역량이 요구된다"로 부풀리지 않고 같은 강도로 씁니다.
 3번째: 근무지와 지원 조건(근무 형태, 시작 시기 등). 근무지는 입력의 '근무지' 값을 그대로 쓰고, 근무지와 자격 요건을 한 문장에 섞지 않습니다.
서로 다른 항목을 인과 관계처럼 한 문장으로 잇지 않습니다. 원문에서 확인되지 않는 항목은 쓰지 않습니다.
스키마:
{"summary": ["1번째", "2번째", "3번째"],
 "tags": ["소문자 영문 또는 한글 짧은 태그", "... 최대 6개"],
 "experience_level": "intern | new_grad | junior | mid | senior | unknown 중 하나 (제목·본문 근거)"}"""

PROMPTS = {"v1": _SYSTEM_V1, "v2": _SYSTEM_V2}
SYSTEM = PROMPTS[PROMPT_VERSION]  # 현재 버전 (하위 호환)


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
    if not (
        isinstance(summary, list)
        and len(summary) == 3
        and all(isinstance(s, str) and s.strip() for s in summary)
    ):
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
    return {
        "summary": [
            x.strip() for x in summary
        ],  # 길이는 summarize 가 다룬다 (여기서 자르면 문장이 끊긴다)
        "tags": clean_tags[:6],
        "experience_level": level,
    }


# 문장 길이: 프롬프트는 100자를 요구하지만 모델이 자주 어긴다. SOFT 초과면 한 번 더 요청하고,
# 그래도 HARD 를 넘으면 경계에서 "…" 로 줄인다 (v2 채점에서 200자 하드 컷으로 문장이 끊긴 건이 6/16 이었다).
SOFT_MAX_CHARS = 160
HARD_MAX_CHARS = 240
TOO_LONG_HINT = (
    "\n\n(이전 응답은 문장이 너무 길었습니다. 각 문장을 100자 안팎으로 간결하게 줄여 JSON 으로 다시 작성하세요. "
    "숫자·연차·졸업 시기는 그대로 유지합니다.)"
)


def shorten(text: str, limit: int) -> str:
    """limit 자 이내로 줄인다. 가능하면 공백 경계에서 자르고 끝에 …를 붙인다. 짧으면 그대로 둔다."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space >= limit // 2:  # 너무 앞에서 자르지 않는다
        cut = cut[:space]
    return cut.rstrip(" ,;:·-") + "…"


def summarize(
    job: Job, client: LLMClient, max_retries: int = 1, version: str = PROMPT_VERSION
) -> Summary:
    """스키마 위반·과도하게 긴 문장은 max_retries 만큼만 재시도한다. 제공자 오류(LLMError)는 그대로 올린다."""
    if version not in PROMPTS:
        raise ValueError(f"알 수 없는 프롬프트 버전: {version}")
    system = PROMPTS[version]
    if not job.content.strip():
        raise SummaryError("본문이 비어 있음")
    last = None
    candidate = None  # 스키마는 맞지만 문장이 긴 응답: 재시도가 소용없으면 줄여서 쓴다
    in_tok = out_tok = 0
    user = build_user_prompt(job)
    for attempt in range(max_retries + 1):
        result = client.complete(system, user + (TOO_LONG_HINT if candidate else ""))
        in_tok += result.input_tokens
        out_tok += result.output_tokens
        try:
            parsed = parse_response(result.text)
        except SummaryError as exc:
            last = exc
            continue
        if any(len(x) > SOFT_MAX_CHARS for x in parsed["summary"]):
            candidate, last = parsed, SummaryError("문장이 너무 김")
            continue
        return Summary(
            parsed["summary"], parsed["tags"], parsed["experience_level"], in_tok, out_tok
        )
    if candidate:
        lines = [shorten(x, HARD_MAX_CHARS) for x in candidate["summary"]]
        return Summary(lines, candidate["tags"], candidate["experience_level"], in_tok, out_tok)
    raise SummaryError(f"재시도 후에도 스키마 위반: {last}")
