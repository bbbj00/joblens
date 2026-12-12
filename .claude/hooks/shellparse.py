"""세 가드(guard_aws, guard_bash, guard_secrets)가 공유하는 셸 명령 파서.

정규식을 명령 전체 문자열에 덧대면 인용된 산문(커밋 메시지, grep 인자)이 오탐되고, 백슬래시·줄이음·주석 같은
셸 문법으로 쉽게 우회된다. 그래서 명령을 한 번 토큰으로 분해해 세 가드가 같은 구조 위에서 판단한다.

처리하는 것: 따옴표, 백슬래시 이스케이프, 줄이음(\\ 와 PowerShell `), 주석(#), 구분자 종류(; && || | & ( ) 등),
VAR=값 접두어, sudo/timeout/env 같은 래퍼, 리다이렉트.
처리하지 못하는 것(정적 분석의 한계): 변수 확장, 명령 치환의 결과, eval 로 만든 문자열, 스크립트 파일 속 명령.
선형 시간이다 (정규식 역추적 없음).
"""

import re

MAX_COMMAND_CHARS = (
    60_000  # 이보다 길면 분석하지 않고 차단한다 (훅 제한 시간 초과 = fail-open 방지)
)

# 앞의 명령이 정상 종료한 뒤에 이어지는 구분자: 이 조합만 '순차 실행'으로 보고 세션 환경(export 등)을 이어 준다.
_SEQUENTIAL = ("&&", "||", ";", "\n")

WRAPPERS = {
    "sudo",
    "doas",
    "env",
    "command",
    "exec",
    "time",
    "nohup",
    "nice",
    "ionice",
    "xargs",
    "call",
    "start",
    "builtin",
    "stdbuf",
    "setsid",
    "unbuffer",
    "strace",
    "ltrace",
    "timeout",
    "flock",
    "watch",
    "parallel",
    "runas",
    "caffeinate",
    # 셸 예약어: `if x; then aws ...; fi`
    "then",
    "do",
    "else",
    "elif",
    "if",
    "while",
    "until",
    "!",
    "coproc",
}
WRAPPER_OPTS_WITH_ARG = {"-u", "-g", "-n", "-I", "-C", "-D", "-p", "-T", "-U", "-k", "-s", "-w"}
WRAPPER_POSITIONAL = {"timeout": 1, "flock": 1}  # `timeout 5 cmd`, `flock file cmd`
INTERPRETERS = {"bash", "sh", "zsh", "dash", "ksh", "cmd", "powershell", "pwsh"}
INTERP_FLAGS = {"-c", "-lc", "-ic", "-command", "-commandwithargs", "/c", "/k"}
# 문자열을 명령으로 실행하는 곳: 이 명령의 인용 문자열은 다시 명령으로 분석한다.
INDIRECT_PS = {
    "start-process",
    "saps",
    "invoke-command",
    "icm",
    "invoke-expression",
    "iex",
    "invoke-item",
}
NESTED_EXEC = INTERPRETERS | INDIRECT_PS | {"eval", "ssh", "su", "runas", "sg", "script"}

_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_REDIR = re.compile(r"^(\d*)(&>>|&>|>>|>\||>&|>|<<<|<<|<&|<)(.*)$", re.S)


def unescape(tok):
    """셸 이스케이프(`\\x` → `x`)를 풀어 본다. `a\\ws` 가 `aws` 로 실행되는 것을 따라가기 위함."""
    return re.sub(r"\\(.)", r"\1", tok, flags=re.S)


def norm1(token):
    """토큰을 실행 파일 이름으로 정규화: 따옴표·경로·확장자·`$`·중괄호를 걷어낸다 ($sam, "C:\\..\\sam.cmd", aws.exe)."""
    t = token.strip("'\"")
    t = re.split(r"[\\/]", t)[-1].lower()
    t = re.sub(r"\.(exe|cmd|bat|ps1|com)$", "", t)
    return t.lstrip("$").strip("{}")


def exe_names(token):
    """원문과 이스케이프를 푼 형태 양쪽의 실행 파일 이름 (둘 중 하나라도 일치하면 호출로 본다)."""
    return {norm1(token), norm1(unescape(token))}


def tokenize(text):
    """명령을 따옴표 밖의 `; | & ( ) ` { }` 와 줄바꿈으로 나눈다.

    반환: [{"tokens": [...], "nested": [따옴표 안 문자열...], "sep": 이 세그먼트 바로 앞의 구분자 문자열}]
    """
    segments = []
    cur, nested = [], []
    word, qbuf = [], []
    has_word, quote = False, None
    pending, cur_sep = "", ""
    i, n = 0, len(text)

    def flush():
        nonlocal word, has_word, pending, cur_sep
        if has_word:
            if not cur:
                cur_sep, pending = pending, ""
            cur.append("".join(word))
        word, has_word = [], False

    def end_segment():
        nonlocal cur, nested
        flush()
        if cur or nested:
            segments.append({"tokens": cur, "nested": nested, "sep": cur_sep})
        cur, nested = [], []

    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n and text[i + 1] in '"\\$`':
                word.append(text[i + 1])
                qbuf.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                nested.append("".join(qbuf))
                qbuf, quote = [], None
                i += 1
                continue
            word.append(ch)
            qbuf.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < n:  # 따옴표 밖 이스케이프
            nxt = text[i + 1]
            if nxt == "\n":  # 줄이음: 단어가 이어진다
                i += 2
                continue
            if nxt == "\r" and text[i + 2 : i + 3] == "\n":
                i += 3
                continue
            word.append(ch + nxt)  # 이스케이프된 문자는 구분자가 아니다 (find -exec ... \;)
            has_word = True
            i += 2
            continue
        if ch == "`" and text[i + 1 : i + 2] == "\n":  # PowerShell 줄이음
            i += 2
            continue
        if ch == "`" and text[i + 1 : i + 3] == "\r\n":
            i += 3
            continue
        if ch in "'\"":
            quote, has_word = ch, True
            i += 1
            continue
        if ch == "#" and not has_word:  # 단어 시작의 # 는 주석: 줄 끝까지 무시
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "&" and ((i > 0 and text[i - 1] in "<>") or (i + 1 < n and text[i + 1] == ">")):
            word.append(ch)  # 2>&1, &> 같은 리다이렉트
            has_word = True
            i += 1
            continue
        if ch in ";\n|&()`{}":
            end_segment()
            pending += ch
            i += 1
            continue
        if ch.isspace():
            flush()
            i += 1
            continue
        word.append(ch)
        has_word = True
        i += 1
    if quote:
        nested.append("".join(qbuf))  # 닫히지 않은 따옴표도 검사 대상에 포함
    end_segment()
    return segments


def carries(sep):
    """이 세그먼트가 앞 세그먼트의 셸 환경(export 등)을 이어받는가: 순차 실행(; && || 줄바꿈)일 때만."""
    for s in _SEQUENTIAL:
        sep = sep.replace(s, "")
    return sep == ""


def split_redirects(tokens):
    """(명령 토큰, 출력 리다이렉트 대상 목록). `> f`, `>>f`, `2>f`, `&> f` 를 처리한다."""
    cmd, targets = [], []
    i = 0
    while i < len(tokens):
        m = _REDIR.match(tokens[i])
        if not m:
            cmd.append(tokens[i])
            i += 1
            continue
        op, rest = m.group(2), m.group(3)
        if not rest and i + 1 < len(tokens):
            rest = tokens[i + 1]
            i += 1
        if op.startswith(">") or op.startswith("&>"):
            if rest and not re.fullmatch(r"\d+|-", rest):  # 2>&1 같은 fd 복제는 파일이 아니다
                targets.append(rest)
        i += 1
    return cmd, targets


def command_index(tokens):
    """명령 위치의 토큰 인덱스: VAR=값 대입, PowerShell `$x =`, 그리고 sudo/timeout/env 같은 래퍼를 건너뛴다."""
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if _ASSIGN.match(t):
            i += 1
            continue
        if t.startswith("$") and i + 1 < len(tokens) and tokens[i + 1] == "=":
            i += 2  # `$out = aws ...`
            continue
        names = exe_names(t)
        wrapper = next((w for w in names if w in WRAPPERS), None)
        if wrapper:
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 2 if tokens[i] in WRAPPER_OPTS_WITH_ARG else 1
            i += WRAPPER_POSITIONAL.get(wrapper, 0)
            continue
        return i
    return None
