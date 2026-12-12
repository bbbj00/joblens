#!/usr/bin/env python3
"""PreToolUse(Bash|PowerShell) H2: 일반적인 위험 명령을 차단한다 (fail-closed).

정규식이 아니라 `shellparse` 토큰으로 판단한다: `rm dir -rf` 같은 옵션 순열, `git -C . push --force`,
`git push origin +main`, `sudo`/`timeout` 래퍼를 따라가고, 커밋 메시지·grep 인자 속 산문은 오탐하지 않는다.
"""

import re

from _common import block, get_command, guard_main, read_payload
from shellparse import (
    INTERPRETERS,
    NESTED_EXEC,
    command_index,
    exe_names,
    split_redirects,
    tokenize,
    unescape,
)

HINT = (
    "파일을 지우거나 되돌릴 수 없는 작업은 사용자가 직접 확인 후 실행합니다. 다른 방법을 찾으세요."
)
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "pwsh", "powershell"}
FORK_BOMB = re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:")
MAX_DEPTH = 3


def _flags(args):
    """짧은 옵션 묶음(-rf, -Rf)과 긴 옵션을 소문자로 풀어 준다."""
    short, long_ = set(), set()
    for a in args:
        if a == "--":
            break
        if a.startswith("--"):
            long_.add(a.lower())
        elif a.startswith("-") and len(a) > 1:
            short.update(a[1:].lower())
    return short, long_


def _git_subcommand(args):
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a.lower(), args[i + 1 :]
    return None, []


def check_command(names, args, command):
    low = [a.lower() for a in args]
    short, long_ = _flags(args)
    if "rm" in names and ("r" in short or "--recursive" in long_):
        block("guard_bash", "재귀 삭제 (rm -r 계열)", command, HINT)
    if "find" in names and (
        "-delete" in low or ("-exec" in low and any(exe_names(a) & {"rm", "rmdir"} for a in args))
    ):
        block("guard_bash", "find 로 일괄 삭제", command, HINT)
    if "git" in names:
        sub, rest = _git_subcommand(args)
        rshort, rlong = _flags(rest)
        if sub == "push" and (
            "f" in rshort
            or any(f.startswith("--force") for f in rlong)
            or any(a.startswith("+") and len(a) > 1 for a in rest)
        ):
            block("guard_bash", "강제 push", command, HINT)
        if sub == "reset" and "--hard" in rlong:
            block("guard_bash", "작업 내용을 버리는 git reset --hard", command, HINT)
        if sub == "clean" and "f" in rshort:
            block("guard_bash", "작업 내용을 버리는 git clean -f", command, HINT)
    if "gh" in names:  # GitHub CLI: 저장소 삭제·시크릿 값 노출·삭제 API 는 사용자가 직접 한다
        pos = [a.lower() for a in args if not a.startswith("-")]
        if pos[:2] in (
            ["repo", "delete"],
            ["repo", "archive"],
            ["release", "delete"],
            ["secret", "delete"],
        ):
            block("guard_bash", "GitHub 저장소·릴리스·시크릿 삭제/보관", command, HINT)
        if pos[:2] == ["auth", "token"]:
            block("guard_bash", "GitHub 토큰 값 출력 (대화 기록에 남음)", command, HINT)
        if pos[:2] == ["secret", "set"] and any(
            a in ("--body", "-b") or a.startswith("--body=") for a in args
        ):
            block(
                "guard_bash",
                "시크릿 값을 명령줄에 지정 (셸 기록·대화 기록에 남음)",
                command,
                "값은 터미널에서 직접 프롬프트로 입력하거나 파일/표준입력으로 넘기세요 (gh secret set NAME < file).",
            )
        if pos[:1] == ["api"] and any(
            a.upper() == "DELETE" or a.upper().startswith("--METHOD=DELETE") for a in args
        ):
            block("guard_bash", "GitHub API DELETE 호출", command, HINT)
    if "dd" in names and any(a.lower().startswith("of=/dev/") for a in args):
        block("guard_bash", "블록 디바이스 직접 쓰기", command, HINT)
    if any(n.startswith("mkfs") for n in names):
        block("guard_bash", "파일 시스템 포맷", command, HINT)
    if "chmod" in names and ("777" in args or "a+rwx" in low or "ugo+rwx" in low):
        block("guard_bash", "전체 쓰기 권한 부여", command, HINT)
    if names & {"remove-item", "ri"} and any(a.lower().startswith("-r") for a in args):
        block("guard_bash", "PowerShell 재귀 삭제", command, HINT)
    if names & {"rd", "rmdir"} and any(a.lower() == "/s" for a in args):
        block("guard_bash", "cmd 재귀 삭제", command, HINT)
    if "del" in names and any(a.lower() == "/s" for a in args):
        block("guard_bash", "cmd 재귀 파일 삭제", command, HINT)


def scan_segment(seg, depth, command):
    tokens, _ = split_redirects(seg["tokens"])
    idx = command_index(tokens)
    if idx is None:
        return
    names = exe_names(tokens[idx])
    args = [unescape(a) for a in tokens[idx + 1 :]]
    check_command(names, args, command)
    if any(n.startswith("python") or n in ("py", "node") for n in names):
        for sub in seg["nested"]:  # python -c "import shutil; shutil.rmtree(...)"
            if re.search(r"shutil\.rmtree|os\.removedirs|rimraf", sub):
                block("guard_bash", "스크립트에 의한 재귀 삭제", command, HINT)
    if names & INTERPRETERS and depth < MAX_DEPTH:
        for j, a in enumerate(args):
            if a.lower() in ("-c", "-lc", "-ic", "-command", "/c", "/k"):
                scan_segment(
                    {"tokens": args[j + 1 :], "nested": [], "sep": seg["sep"]}, depth + 1, command
                )
                break
    if depth < MAX_DEPTH:
        for sub in seg["nested"]:
            if (names & NESTED_EXEC) or "$(" in sub or "`" in sub:
                analyze(sub, depth + 1, command)


def analyze(text, depth, command):
    segments = tokenize(text)
    for i, seg in enumerate(segments):
        scan_segment(seg, depth, command)
        # curl/wget 결과를 곧바로 셸에 넘기는 파이프: `curl ... | sh`
        toks, _ = split_redirects(seg["tokens"])
        idx = command_index(toks)
        if (
            idx is not None
            and exe_names(toks[idx]) & {"curl", "wget", "iwr", "invoke-webrequest"}
            and i + 1 < len(segments)
        ):
            nxt = segments[i + 1]
            if "|" in nxt["sep"]:
                nt, _ = split_redirects(nxt["tokens"])
                nidx = command_index(nt)
                if nidx is not None and exe_names(nt[nidx]) & SHELLS:
                    block("guard_bash", "원격 스크립트를 바로 실행 (curl | sh)", command, HINT)


def main():
    command = get_command(read_payload(fail_closed=True))
    if FORK_BOMB.search(command):
        block("guard_bash", "fork bomb", command, HINT)
    analyze(command, 0, command)


if __name__ == "__main__":
    guard_main(main)
