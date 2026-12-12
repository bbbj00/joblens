"""Amazon Bedrock Converse API 클라이언트. boto3 는 Lambda 런타임에 포함되어 있다."""

from joblens.llm.base import LLMClient, LLMError, LLMResult

# 재시도해도 소용없는 설정·권한 오류. 스로틀링·타임아웃·서비스 오류는 일시적이므로 포함하지 않는다.
FATAL_CODES = {
    "AccessDeniedException",
    "ValidationException",
    "ResourceNotFoundException",
    "UnrecognizedClientException",
    "ExpiredTokenException",
}


def _error_code(exc) -> str:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        return str((response.get("Error") or {}).get("Code", ""))
    return ""


class BedrockClient(LLMClient):
    provider = "bedrock"

    def __init__(self, model_id: str, region: str, client=None):
        if not model_id:
            raise LLMError("BEDROCK_MODEL_ID 가 비어 있습니다", fatal=True)
        self.model = model_id
        if client is None:
            import boto3  # 지연 임포트: 로컬 테스트·Anthropic 모드에서는 불필요
            from botocore.config import Config

            # 기본 설정(읽기 60초 + 재시도 최대 5회)이면 한 번의 호출이 수 분 걸려 Lambda 시간을 소진한다.
            client = boto3.client(
                "bedrock-runtime",
                region_name=region,
                config=Config(
                    read_timeout=30,
                    connect_timeout=5,
                    retries={"max_attempts": 2, "mode": "standard"},
                ),
            )
        self._client = client

    def complete(self, system: str, user: str, max_tokens: int = 600) -> LLMResult:
        try:
            resp = self._client.converse(
                modelId=self.model,
                system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2},
            )
        except Exception as exc:  # botocore 예외 종류가 많아 한 곳에서 감싼다
            code = _error_code(exc)
            raise LLMError(
                f"Bedrock 호출 실패: {code or type(exc).__name__}", fatal=code in FATAL_CODES
            ) from exc
        blocks = resp.get("output", {}).get("message", {}).get("content", [])
        text = "".join(b.get("text", "") for b in blocks)
        usage = resp.get("usage") or {}
        return LLMResult(text, usage.get("inputTokens", 0), usage.get("outputTokens", 0))
