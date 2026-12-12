"""Anthropic Messages API 클라이언트 (표준 라이브러리만 사용 → Lambda 레이어 불필요)."""

import json
import urllib.error
import urllib.request

from joblens.llm.base import LLMClient, LLMError, LLMResult

ENDPOINT = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
# 재시도해도 소용없는 설정·권한 오류: 잘못된 요청/모델(400, 404), 인증(401), 권한(403)
FATAL_HTTP = {400, 401, 403, 404}


class AnthropicClient(LLMClient):
    provider = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: int = 40, opener=urllib.request.urlopen):
        if not api_key:
            raise LLMError("ANTHROPIC API 키가 비어 있습니다", fatal=True)
        self._key, self.model, self._timeout, self._open = api_key, model, timeout, opener

    def complete(self, system: str, user: str, max_tokens: int = 600) -> LLMResult:
        body = json.dumps(
            {
                "model": self.model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            ENDPOINT,
            data=body,
            headers={
                "content-type": "application/json",
                "x-api-key": self._key,
                "anthropic-version": API_VERSION,
            },
        )
        try:
            with self._open(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # 응답 본문에 키가 에코되지는 않지만, 안전하게 상태 코드만 노출한다.
            raise LLMError(
                f"Anthropic HTTP {exc.code}", fatal=exc.code in FATAL_HTTP, rate_limited=exc.code == 429
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise LLMError(f"Anthropic 호출 실패: {type(exc).__name__}") from exc

        parts = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
        usage = data.get("usage") or {}
        return LLMResult(
            "".join(parts), usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        )
