"""환경변수 하나(LLM_PROVIDER)로 제공자를 전환한다."""

import os

from joblens.llm.base import LLMClient, LLMError

DEFAULT_ANTHROPIC_MODEL = "claude-haiku-5-5"  # 소형 저가 모델


def get_secret(name: str, env=os.environ) -> str:
    """시크릿을 읽는다. 로컬은 환경변수, Lambda 는 SSM Parameter Store(SecureString)."""
    value = env.get(name, "")
    if value:
        return value
    param = env.get(f"{name}_SSM_PARAM", "")
    if not param:
        return ""
    import boto3  # 지연 임포트

    ssm = boto3.client("ssm", region_name=env.get("AWS_REGION", "us-east-1"))
    return ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"]


def get_client(env=os.environ) -> LLMClient:
    provider = env.get(
        "LLM_PROVIDER", "gemini"
    ).lower()  # 기본: Gemini 무료 API (docs/decisions/0001)
    if provider == "gemini":
        from joblens.llm.gemini_client import DEFAULT_MODEL, GeminiClient

        return GeminiClient(
            get_secret("GEMINI_API_KEY", env), env.get("GEMINI_MODEL") or DEFAULT_MODEL
        )
    if provider == "anthropic":
        from joblens.llm.anthropic_client import AnthropicClient

        return AnthropicClient(
            get_secret("ANTHROPIC_API_KEY", env),
            env.get("ANTHROPIC_MODEL", DEFAULT_ANTHROPIC_MODEL),
        )
    if provider == "mock":
        from joblens.llm.mock_client import MockClient

        return MockClient()
    if provider == "bedrock":
        from joblens.llm.bedrock_client import BedrockClient

        return BedrockClient(env.get("BEDROCK_MODEL_ID", ""), env.get("AWS_REGION", "us-east-1"))
    raise LLMError(f"알 수 없는 LLM_PROVIDER: {provider}", fatal=True)
