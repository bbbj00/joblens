"""훅 공통 유틸: stdin JSON 읽기, 프로젝트 경로, 차단 로그, fail-closed 보조.

PreToolUse 가드의 종료 코드 규칙 (Claude Code):
    exit 0 = 허용, exit 2 = 차단(stderr 가 Claude 에게 전달됨), 그 외(1 등) = 비차단 오류 → 도구가 그대로 실행된다.
따라서 보안 가드는 어떤 오류에서도 exit 2 로 끝나야 한다 (fail-closed).
"""

import json
import os
import sys
import time

for _stream in (sys.stdout, sys.stderr):
    try:  # Windows 기본 코드페이지(cp949)와 무관하게 UTF-8 로 고정
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def project_dir():
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def log_path(name):
    d = os.path.join(project_dir(), ".claude", "logs")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


def write_log(name, line):
    try:
        with open(log_path(name), "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')} {line}\n")
    except OSError:
        pass  # 로그 실패가 훅 동작을 막으면 안 된다


def _mask(text):
    try:
        from secret_patterns import mask

        return mask(text)
    except Exception:  # noqa: BLE001 - 마스킹 실패 시에도 비밀값을 그대로 쓰지 않는다
        return "[마스킹 실패: 내용 생략]"


def block(hook, label, detail, hint):
    """exit 2 로 차단한다. 로그와 메시지에는 비밀값을 마스킹해서 남긴다."""
    detail = _mask(str(detail))
    write_log("guard.log", f"BLOCKED [{hook}] [{label}] {detail}")
    print(f"차단됨 ({hook}): {label}\n대상: {detail}\n{hint}", file=sys.stderr)
    sys.exit(2)


def read_payload(fail_closed=False):
    """stdin JSON 객체를 읽는다. 잘못된 입력이면 fail_closed 일 때 exit 2, 아니면 exit 1."""
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        _bad_input(f"JSON 이 아님: {exc}", fail_closed)
    if not isinstance(data, dict):
        _bad_input("최상위 값이 객체가 아님", fail_closed)
    return data


def _bad_input(reason, fail_closed):
    print(f"Hook input is not valid: {reason}", file=sys.stderr)
    if fail_closed:
        write_log("guard.log", f"BLOCKED [fail-closed] 잘못된 훅 입력: {reason}")
        print("보안 가드는 입력을 해석하지 못하면 안전을 위해 차단합니다.", file=sys.stderr)
    sys.exit(2 if fail_closed else 1)


def tool_input(payload):
    ti = payload.get("tool_input")
    if ti is None:
        return {}
    if not isinstance(ti, dict):
        _bad_input("tool_input 이 객체가 아님", True)
    return ti


def get_command(payload):
    cmd = tool_input(payload).get("command", "")
    if cmd is None:
        return ""
    if not isinstance(cmd, str):
        _bad_input("command 가 문자열이 아님", True)
    check_length(cmd)
    return cmd


def check_length(text):
    """너무 긴 명령은 분석하지 않고 차단한다: 분석이 훅 제한 시간을 넘기면 Claude Code 가 명령을 그대로 실행(fail-open)한다."""
    from shellparse import MAX_COMMAND_CHARS

    if len(text) > MAX_COMMAND_CHARS:
        _bad_input(
            f"명령이 너무 깁니다({len(text):,}자, 상한 {MAX_COMMAND_CHARS:,}자). 나눠서 실행하세요",
            True,
        )


def guard_main(fn):
    """가드 본문을 실행하고, 예기치 못한 예외는 차단(exit 2)으로 바꾼다."""
    try:
        fn()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        write_log("guard.log", f"BLOCKED [guard-error] {type(exc).__name__}: {exc}")
        print(f"가드 내부 오류({type(exc).__name__})로 안전을 위해 차단합니다.", file=sys.stderr)
        sys.exit(2)
