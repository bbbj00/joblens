#!/usr/bin/env python3
"""PreToolUse(Bash|PowerShell) H1: 위험한 AWS 명령과 계정 혼동을 실행 '전에' 차단한다.

방식: 정규식을 명령 전체에 덧대지 않고, `shellparse` 로 명령을 토큰으로 쪼개 **aws / sam 호출마다** 분석한다.
  - 전역 옵션(--profile, --region 등)을 걷어낸 정규화 명령("aws <서비스> <동작> ...")에 차단 규칙을 적용한다.
  - 프로파일은 그 호출 자신의 옵션, 인라인 AWS_PROFILE=, 또는 같은 명령줄에서 순차 실행되는 앞선 export 로만 인정한다.
  - 백슬래시·줄이음·주석, sudo/timeout/xargs 같은 래퍼, 서브셸, `bash -c`, `cmd /c`, PowerShell 간접 실행을 따라간다.
  - 인용된 산문(커밋 메시지, grep 인자)은 명령으로 재분석하지 않는다 (명령 문자열을 실행하는 곳만 분석).
  - 분석 중 어떤 예외가 나도, 입력이 너무 길어도 차단한다 (fail-closed).

한계: 변수 확장($CMD), 명령 치환의 결과, eval, 스크립트 파일 속 명령은 정적으로 풀 수 없다. 그래서 IAM 최소 권한과
permissions.deny 를 함께 쓴다 (docs/evidence/code-review-2026-12-12.md, rereview-2026-12-12.md).
"""

import re

from _common import block, get_command, guard_main, read_payload
from shellparse import (
    INDIRECT_PS,
    INTERP_FLAGS,
    INTERPRETERS,
    NESTED_EXEC,
    carries,
    command_index,
    exe_names,
    split_redirects,
    tokenize,
    unescape,
)

HINT = (
    "이 작업이 정말 필요하면 사용자가 터미널에서 직접 실행하도록 안내하세요. "
    "파괴적이거나 비용이 큰 작업은 에이전트가 하지 않습니다."
)

# (패턴, 라벨) — 정규화된 호출("aws <서비스> <동작> ...")에만 적용한다 (grep 인자나 커밋 메시지에는 적용되지 않는다).
BLOCKED = [
    (r"\baws\s+s3\s+rb\b", "S3 버킷 삭제 (s3 rb)"),
    (r"\baws\s+s3\s+rm\b.*--recursive", "S3 재귀 삭제"),
    (r"\baws\s+s3api\s+delete-(bucket|object)", "S3 삭제 API"),
    (r"\baws\s+\S+\s+(delete|terminate|deregister|remove)-\S+", "AWS 삭제/종료 계열 명령"),
    (r"\baws\s+cloudformation\s+delete-stack", "CloudFormation 스택 삭제"),
    (r"\bsam\s+delete\b", "SAM 스택 삭제"),
    (
        r"\baws\s+iam\s+(create-access-key|create-user|create-login-profile|"
        r"attach-\S+-policy|put-\S+-policy|update-assume-role-policy)",
        "IAM 권한/키 변경",
    ),
    (r"AdministratorAccess", "관리자 권한 정책 사용"),
    (r"\baws\s+s3api\s+put-public-access-block\b.*=\s*false", "S3 퍼블릭 차단 해제"),
    (
        r"\baws\s+s3api\s+put-bucket-policy\b.*Principal[\"']?\s*[:=]\s*(\{[^}]{0,60}\*|[\"']?\*)",
        "S3 퍼블릭 정책 전체 개방",
    ),
    (r"\baws\s+s3api\s+put-bucket-acl\b.*public-read", "S3 퍼블릭 ACL"),
    (r"--acl\s+public-(read|read-write)\b", "퍼블릭 ACL 지정"),
    (r"(AllUsers|AuthenticatedUsers)", "모든 사용자에게 권한 부여 (ACL 그룹)"),
    (r"\baws\s+ec2\s+run-instances\b", "EC2 인스턴스 생성 (비용)"),
    (
        r"\baws\s+ec2\s+(request-spot-instances|create-fleet|request-spot-fleet)\b",
        "EC2 스팟/플릿 생성 (비용)",
    ),
    (r"--instance-type\s+\S*(xlarge|metal)", "대형 인스턴스 유형 (비용)"),
    (
        r"\baws\s+(rds|redshift|elasticache|opensearch|es|kafka|memorydb|eks|emr|docdb|neptune|mq|autoscaling)\s+create-",
        "고비용 관리형 서비스 생성",
    ),
    (
        r"\baws\s+bedrock\s+create-provisioned-model-throughput\b",
        "Bedrock 프로비저닝 처리량 생성 (매우 고비용)",
    ),
    (r"\baws\s+ec2\s+create-nat-gateway", "NAT Gateway 생성 (시간당 과금)"),
    (
        r"\baws\s+sagemaker\s+create-(endpoint|notebook|training|processing)",
        "SageMaker 리소스 생성 (비용)",
    ),
    (r"\baws\s+organizations\b", "AWS Organizations 조작"),
    (r"\baws\s+configure\s+set\s+\S*(secret|session_token)", "자격 증명을 명령줄에 기록"),
    # 값이 대화 기록(에이전트 컨텍스트)에 남는 조회
    (r"\baws\s+secretsmanager\s+get-secret-value\b", "시크릿 값 조회 (값이 대화 기록에 남음)"),
    (
        r"\baws\s+ssm\s+get-parameters?(-by-path)?\b.*--with-decryption",
        "SSM SecureString 복호화 조회 (값이 대화 기록에 남음)",
    ),
    (r"\baws\s+kms\s+decrypt\b", "KMS 복호화 (값이 대화 기록에 남음)"),
]

# ---- 계정 혼동 방지: 계정에 접근하는 aws/sam 호출은 허용된 명명 프로파일을 명시해야 한다 ----
ALLOWED_PROFILES = ("joblens-lab", "joblens-personal")
GLOBAL_WITH_VALUE = {
    "--profile",
    "--region",
    "--output",
    "--query",
    "--endpoint-url",
    "--ca-bundle",
    "--cli-read-timeout",
    "--cli-connect-timeout",
    "--color",
    "--cli-binary-format",
    "--config-file",
    "--config-env",
}
GLOBAL_FLAGS = {
    "--debug",
    "--no-verify-ssl",
    "--no-paginate",
    "--no-sign-request",
    "--no-cli-pager",
    "--no-cli-auto-prompt",
    "--cli-auto-prompt",
    "--use-container",
}
SAM_NEEDS_ACCOUNT = {"deploy", "sync", "delete", "logs", "list", "traces", "remote", "pipeline"}

# 안전망: 모르는 래퍼 뒤에 나온 `aws <알려진 서비스>` 도 호출로 본다. 인자로만 쓰는 흔한 명령은 제외한다.
KNOWN_AWS_FIRST = {
    "s3",
    "s3api",
    "ec2",
    "iam",
    "sts",
    "lambda",
    "cloudformation",
    "dynamodb",
    "ssm",
    "secretsmanager",
    "kms",
    "logs",
    "events",
    "bedrock",
    "bedrock-runtime",
    "ses",
    "sesv2",
    "sns",
    "sqs",
    "rds",
    "cloudfront",
    "apigateway",
    "apigatewayv2",
    "route53",
    "ecr",
    "ecs",
    "eks",
    "emr",
    "sagemaker",
    "organizations",
    "configure",
    "sso",
    "cloudwatch",
    "athena",
    "glue",
    "kinesis",
    "stepfunctions",
    "sso-admin",
    "ce",
    "budgets",
    "elbv2",
    "autoscaling",
    "acm",
    "waf",
}
KNOWN_SAM_FIRST = {
    "deploy",
    "build",
    "validate",
    "sync",
    "delete",
    "logs",
    "local",
    "init",
    "package",
    "publish",
    "list",
    "traces",
    "remote",
    "pipeline",
}
SAFE_ARG_COMMANDS = {
    "echo",
    "printf",
    "grep",
    "egrep",
    "fgrep",
    "rg",
    "ag",
    "ls",
    "dir",
    "cat",
    "type",
    "head",
    "tail",
    "less",
    "more",
    "wc",
    "sed",
    "awk",
    "git",
    "which",
    "where",
    "whereis",
    "man",
    "help",
    "get-command",
    "gcm",
    "select-string",
    "sls",
    "write-output",
    "write-host",
    "get-content",
    "gc",
    "findstr",
    "cd",
    "pwd",
    "mkdir",
    "cp",
    "mv",
    "touch",
    "chmod",
    "tar",
    "zip",
    "unzip",
    "diff",
    "cmp",
    "test",
    "[",
    "pip",
    "npm",
    "winget",
    "choco",
    "brew",
    "apt",
    "yum",
    "dnf",
}
MAX_DEPTH = 3


def parse_args(args):
    """전역 옵션을 걷어내고 (위치 인자[서비스, 동작], 나머지 인자, 이 호출의 --profile 값)을 돌려준다."""
    positional, rest, profile = [], [], None
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            key, eq, val = a.partition("=")
            if key in GLOBAL_WITH_VALUE:
                if not eq and i + 1 < len(args):
                    val = args[i + 1]
                    i += 1
                if key == "--profile":
                    profile = val
                i += 1
                continue
            if key in GLOBAL_FLAGS:
                i += 1
                continue
            rest.append(a)
        elif a.startswith("-") or len(positional) >= 2:
            rest.append(a)
        else:
            positional.append(a)
        i += 1
    return positional, rest, profile


def _need_profile(profile, session, own_env, command):
    chosen = profile or own_env or session
    if chosen not in ALLOWED_PROFILES:
        block(
            "guard_aws",
            (
                "허용된 프로파일 없이 AWS 계정에 접근"
                if not chosen
                else f"허용되지 않은 프로파일: {chosen}"
            ),
            command,
            "계정 혼동을 막기 위해 각 aws/sam 호출에 `--profile joblens-lab` 또는 `--profile joblens-personal` 을 "
            "명시하세요. (기업 실습 계정과 개인 계정을 함께 사용합니다)",
        )


def _reject_unresolvable(positional, command):
    for t in positional:
        if re.search(r"[$`]|^%.*%$", t):
            block(
                "guard_aws",
                "변수·치환이 든 서비스/동작 이름 (정적으로 해석할 수 없음)",
                command,
                "서비스와 동작은 문자 그대로 적으세요 (예: aws s3 ls --profile joblens-lab).",
            )


def _s3_sync_deletes_remote(positional, rest):
    """`s3 sync` 는 목적지가 s3:// 일 때만 원격 삭제다 (s3 -> 로컬 다운로드의 --delete 는 로컬 파일만 지운다)."""
    if positional[:2] != ["s3", "sync"] or "--delete" not in rest:
        return False
    operands = [t for t in rest if not t.startswith("-")]
    return len(operands) >= 2 and operands[1].startswith("s3://")


def _check_rules(which, positional, rest, command):
    normalized = " ".join([which] + positional + rest)
    for pattern, label in BLOCKED:
        if re.search(pattern, normalized, re.IGNORECASE):
            block("guard_aws", label, command, HINT)
    if which == "aws" and _s3_sync_deletes_remote(positional, rest):
        block("guard_aws", "S3 sync --delete (원격 파일 삭제)", command, HINT)


def handle_invocation(which, args, own_env, session, command):
    args = [unescape(a) for a in args]
    if args and re.match(r"[^\x00-\x7f]", args[0]):
        return  # 한글 설명문 줄 ("AWS 연결 없이 ...") 은 호출이 아니다
    positional, rest, profile = parse_args(args)
    _reject_unresolvable(positional, command)
    _check_rules(which, positional, rest, command)
    if "--help" in rest or "-h" in rest:
        return
    if which == "aws":
        service = positional[0] if positional else None
        op = positional[1] if len(positional) > 1 else None
        exempt = (
            "--version" in rest
            or service in (None, "help", "configure", "version")
            or "help" in positional
            or (service == "sso" and op == "login")
        )
        if exempt and not profile:
            return
    elif not (positional and positional[0] in SAM_NEEDS_ACCOUNT):
        return
    _need_profile(profile, session, own_env, command)


def _assignment_only(tokens):
    """대입만 있는 세그먼트인가. (True, AWS_PROFILE 값 또는 None) / (False, None)."""
    toks = list(tokens)
    if toks and toks[0].lower() in (
        "export",
        "set",
        "setx",
        "declare",
        "typeset",
        "local",
        "readonly",
    ):
        toks = toks[1:]
    if not toks:
        return False, None
    prof, i = None, 0
    while i < len(toks):
        m = re.match(r"^(?:\$env:)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", toks[i])
        if m:
            if m.group(1).upper() == "AWS_PROFILE":
                prof = m.group(2).strip("'\"")
            i += 1
            continue
        m2 = re.match(r"^\$env:([A-Za-z_]\w*)$", toks[i])
        if m2 and i + 2 < len(toks) + 0 and toks[i + 1] == "=":
            if m2.group(1).upper() == "AWS_PROFILE":
                prof = toks[i + 2].strip("'\"")
            i += 3
            continue
        return False, None
    return True, prof


def scan_segment(seg, state, depth, command):
    tokens, _targets = split_redirects(seg["tokens"])
    carry = carries(seg["sep"])
    if (
        tokens
        and tokens[0].lower() in ("unset", "remove-item", "ri")
        and any("AWS_PROFILE" in t.upper() for t in tokens[1:])
    ):
        state["profile"] = None
        return
    only, prof = _assignment_only(tokens)
    if only:
        if prof is not None and carry:
            state["profile"] = prof
        return
    idx = command_index(tokens)
    if idx is None:
        return
    own_env, unset_env = None, False
    for k, t in enumerate(tokens[:idx]):
        m = re.match(r"^AWS_PROFILE=(.*)$", t)
        if m:
            own_env = m.group(1).strip("'\"")
        if t == "-u" and k + 1 < idx and tokens[k + 1] == "AWS_PROFILE":
            unset_env = True
    session = None if (unset_env or not carry) else state.get("profile")
    names, args = exe_names(tokens[idx]), tokens[idx + 1 :]

    if names & {"aws", "sam"}:
        handle_invocation("aws" if "aws" in names else "sam", args, own_env, session, command)
        return
    if (
        names & INDIRECT_PS and depth < MAX_DEPTH
    ):  # Start-Process aws -ArgumentList ... : 나머지를 새 호출로 분석
        scan_segment(
            {"tokens": args, "nested": [], "sep": seg["sep"]}, dict(state), depth + 1, command
        )
    if names & INTERPRETERS and depth < MAX_DEPTH:
        for j, a in enumerate(args):
            if a.lower() in INTERP_FLAGS:  # cmd /c aws ... (인용 없는 나머지)
                scan_segment(
                    {"tokens": args[j + 1 :], "nested": [], "sep": seg["sep"]},
                    dict(state),
                    depth + 1,
                    command,
                )
                break
    if depth < MAX_DEPTH:
        for sub in seg["nested"]:
            # 명령 문자열을 실행하는 곳이거나, 큰따옴표 안의 명령 치환($(...), 백틱)이면 다시 명령으로 분석한다.
            if (names & NESTED_EXEC) or "$(" in sub or "`" in sub:
                analyze(sub, dict(state), depth + 1, command)
    if not (names & SAFE_ARG_COMMANDS):  # 안전망: 목록에 없는 래퍼 뒤의 `aws <알려진 서비스>`
        for j in range(idx + 1, len(tokens) - 1):
            nm = exe_names(tokens[j])
            nxt = unescape(tokens[j + 1]).lower()
            if ("aws" in nm and nxt in KNOWN_AWS_FIRST) or ("sam" in nm and nxt in KNOWN_SAM_FIRST):
                handle_invocation(
                    "aws" if "aws" in nm else "sam", tokens[j + 1 :], own_env, session, command
                )
                break


def analyze(text, state, depth, command):
    for seg in tokenize(text):
        scan_segment(seg, state, depth, command)


def main():
    command = get_command(read_payload(fail_closed=True))
    analyze(command, {"profile": None}, 0, command)


if __name__ == "__main__":
    guard_main(main)
