"""개발용 가짜 요약기 (LLM 아님). API 키·AWS 없이 수집→저장→API→웹 흐름을 확인하는 용도.

본문에서 문장을 추출하고 키워드로 태그를 붙일 뿐이다. 요약 품질 평가나 발표 수치에는 쓰지 않는다.
저장되는 provider 값이 "mock" 이라 웹 화면에도 "샘플(개발용)"로 표시된다.
"""

import json
import re

from joblens.llm.base import LLMClient, LLMResult

KEYWORDS = (
    "aws",
    "azure",
    "gcp",
    "python",
    "java",
    "golang",
    "rust",
    "typescript",
    "react",
    "kubernetes",
    "docker",
    "terraform",
    "sql",
    "spark",
    "machine learning",
    "llm",
    "pytorch",
    "linux",
    "devops",
)


def _field(prompt: str, name: str) -> str:
    m = re.search(rf"^{name}:\s*(.*)$", prompt, re.M)
    return m.group(1).strip() if m else ""


def _clip(text: str, n: int = 80) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


class MockClient(LLMClient):
    provider = "mock"
    model = "extractive-v0"

    def complete(self, system: str, user: str, max_tokens: int = 600) -> LLMResult:
        company, title, place = _field(user, "회사"), _field(user, "직무"), _field(user, "근무지")
        body = user.split("--- 공고 본문 ---", 1)[-1].split("--- 끝 ---", 1)[0]
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", body) if len(s.strip()) > 25]
        low = body.lower()
        tags = [k for k in KEYWORDS if re.search(rf"\b{re.escape(k)}\b", low)][:6]
        t = title.lower()
        if re.search(r"\bintern(ship)?s?\b", t):
            level = "intern"
        elif re.search(r"new[- ]grad|graduate|entry|early[- ]career", t):
            level = "new_grad"
        elif "junior" in t or "associate" in t:
            level = "junior"
        else:
            level = "unknown"
        out = {
            "summary": [
                _clip(f"{company}의 {title} 공고입니다."),
                _clip(sentences[0]) if sentences else "본문에서 문장을 추출하지 못했습니다.",
                _clip(f"근무지: {place or '미기재'}"),
            ],
            "tags": tags,
            "experience_level": level,
        }
        return LLMResult(json.dumps(out, ensure_ascii=False), 0, 0)
