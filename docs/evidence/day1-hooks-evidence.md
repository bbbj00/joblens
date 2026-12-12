# 1일차 증거: 훅이 실제 세션에서 동작함

## 1. 단위 테스트 (Claude 없이 stdin JSON만 입력)
- `tests/test_hooks.py` 22개 + `tests/test_pipeline.py` 22개 = **44개 통과** (`python -m unittest discover -s tests -p "test_*.py"`)
- 차단 대상: S3 삭제·퍼블릭 개방, IAM 키 생성, 고비용 리소스, 재귀 삭제 계열, force-push, 키·계정 ID 기록
- 정상 명령(`aws sts get-caller-identity`, `sam deploy`, `aws s3 sync ./web …` 등)은 통과

## 2. 실제 Claude Code 세션에서의 동작 (의도하지 않은 실증, 2026-12-12)
- 훅 등록 직후, 검증용 셸 명령 **텍스트 안에** 재귀 삭제 문자열이 포함되어 있었는데
  `PreToolUse:Bash` 훅(`guard_bash`)이 그 명령의 실행을 차단했다. → 훅이 세션에 즉시 적용됨을 확인.
- 같은 일이 한 번 더 발생했다. 이번에는 이 증거 문서를 만드는 셸 명령 안의 설명 문구가 원인이었다.
- `PostToolUse` 훅(`format_and_log`)이 파일 Write 직후 `.py` 파일에 black을 자동 적용하고 감사 로그를 남겼다
  (`.claude/logs/audit.log`, `format.log`).
- 등록된 명령 문자열을 그대로 실행한 end-to-end 검증에서 차단 3종(`guard_aws`, `guard_bash`, `guard_secrets`),
  프롬프트 차단(`check_user_prompt`), 상태 주입(`inject_status`), Stop 통과(`require_green_tests`)를 확인했다.

## 3. 발견한 한계 (docs/security.md 에 반영할 것)
- **오탐:** 차단 대상 문자열이 인용·설명 목적으로 명령에 포함되어도 막힌다. 정규식은 의도를 구분하지 못한다.
  (대응: 설명 문서는 Write 도구로 작성, 검증 스크립트는 파일로 분리)
- **우회 가능성:** 정규식 블랙리스트는 변수, 인코딩, 스크립트 파일 경유로 우회할 수 있다.
  → IAM 최소 권한, `permissions.deny` 와 병행 (6일차 우회 실험에서 사례 기록)
- **환경 의존:** Windows 에서 `bash` 가 WSL bash 로 해석되면 훅 명령의 `command -v python3` 가 실패할 수 있다.
  Claude Code 는 Git Bash 로 훅을 실행하므로 Git Bash 기준으로 검증했다.
- **인코딩:** Windows 기본 코드페이지(cp949)에서 한글 입출력이 깨지는 문제를 UTF-8 고정으로 해결했다 (`_common.py`).
