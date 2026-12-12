"""비밀값 탐지 패턴 (guard_secrets, check_user_prompt, 로그 마스킹 공유).

테스트용 가짜 키는 이 파일의 정규식을 직접 만족시키지 않도록
테스트 코드에서 문자열을 조각내어 조립한다.
"""

import re

# 문서/예시에서 흔히 쓰는 안전한 계정 ID
SAFE_ACCOUNT_IDS = {"123456789012", "000000000000", "111111111111"}

PATTERNS = [
    (r"\b(AKIA|ASIA)[0-9A-Z]{16}\b", "AWS 액세스 키 ID"),
    (r"(?i)aws_?secret_?access_?key\s*[:=]\s*['\"]?[A-Za-z0-9/+=]{40}", "AWS 시크릿 액세스 키"),
    (r"sk-ant-[A-Za-z0-9_\-]{20,}", "Anthropic API 키"),
    (r"\bsk-[A-Za-z0-9_\-]{32,}", "API 키 (sk-...)"),
    (r"\bgh[pousr]_[A-Za-z0-9]{36,}\b", "GitHub 토큰"),
    (r"AIza[0-9A-Za-z_\-]{35}", "Google API 키 (Gemini)"),
    (r"github_pat_[A-Za-z0-9_]{22,}", "GitHub fine-grained 토큰"),
    (r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", "개인 키"),
    (
        r"(?i)\b(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
        "하드코딩된 비밀값",
    ),
]

ARN_ACCOUNT = re.compile(r"arn:aws[a-z\-]*:[a-z0-9\-]*:[a-z0-9\-]*:(\d{12}):")


def find_secret(text):
    """(라벨, 일치 일부) 또는 None. 일치 내용은 마스킹해서 반환한다."""
    for pattern, label in PATTERNS:
        m = re.search(pattern, text)
        if m:
            s = m.group(0)
            return label, s[:4] + "…" + f"({len(s)}자)"
    for m in ARN_ACCOUNT.finditer(text):
        if m.group(1) not in SAFE_ACCOUNT_IDS:
            return "실제 AWS 계정 ID가 든 ARN", m.group(1)[:2] + "**********"
    return None


def mask(text):
    """로그·오류 메시지에 쓰기 전에 비밀값을 지운다 (명령줄 전문을 기록하는 곳에서 호출)."""
    for pattern, label in PATTERNS:
        text = re.sub(pattern, lambda m, lb=label: f"[MASKED:{lb}]", text)

    def _acct(m):
        return (
            m.group(0)
            if m.group(1) in SAFE_ACCOUNT_IDS
            else m.group(0).replace(m.group(1), "[MASKED:계정ID]")
        )

    return ARN_ACCOUNT.sub(_acct, text)
