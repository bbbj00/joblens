#!/bin/sh
# PreToolUse 가드 런처 (fail-closed).
#
# Claude Code 는 exit 2 만 '차단'으로 취급하고 1, 127 같은 다른 종료 코드는 도구를 그대로 실행한다.
# 그래서 python 이 없거나 가드가 비정상 종료해도 안전을 위해 exit 2 로 바꾼다.
#
# 사용: sh run-guard.sh <가드 스크립트 이름>   (stdin 은 python 에 그대로 전달된다)

SCRIPT="$1"
# 이 스크립트가 있는 폴더. Windows 경로(C:\...\run-guard.sh)도 처리한다.
case "$0" in
  */*) DIR="${0%/*}" ;;
  *\\*) DIR="${0%\\*}" ;;
  *) DIR="." ;;
esac

PY=$(command -v python3 || command -v python) || PY=""
if [ -z "$PY" ]; then
  echo "python 인터프리터를 찾지 못해 보안 가드($SCRIPT)를 실행할 수 없습니다. 안전을 위해 차단합니다." >&2
  exit 2
fi

"$PY" "$DIR/$SCRIPT"
rc=$?
case "$rc" in
  0 | 2) exit "$rc" ;;
esac
echo "보안 가드($SCRIPT)가 비정상 종료했습니다(rc=$rc). 안전을 위해 차단합니다." >&2
exit 2
