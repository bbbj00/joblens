#!/usr/bin/env python3
"""UserPromptSubmit H7: 프롬프트에 비밀값이 있으면 Claude에 닿기 전에 막는다."""
import json
import sys

from _common import read_payload, write_log
from secret_patterns import find_secret

prompt = read_payload().get("prompt", "") or ""

hit = find_secret(prompt)
if hit:
    label, shown = hit
    write_log("guard.log", f"BLOCKED [check_user_prompt] [{label}] {shown}")
    print(
        json.dumps(
            {
                "decision": "block",
                "reason": (
                    f"프롬프트에 {label}로 보이는 값이 있습니다. "
                    "제거한 뒤 다시 요청하세요. 키는 터미널 환경변수나 `gh secret set 이름` 의 프롬프트로 "
                    "직접 입력하세요 (채팅·명령줄에 값을 쓰지 않습니다)."
                ),
            },
            ensure_ascii=False,
        )
    )
sys.exit(0)
