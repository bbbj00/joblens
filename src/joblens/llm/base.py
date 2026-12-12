"""LLM 제공자 공통 인터페이스. 요약 코드는 이 인터페이스만 호출한다."""

from dataclasses import dataclass


class LLMError(Exception):
    """제공자 호출 실패.

    fatal=True  : 재시도해도 소용없는 설정·권한 오류(잘못된 키/모델, 접근 거부). 실행 전체를 중단하고 알린다.
    fatal=False : 일시적 오류(5xx, 네트워크). 공고는 pending 으로 남아 다음 실행에서 재시도된다.
    rate_limited=True : 한도 초과(429). 공고의 문제가 아니므로 시도 횟수에 넣지 않고, 이번 실행의 요약을 멈춘다.
    """

    def __init__(self, message, fatal=False, rate_limited=False):
        super().__init__(message)
        self.fatal = fatal
        self.rate_limited = rate_limited


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMClient:
    provider = "base"
    model = ""

    def complete(self, system: str, user: str, max_tokens: int = 600) -> LLMResult:
        raise NotImplementedError
