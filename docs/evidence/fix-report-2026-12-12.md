# 수정 리포트: `/review` P1 지적 사항 처리 (2026-12-12)

원본 리포트: `code-review-2026-12-12.md` · 수정 방식: **회귀 테스트를 먼저 쓰고 실패를 확인한 뒤 수정** (커밋 없음)

## 결과 요약

| 항목 | 수정 전 | 수정 후 |
|---|---|---|
| 신규 회귀 테스트 | — | 28개 (`tests/test_review_regressions.py`) |
| 신규 테스트의 수정 전 결과 | **66건 실패/오류** (`fix-before-tests.txt`) | 전부 통과 |
| 전체 테스트 | 69개 통과 | **97개 통과** |
| 재현 스크립트(`review-verify.py`) | 우회 8/9 통과, fail-open, 호출 10회, 영구 failed | 우회 차단, 전부 exit 2, 호출 5회, 재시도 성공 (`review-verification-AFTER-fix-2026-12-12.txt`) |
| 실제 세션 확인 | 전역 옵션 선행 `s3 rb` 통과 | 새 훅이 **차단** (세션에서 직접 시도) |

## 처리 현황 (제안 → 실제)

| 항목 | 결정 | 내용 |
|---|---|---|
| **C1** `guard_aws.py:19` 전역 옵션 우회 | **수정 완료** | 정규식 덧대기 대신 명령을 따옴표·구분자 단위로 쪼개 aws/sam **호출마다** 전역 옵션을 걷어낸 정규화 명령에 규칙 적용 |
| **C2** `guard_aws.py:86` 프로파일 전체 문자열 검사 | **수정 완료** | 프로파일은 그 호출 자신의 `--profile`, 인라인 `AWS_PROFILE=`, 같은 명령줄의 앞선 `export`/`$env:AWS_PROFILE`만 인정. `sudo`·`xargs`·서브셸·`bash -c`·`cmd /c`·PowerShell `& $sam`·`$out = aws …` 추적 |
| **C3** `_common.py:20` fail-open | **수정 완료** | PreToolUse 가드 3종은 잘못된 입력·내부 예외 모두 exit 2. 런처 `run-guard.sh`가 python 없음·비정상 종료(1, 127)도 exit 2로 변환. 비보안 훅(`check_user_prompt`)은 사용자 프롬프트를 지우지 않도록 의도적으로 fail-open 유지 |
| **C4** `collector.py:58` 일시 오류의 영구 failed | **수정 완료** | 일시 오류는 `pending` 유지 + `attempts`(최대 3회). 키·모델·권한 오류는 즉시 **중단하고 Lambda 호출을 실패로** 표시. 스키마 위반만 영구 `failed` |
| **C6** `collector.py:54` 상한 2배 초과 | **수정 완료** | 호출 직전에 원자적으로 차감(`CappedClient` + `try_add_usage`, DynamoDB는 `ConditionExpression`). 재시도·동시 실행·빈 본문 모두 정확히 반영. 최신 공고부터 처리 |
| **I1** 비밀값 조회·로그 | **수정 완료** | `ssm get-parameter --with-decryption`, `get-secret-value`, `kms decrypt` 차단, Bash 명령도 비밀값 검사(`echo … > .env` 포함), 로그·메시지 마스킹 |
| I13 일부 | 수정 완료 | `DynamoStore` 가짜 테이블 테스트, `settings.json` 등록 검증 테스트, Bedrock/Anthropic 오류 분류 테스트 |
| C5 중복 메일, C7 `USAGE#` 500, C8 정규식, C9 보드 격리 | **보류 (P2)** | 재현은 됐으나 실제 영향이 작아 이번 범위에서 제외. `review-verification-AFTER…txt`에 그대로 재현됨 |
| I2~I12, I14 | 보류 | 배포 전·문서 작업으로 별도 처리 |

## 수정 중 발견·해결한 문제 (과정 기록)

1. **런처가 Windows 경로를 처리하지 못함.** `${0%/*}`는 `C:\…` 경로를 자르지 못해 항상 exit 2가 된다. 이 상태로 등록했다면 모든 도구 호출이 차단됐을 것이다. 런처 시험(`LauncherFailClosed`)이 잡았고 백슬래시 경로를 처리하도록 수정했다. 등록 전에 Git Bash로 24가지 조합(입력 4 × 가드 3 × 경로 형식 2)을 실제와 같이 실행해 검증했다.
2. **한글 설명문 오탐 재발.** 새 토큰 방식이 `AWS 연결 없이…` 줄을 aws 호출로 오인했다 (이전에 한 번 고쳤던 회귀). "뒤에 ASCII 하위 명령/옵션이 올 때만 호출"이라는 규칙을 새 방식에도 적용했다.
3. **내가 쓴 테스트의 버그.** `settings.json` 점검 정규식이 `run-guard.sh`의 하이픈을 못 잡았다 (수정함).
4. **PowerShell 변수 대입 호출 누락.** `$out = aws …` 형태가 명령으로 인식되지 않았다 (런북이 실제로 쓰는 형태). 대입 접두어를 건너뛰도록 수정.
5. **기존 테스트 2개를 새 계약에 맞게 변경(약화 아님).** "깨진 입력 → exit 1"은 위험한 동작을 고정하던 테스트라 exit 2로 바꿨고, "LLM 오류 → failed"는 일시 오류가 pending으로 남는 새 동작으로 바꿨다.

## 남은 한계 (정직한 기록)

- 토큰 기반 차단도 우회 가능성이 남는다: 변수 확장(`$CMD`), 인코딩, 스크립트 파일 경유 실행(`python x.py`가 내부에서 호출), heredoc 속 설명문의 오탐. **IAM 최소 권한과 `permissions.deny`와 함께 써야 한다.**
- `export AWS_PROFILE=…`는 **같은 명령줄 안에서만** 인정한다 (세션 환경은 훅에서 볼 수 없음).
- 훅 오류 시 fail-closed라서, python이 없는 환경에서는 Bash 호출이 전부 차단된다 (메시지로 이유를 알려 준다).
- 배포 환경(AWS)에서의 동작은 여전히 미시험이다 (조건부 쓰기, Lambda 비동기 재시도 등).
