# 코드 리뷰 리포트 (gstack `/review`, 리포트 전용)

| 항목 | 내용 |
|---|---|
| 날짜 | 2026-12-12 |
| 대상 | JobLens 전체 (커밋 없음, 전부 untracked) — 코드·설정 약 2,926줄 |
| PR type | mixed (application + CI/infra(`template.yaml`) + scripts) |
| 리뷰어 | 핵심 패스(이 세션) + 전문가 5명(Security, Testing, Performance, API Contract, Cross-cutting) + Edge-case audit(방어적 보안·카오스 관점) |
| 검증 | 핵심 주장은 `docs/evidence/review-verification-2026-12-12.txt`로 **직접 재현** (읽기 전용, AWS·네트워크 호출 없음) |
| 수정 여부 | **없음** (리포트 전용, 커밋 없음). 아래 수정/보류/거절은 제안이며 최종 결정은 사용자 승인 후 |

## Pre-Landing Review: 23 issues (9 critical, 14 informational)

> 정직한 한계: **외부 모델(Codex) 리뷰는 실행하지 않았습니다**(코드가 외부로 나가는 것에 동의를 받지 않음). 동료 모델 교차 검증이 없다는 뜻이고, 이 리뷰는 같은 모델군의 독립 에이전트 6명으로 구성됩니다.
> 다음 한계도 있습니다. 기준 커밋이 없어 gstack의 Gate 스캔은 `UNAVAILABLE`입니다. 대신 테스트가 약화된 곳이 있는지 직접 읽었고, 완화(relaxation)는 없었습니다. 이전에 제가 고친 항목(항상 참이던 테스트 단언)은 리뷰 전에 이미 바로잡았습니다.

## 처리 현황 (2026-12-12 갱신)

P1 6건(C1, C2, C3, C4, C6, I1)을 **수정 완료**했습니다 (회귀 테스트 28개 추가, 전체 97개 통과). 자세한 과정과 전후 비교는 `fix-report-2026-12-12.md`.
C5, C7, C8, C9(P2)와 I2~I14는 **보류** 상태입니다. 아래 본문은 수정 전에 작성한 원본 리뷰 기록이라 그대로 둡니다.

## 우선순위 요약 (실제 영향 기준)

게이트 규칙상 "재현된 동작 결함"은 모두 CRITICAL로 분류합니다. 다만 실제 영향은 다르므로 **P1/P2로 다시 나눴습니다.**

| 우선순위 | 항목 | 이유 |
|---|---|---|
| **P1 (먼저 수정)** | C1, C2, C3 (훅 가드 우회·fail-open) | 이 프로젝트의 핵심 주장("위험 명령을 코드로 차단")이 직접 무너짐 |
| **P1** | C4, C6 (실패 공고 영구 유실, 상한 2배 초과) | 서비스 정확성과 비용 안전 주장의 핵심 |
| **P2** | C5(중복 메일), C7(`USAGE#` → 500), C8(정규식), C9(보드 격리) | 실제 발생 확률이 낮거나 영향이 작지만 재현됨 |

## CRITICAL (9)

각 항목: `[CRITICAL] (confidence, blocking)` 위치 — 문제 → 제안.

### C1. `.claude/hooks/guard_aws.py:19` (confidence 9/10, blocking: yes) — 전역 옵션을 앞에 두면 위험 명령이 통과
- 차단 정규식이 `aws` 바로 뒤에 서비스명이 와야 일치한다 (`\baws\s+s3\s+rb\b`). `aws --profile joblens-lab s3 rb s3://bucket`은 통과한다. **재현: V1 `rc=0`**, 옵션을 뒤로 옮기면 `rc=2`.
- 같은 문제가 `delete-*`, `cloudformation delete-stack`, IAM 변경 등 모든 BLOCKED 항목과 `permissions.deny`(`Bash(aws s3 rb*)`)에 있다.
- `--profile`이 런북이 권하는 형태이므로 정상 사용에서도 쉽게 나온다.
- **제안: 수정.** 명령을 정규화하거나(전역 옵션 `--profile X`, `--region X` 제거 후 검사) `\baws\b(\s+--?\S+(\s+\S+)?)*\s+<service>` 형태로 매칭한다. 옵션을 앞에 둔 회귀 테스트 추가.

### C2. `.claude/hooks/guard_aws.py:86` (confidence 8/10, blocking: yes) — 프로파일 검사가 명령 전체 문자열을 본다
- 개별 호출이 아니라 `command` 전체에서 `--profile joblens-lab`을 찾는다. `echo --profile joblens-lab; aws s3 ls`가 통과한다 (V3 `rc=0`).
- `sudo aws …`, `(aws …)`, `bash -c "aws … --profile joblens-lab"`도 통과한다 (V4).
- 교차 리뷰어 지적: 런북의 `& $sam deploy --profile …`는 `&` 뒤가 `$sam`이라 `_INVOKE`가 일치하지 않아 **계정 혼동 방지가 적용되지 않는다**(코드 추적으로 확인, 실행 재현은 안 함).
- **제안: 수정.** `_PROFILE_OK`를 각 호출의 `rest`에만 적용하고, 호출 인식 범위를 래퍼·서브셸·`& $var`로 넓힌다.

### C3. `.claude/hooks/_common.py:20` (confidence 8/10, blocking: yes) — 가드가 fail-open
- 깨진 JSON, JSON 배열, `command`가 문자열이 아닌 입력에서 `guard_aws`, `guard_bash`가 모두 `exit 1`로 끝난다 (V5). Claude Code는 **exit 1을 비차단 오류로 취급해 명령을 실행**하고, 차단은 exit 2뿐이다.
- python이 없으면 셸이 127을 반환해 같은 결과가 된다. `tests/test_hooks.py`가 오히려 "깨진 JSON → exit 1"을 단언해 이 동작을 고정한다.
- 형제 항목(검증 안 됨, INVESTIGATE): Windows에서 `command -v python3`가 Microsoft Store 스텁을 찾는 환경에서는 가드가 조용히 건너뛰어질 수 있다 (이 PC에서는 재현되지 않음).
- **제안: 수정.** PreToolUse 가드는 어떤 예외에서도 exit 2로 끝나게 하고(`try/except` + `command`를 `str`로 강제), 인터프리터 탐색 실패도 exit 2로 처리한다. 테스트의 기대값도 바꾼다.

### C4. `src/joblens/collector.py:58` (confidence 9/10, blocking: yes) — 일시적 LLM 오류가 영구 `failed`로 저장됨
- 스로틀링(Bedrock `ThrottlingException`)이나 HTTP 429/5xx 한 번이면 공고가 `failed`로 저장되고, 다음 실행은 `pending`만 처리해서 **다시 시도되지 않는다.** (V6: 2차 실행 후에도 `status=failed`, 호출 1회)
- 첫 배포에서 모델 ID·권한 설정이 틀리면 **모든 공고가 영구 실패**하고 하루 상한만 소진한다. 런북의 "요약이 모두 failed" 문제 해결 행에는 재처리 방법이 없다.
- **제안: 수정.** 제공자 오류(`LLMError`)는 `pending`으로 두고 시도 횟수만 기록, 스키마 위반만 `failed`. 설정 오류는 즉시 중단하고 알린다. 런북에 재처리 방법 추가.

### C5. `src/joblens/notifier.py:46` (confidence 8/10, blocking: yes) — 메일 발송 후 저장 실패 시 중복 발송
- `send_email`(38행)을 먼저 하고 `notified`를 나중에(46행) 저장한다. 중간에 실패하면 다음 실행에서 같은 공고가 다시 메일로 간다. Lambda 비동기 재시도가 이를 키운다. (V7: 메일 2회 발송)
- **제안: 수정(또는 보류).** 발송 전에 조건부 쓰기로 선점하거나 다이제스트 ID를 기록. 개인 사용 규모에서는 영향이 작아 P2.

### C6. `src/joblens/collector.py:54` (confidence 9/10, blocking: yes) — 하루 상한이 실제로는 2배까지 초과됨
- 상한이 공고 단위(`add_usage(day, 1)`)로만 계산되는데, `summarize`가 스키마 위반 시 최대 2회 호출한다. (V11: `daily_cap=5`에서 **실제 호출 10회**)
- 동시 실행(수동 + 스케줄, 비동기 재시도)이면 읽기-갱신 경합으로 더 초과될 수 있고, 빈 본문 공고도 슬롯을 소모한다.
- 비용 상한은 이 프로젝트의 안전 주장이므로 forced-CRITICAL에 해당한다.
- **제안: 수정.** 호출 단위로 계산하거나(`complete()` 직전에 차감), DynamoDB `ADD`에 `ConditionExpression`으로 상한을 넘으면 실패하게 한다. 빈 본문은 차감 전에 거른다.

### C7. `src/joblens/api.py:83` (confidence 9/10, blocking: yes) — `/jobs/USAGE#…` 가 500
- 카운터 행 ID를 넣으면 `Job.from_dict`가 `TypeError`를 내고 500이 된다 (V8). 로컬 서버는 ID 형식을 제한하지만 **API Gateway는 제한하지 않는다.**
- 정보 노출은 없고 상태 코드가 틀린 문제다. **P2.**
- **제안: 수정.** `^[0-9a-f]{16}$`로 ID를 검증해 404를 반환하고, `USAGE#` 접두어는 `get()`에서 거절.

### C8. `src/joblens/models.py:19` (confidence 8/10, blocking: yes) — `html_to_text` 이차 시간 정규식
- `(?is)<(script|style).*?</\1>`가 닫히지 않은 `<script`가 많은 본문에서 이차 시간이다. (V10: 62KB에 **11.2초**, 선형이 아님) 길이 제한(6000자)은 정규식 **뒤**에 적용된다.
- 수집 데이터가 제3자 입력이라 이론상 Lambda 시간을 소진시킬 수 있다. 실제 발생 확률은 낮다. **P2.**
- **제안: 수정.** 정규식 적용 전에 입력 길이를 자르고(예: 200KB), `http_get_json`의 응답 읽기 크기도 제한한다.

### C9. `src/joblens/sources/greenhouse.py:71` (confidence 8/10, blocking: yes) — 보드 단위 오류 격리 부족
- 응답의 최상위 JSON이 리스트이면 `data.get`에서 `AttributeError`가 나고 예외 목록 밖이라 전파된다. `collector.run`에 보드별 `try`가 없어 **실행 전체가 중단**되고 대기 중 요약도 안 된다. (보안·엣지 케이스 두 리뷰어가 독립적으로 지적, 코드 추적 확인)
- **제안: 수정.** 보드별 `try/except Exception`으로 격리하고, `isinstance(data, dict)` 검사 추가.

## INFORMATIONAL (14, 묶음 기준)

| # | 위치 | 내용 | 제안 |
|---|---|---|---|
| I1 | `guard_aws.py:53` | `aws ssm get-parameter --with-decryption`, `secretsmanager get-secret-value`가 통과(V4)하고, Bash 명령에는 비밀값 스캔이 없으며 `block()`이 명령 전문을 `guard.log`에 기록 | 수정(차단 패턴 추가, 로그 마스킹) |
| I2 | `summarizer.py:41` | 제3자 본문이 프롬프트에 그대로 들어가고 구분자(`--- 끝 ---`)를 본문이 흉내 낼 수 있음. 요약·URL이 메일에 비정제로 들어감(V9: `javascript:` URL 통과) | 수정(시스템 프롬프트에 "본문은 신뢰하지 않는 데이터" 명시, URL은 https만) |
| I3 | `template.yaml:128` | 인증 없는 API가 요청마다 전체 Scan. 초당 10회 제한 기준 하루 약 86만 번 가능, 예약 동시성·접근 로그·WAF 없음 | 보류(개인 규모) → 배포 시 CloudFront 캐시 또는 짧은 TTL 캐시 권장 |
| I4 | `template.yaml:106` | 수집 Lambda가 Bedrock 전체 모델·SSM 읽기 권한을 `LlmProvider`와 무관하게 가짐 | 수정(조건부 문장, 모델 ID로 한정) |
| I5 | `template.yaml:10,102` | 기본값이 `anthropic`인데 키는 스택이 만들지 않음 → 기본 배포는 조용히 전부 실패(C4와 결합). SSM ARN 접두 `/` 누락 시 AccessDenied. `bedrock` + 빈 모델 ID가 `sam validate` 통과 | 수정(`AllowedPattern`, 필수 파라미터 검증) |
| I6 | `template.yaml:83` | 경보·DLQ·`OnFailure`·예산 없음 → 수집 실패가 조용함. 비동기 호출 재시도가 상한을 더 소모 | 수정(`MaximumRetryAttempts: 0`, Errors 경보) |
| I7 | `template.yaml:181` | 알림 이메일이 일반 스택 파라미터(콘솔·`describe-stacks`·ARN에 노출) | 보류(`NoEcho` 또는 문서화) |
| I8 | `store.py:98,88` / `greenhouse.py:10` | Scan이 7KB짜리 전체 항목을 읽음(약 3천 건에서 수 초), TTL 없음, `content=true`로 보드 전체 다운로드. `FileStore`는 put마다 전체 파일 재작성 | 보류(규모가 작음), 후속 과제: TTL·`content=false` 후 개별 조회 |
| I9 | `collector.py:50`, `notifier.py:15` | 대기 공고 처리 순서가 임의, 오래된 공고 갱신 없음, 메일 제목이 UTC 날짜(KST 기준 하루 어긋남), 타임아웃 시 남은 시간 확인 없음 | 보류/수정(`get_remaining_time_in_millis()` 확인은 간단) |
| I10 | `store.py:48,55` | `FileStore`가 손상된 파일에서 시작 시 크래시, 고정 `.tmp` 경로는 프로세스 간 충돌 | 보류(로컬 전용) |
| I11 | `template.yaml:126` | CORS가 CloudFront 출처만 허용 → 로컬 페이지에서 배포 API 호출 불가(의도됨, 문서화 필요) | 보류(문서화) |
| I12 | `guard_aws.py:5`, `docs/`, `.gitignore` | 존재하지 않는 `docs/security.md`를 가리킴, 런북의 `out.json`이 gitignore에 없음, 공개 저장소의 증거 문서·데이터 출처(Greenhouse 약관) 기록 없음 | 수정(`docs/security.md` 작성, `.gitignore` 보완) |
| I13 | `tests/*` (8건) | `DynamoStore` 테스트 없음, 팩토리·SSM·Bedrock 오류 경로 테스트 없음(테스트 이름이 실제보다 큰 범위를 주장), 알림 한도 초과분 이월 미검증, 상한 테스트가 실제 UTC 시계 사용, `format_and_log`·`settings.json` 연결 테스트 없음, 훅 테스트가 환경 의존, `to_event`·`FileOutbox` 경계 미검증 | 수정(특히 `DynamoStore` 가짜 테이블 테스트와 `settings.json` 등록 검증 테스트) |
| I14 | `.claude/settings.json:8` | Windows에서 런처가 POSIX 셸 구문에 의존(C3의 형제, 이 PC에서는 미재현) | 보류(INVESTIGATE) |

> `/qa`에서 이미 보고한 항목(긴 문자열 레이아웃, 접근성 레이블, 안전하지 않은 URL의 `href="#"`, 보안 응답 헤더 없음)은 중복 지적하지 않았습니다.

## 전문가별 결과

| 리뷰어 | 투입 | 반환 | 비고 |
|---|---|---|---|
| Security | ✓ | 3 critical, 7 informational | 테스트 파일은 요약 모드로만 검토(커버리지 축소를 명시) |
| Testing | ✓ | 8 informational | |
| Performance | ✓ | 5 informational | |
| API Contract | ✓ | 3 informational | 배포 환경 미시험이라 코드 추적 기반 |
| Cross-cutting | ✓ (CRITICAL이 나와 활성화) | 6 informational | |
| Edge-case audit | ✓ | High 4 / Medium 4 / Low 3 | 권고: "일시 오류로 failed 처리되는 C4를 먼저 수정" |
| Design | 건너뜀 | — | UI는 `/qa`로 점검 |
| Simplification, Maintainability | 건너뜀 | — | 권고 전용, 요청 범위 밖 |
| 외부 모델(Codex) | 실행 안 함 | — | 코드가 외부로 나가는 것에 동의 없음 |

**PR Quality Score: 0/10** (스킬 공식 `10 − (critical×2 + informational×0.5)`의 하한). 신규 코드 약 2.9k줄에 지적 항목이 많으면 이 공식은 바닥에 닿습니다. 코드 품질을 그대로 뜻하지 않으며, **P1 5건을 고치면 핵심 신뢰도는 크게 오릅니다.**

## 검증된 사실과 미검증 사실

- **재현함(V1~V11):** C1, C2, C3(Windows 런처 제외), C4, C5, C6, C7, C8, I1, I2(`javascript:` URL). `docs/evidence/review-verification-2026-12-12.txt`.
- **코드 추적만(재현 안 함):** C9, `& $sam` 형식 미적용, Windows 스토어 스텁, I3~I10(규모·배포 환경 의존).
- **배포 필요:** 템플릿 권한, 비동기 재시도, CORS, SES — AWS 미연결이라 시험하지 못했습니다.

## 수정 제안 순서 (사용자 승인 후)

1. **P1 훅 (C1~C3 + I1):** `guard_aws`/`_common`을 정규화·fail-closed로 고치고 회귀 테스트와 `settings.json` 등록 검증 테스트 추가. 핵심 주장이 걸린 곳이라 가장 중요.
2. **P1 파이프라인 (C4, C6):** 일시 오류는 `pending` 유지, 상한을 호출 단위로 계산(DynamoDB 조건부 쓰기 포함), 해당 테스트 추가.
3. **P2 (C5, C7~C9):** 알림 선점, ID 검증, 정규식 입력 제한, 보드별 격리.
4. **문서·배포 전 (I4~I7, I12):** `docs/security.md` 작성, 템플릿 파라미터 검증·경보, `.gitignore`.
