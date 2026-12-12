"""LLM 제공자 공통 인터페이스. 요약 코드는 이 인터페이스만 호출한다."""

from dataclasses import dataclass


class LLMError(Exception):
    """제공자 호출 실패.

    fatal=True  : 재시도해도 소용없는 설정·권한 오류(잘못된 키/모델, 접근 거부). 실행 전체를 중단하고 알린다.
    fatal=False : 일시적 오류(스로틀링, 5xx, 네트워크). 공고는 pending 으로 남아 다음 실행에서 재시도된다.
    """

    def __init__(self, message, fatal=False):
        super().__init__(message)
        self.fatal = fatal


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
