#!/usr/bin/env python3
"""PreToolUse(Write|Edit|Bash|PowerShell) H3: 키·계정 ID 가 파일이나 명령줄에 기록되는 것을 차단한다.

저장소를 공개할 예정이므로 실제 값이 파일에 한 번이라도 들어가면 안 된다.
Bash 명령도 검사한다: 명령줄의 비밀값은 셸 기록과 대화 기록에 남고, `.env` 파일은 여러 방법(리다이렉트, cp, mv,
sed -i, Set-Content, Out-File, tee, python open ...)으로 만들 수 있다. 명령은 `shellparse` 토큰으로 구조적으로 검사한다
(정규식 역추적이 없어 입력 길이에 선형이다).
"""

import os
import re

from _common import block, check_length, guard_main, read_payload, tool_input
from secret_patterns import find_secret
from shellparse import NESTED_EXEC, command_index, exe_names, split_redirects, tokenize, unescape

HINT = (
    "비밀값은 코드에 쓰지 말고 환경변수 또는 SSM Parameter Store 에서 읽으세요. "
    "예시가 필요하면 가짜 값(예: 123456789012, <YOUR_KEY>)을 쓰세요."
)

# 파일을 만들거나 바꾸는 명령 (인자에 .env 계열 경로가 있으면 쓰기로 본다)
WRITERS = {
    "cp",
    "mv",
    "tee",
    "touch",
    "ln",
    "install",
    "dd",
    "set-content",
    "sc",
    "add-content",
    "ac",
    "out-file",
    "new-item",
    "ni",
    "copy-item",
    "cpi",
    "copy",
    "move-item",
    "mi",
    "move",
    "rename-item",
    "rni",
    "ren",
    "rename",
    "export-csv",
}
MAX_DEPTH = 3


def is_secret_env_file(path):
    base = os.path.basename(path.replace("\\", "/").strip("'\""))
    return base == ".env" or (
        base.startswith(".env.") and not base.endswith((".example", ".sample"))
    )


def _env_write_in_python(sub):
    return (
        ".env" in sub
        and re.search(r"open\(|write|Path\(", sub) is not None
        and not re.search(r"\.env\.(example|sample)", sub)
    )


def check_segment(seg, depth, command):
    tokens, targets = split_redirects(seg["tokens"])
    for t in targets:  # echo a > .env, 2>.env, >>.env
        if is_secret_env_file(unescape(t)):
            block("guard_secrets", "셸 리다이렉트로 .env 파일에 기록", command, HINT)
    idx = command_index(tokens)
    if idx is None:
        return
    names = exe_names(tokens[idx])
    args = [unescape(a) for a in tokens[idx + 1 :]]
    if (names & WRITERS or ("sed" in names and any(a.startswith("-i") for a in args))) and any(
        is_secret_env_file(a) for a in args
    ):
        block("guard_secrets", ".env 파일을 만들거나 바꾸는 명령", command, HINT)
    if any(n.startswith("python") or n in ("py", "node") for n in names):
        if any(_env_write_in_python(sub) for sub in seg["nested"]):
            block("guard_secrets", "스크립트로 .env 파일에 기록", command, HINT)
    if depth < MAX_DEPTH:
        for sub in seg["nested"]:
            if (names & NESTED_EXEC) or "$(" in sub or "`" in sub:
                for s in tokenize(sub):
                    check_segment(s, depth + 1, command)


def main():
    payload = read_payload(fail_closed=True)
    ti = tool_input(payload)
    path = ti.get("file_path") or ti.get("path") or ""
    command = ti.get("command") or ""
    if not isinstance(path, str) or not isinstance(command, str):
        block(
            "guard_secrets", "해석할 수 없는 도구 입력", "file_path/command 가 문자열이 아님", HINT
        )
    check_length(command)  # 쓰기 내용(content)은 길 수 있으므로 명령(command)에만 상한을 적용한다

    # 실제 .env 파일 작성 차단 (.env.example 은 허용)
    if is_secret_env_file(path):
        block("guard_secrets", ".env 파일 작성", path, HINT)
    for seg in tokenize(command):
        check_segment(seg, 0, command)

    # Write: content, Edit: new_string, MultiEdit: edits[].new_string, Bash: command
    chunks = [ti.get("content", ""), ti.get("new_string", ""), command]
    edits = ti.get("edits", [])
    if isinstance(edits, list):
        chunks += [e.get("new_string", "") for e in edits if isinstance(e, dict)]
    text = "\n".join(c for c in chunks if isinstance(c, str))

    hit = find_secret(text)
    if hit:
        label, shown = hit
        block("guard_secrets", label, f"{path or '(명령줄)'} ({shown})", HINT)


if __name__ == "__main__":
    guard_main(main)
