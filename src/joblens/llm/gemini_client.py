"""Gemini API 클라이언트 (Google AI Studio 무료 티어, 표준 라이브러리만 사용).

- 키는 URL 이 아니라 헤더(x-goog-api-key)로 보낸다 (로그·오류에 URL 이 남아도 키가 새지 않도록).
- JSON 응답을 요청한다(responseMimeType). 형식 검증은 summarizer 가 한다.
- 무료 티어의 한도(분당/일일 요청 수)는 문서에 공개되지 않아 AI Studio 에서 확인해야 한다.
  한도 초과(429)는 rate_limited 로 표시한다: 수집기가 실행을 멈추고 남은 공고는 skipped 로 기록한다 (이월하지 않음).
- 무료 티어는 입력 데이터가 제품 개선에 쓰인다 (공식 가격 안내) → 공개 공고 텍스트만 보낸다.
"""

import json
import urllib.error
import urllib.request

from joblens.llm.base import LLMClient, LLMError, LLMResult

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-flash-lite-latest"  # 별칭: 모델명이 바뀌어도 깨지지 않게. 실제 가용 모델은 AI Studio 에서 확인
MIN_OUTPUT_TOKENS = 1024  # 일부 모델은 내부 사고에 출력 토큰을 쓰므로 너무 작으면 JSON 이 잘린다
# 재시도해도 소용없는 설정 오류: 잘못된 요청/모델(400, 404), 인증(401), 권한(403). Gemini 는 잘못된 키도 400 으로 답한다.
FATAL_HTTP = {400, 401, 403, 404}


class GeminiClient(LLMClient):
    provider = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        timeout: int = 40,
        opener=urllib.request.urlopen,
    ):
        if not api_key:
            raise LLMError("GEMINI_API_KEY 가 비어 있습니다", fatal=True)
        self._key, self.model, self._timeout, self._open = (
            api_key,
            model or DEFAULT_MODEL,
            timeout,
            opener,
        )

    @staticmethod
    def _quota_facts(details) -> str:
        """오류 상세에서 '어떤 한도인지(quotaId)·한도 값·재시도 대기'만 뽑는다. 형식이 달라도 예외를 내지 않는다."""
        facts = []
        if not isinstance(details, list):
            return ""
        for d in details:
            if not isinstance(d, dict):
                continue
            viol = d.get("violations")
            for v in viol if isinstance(viol, list) else []:
                if isinstance(v, dict):
                    qid, val = v.get("quotaId") or v.get("quotaMetric"), v.get("quotaValue")
                    if qid:
                        facts.append(f"quota={qid}" + (f" 한도={val}" if val else ""))
            if d.get("retryDelay"):
                facts.append(f"재시도 대기={d['retryDelay']}")
        return ", ".join(str(f)[:120] for f in facts[:4])

    def _reason(self, exc) -> str:
        """오류 응답에서 상태·한도 종류·사유만 짧게 뽑는다 (원인 파악용). 키가 에코돼도 지운다."""
        try:
            err = json.loads(exc.read().decode("utf-8", "replace")).get("error") or {}
            facts = self._quota_facts(err.get("details"))
            # 긴 메시지가 잘려도 한도 정보가 남도록 상세를 앞에 둔다
            text = f"{err.get('status', '')} {('[' + facts + '] ') if facts else ''}{err.get('message', '')}".strip()
            text = text.replace(self._key, "***")[:400]
            return f" ({text})" if text else ""
        except Exception:
            return ""

    def complete(self, system: str, user: str, max_tokens: int = 600) -> LLMResult:
        body = json.dumps(
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": max(max_tokens, MIN_OUTPUT_TOKENS),
                    "responseMimeType": "application/json",
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            ENDPOINT.format(model=self.model),
            data=body,
            headers={"content-type": "application/json", "x-goog-api-key": self._key},
        )
        try:
            with self._open(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LLMError(
                f"Gemini HTTP {exc.code}{self._reason(exc)}",
                fatal=exc.code in FATAL_HTTP,
                rate_limited=exc.code == 429,
            ) from exc  # URL 은 노출하지 않는다
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise LLMError(f"Gemini 호출 실패: {type(exc).__name__}") from exc

        parts = []
        for cand in data.get("candidates") or []:
            parts += [
                p.get("text", "")
                for p in (cand.get("content") or {}).get("parts") or []
                if isinstance(p, dict)
            ]
            break  # 첫 후보만 사용
        usage = data.get("usageMetadata") or {}
        # 안전 필터로 막히거나 후보가 없으면 빈 텍스트가 되어 summarizer 가 스키마 위반(영구 실패)으로 처리한다.
        return LLMResult(
            "".join(parts), usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0)
        )
