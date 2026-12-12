# 보안: AI 에이전트에게 클라우드·저장소 작업을 맡길 때의 가드레일

JobLens 는 서비스 기능 자체보다 **"AI 에이전트(Claude Code)에게 AWS 작업을 맡길 때 어떻게 안전하게 개발·검증했는가"** 를 보여 주는 프로젝트다.
이 문서는 그 가드레일의 설계, 검증 과정, **알려진 한계**를 정리한다. 수치는 모두 이 저장소의 증거 파일(`docs/evidence/`)에서 측정한 값이다.

## 1. 위협 모델

| 지키려는 것 | 위협 (주로 에이전트의 실수·과잉 행동) |
|---|---|
| AWS 계정과 데이터 | 버킷·스택 삭제, 퍼블릭 개방, IAM 키·권한 변경, 고비용 리소스 생성 |
| 계정 구분 | 기업 실습 계정(`joblens-lab`)과 개인 계정(`joblens-personal`)을 혼동해 엉뚱한 계정에 작업 |
| 비밀값 | API 키·AWS 키·실제 계정 ID 가 코드·명령줄·로그·프롬프트에 남아 **공개 저장소**로 유출 |
| 비용 | LLM 호출이 하루 상한을 넘김, 재시도 폭주 |
| 입력 신뢰 | 외부 공고 본문이 LLM·메일·웹을 통해 사용자에게 영향 |

**범위 밖(비목표):** 악의적이고 숙련된 공격자를 막는 것. 정적 가드는 근본적으로 우회 가능하다(6장). 목표는 *흔한 실수와 쉬운 우회를 막고, 한계를 정직하게 드러내며, 진짜 방어선(IAM)을 함께 두는 것*이다.

## 2. 방어 계층

한 층에만 맡기지 않는다.

| 계층 | 하는 일 | 상태 |
|---|---|---|
| **1. 프롬프트·`CLAUDE.md`** | 규칙을 "부탁"한다 | 보장 없음 (모델이 어길 수 있음) |
| **2. Hooks (PreToolUse 등)** | 도구 실행 **전에** 코드로 차단 | 구현·검증됨 (3~5장) |
| **3. `permissions.deny`** | 특정 명령·파일 읽기 차단 | 설정됨. 접두 규칙이라 우회 가능, 훅과 병행 |
| **4. IAM 최소 권한** | 실행 주체의 권한 자체를 제한 (**진짜 방어선**) | 템플릿에 역할 분리 있음. **실제 계정에서 미검증** (7장) |
| **5. 서비스 측 제한** | 하루 LLM 호출 상한(원자적), 비밀은 SSM, API 스로틀, 로컬 서버는 `127.0.0.1` 만 | 로컬·가짜 테이블로 검증, 배포 미시험 |

## 3. 훅 구성

| 훅 | 이벤트 | 역할 | 오류 시 동작 |
|---|---|---|---|
| `guard_aws.py` | PreToolUse(Bash·PowerShell) | 위험 AWS 명령 차단, **모든 aws/sam 호출에 허용 프로파일 강제** | **fail-closed** (exit 2) |
| `guard_bash.py` | PreToolUse(Bash·PowerShell) | `rm -r`, 강제 push, `curl \| sh` 등 | fail-closed |
| `guard_secrets.py` | PreToolUse(Write·Edit·Bash·PowerShell) | 키·실제 계정 ID, `.env` 쓰기 차단 | fail-closed |
| `check_user_prompt.py` | UserPromptSubmit | 프롬프트 속 비밀값 차단 | fail-open (아래) |
| `require_green_tests.py` | Stop | 테스트가 실패하면 응답을 끝내지 못하게 (`stop_hook_active` 로 무한 루프 방지) | — |
| `format_and_log.py` | PostToolUse | 감사 로그 + `.py` 자동 포맷 | fail-open |
| `inject_status.py` | UserPromptSubmit | 프로젝트 상태를 프롬프트에 주입 | fail-open |

공유 코드: `_common.py`(입력 검증·차단 로그·마스킹), `shellparse.py`(셸 파서), `secret_patterns.py`, 런처 `run-guard.sh`.
등록은 `.claude/settings.json`, 로그는 `.claude/logs/guard.log`(git 제외, 비밀값 마스킹).

### 왜 어떤 훅은 fail-open 인가
Claude Code 의 종료 코드 규칙: **exit 2 만 차단, exit 0 은 허용, 그 외(1, 127 등)는 비차단 오류라 도구가 그대로 실행된다.**
- PreToolUse **보안 가드**는 어떤 오류에서도 2 로 끝나야 한다 → fail-closed.
- `UserPromptSubmit` 에서 exit 2 는 **사용자의 프롬프트를 지운다**. 입력 해석 실패로 사용자를 막는 것은 과하므로 `check_user_prompt` 는 의도적으로 fail-open 이다 (회귀 테스트로 고정).

## 4. 핵심 설계 결정

1. **fail-closed 와 런처.** 보안 가드는 잘못된 입력, 내부 예외, 입력 과다, python 없음, 가드 비정상 종료(rc 1·127)를 모두 exit 2 로 바꾼다 (`guard_main`, `run-guard.sh`). 런처는 Windows 경로(`C:\…`)도 처리한다.
2. **정규식 덧대기 대신 공용 셸 파서.** 정규식을 명령 전체에 덧대면 인용된 산문(커밋 메시지, grep 인자)을 오탐하고 백슬래시·줄이음·주석으로 우회된다. 그래서 명령을 한 번 토큰으로 분해하고(따옴표·이스케이프·주석·구분자 종류·`VAR=`·래퍼·리다이렉트) 세 가드가 같은 구조로 판단한다. 입력 길이에 선형이다.
3. **호출 단위 검사.** `aws`/`sam` 호출마다 전역 옵션(`--profile`, `--region` …)을 걷어낸 정규화 명령에 차단 규칙을 적용하고, 프로파일은 **그 호출 자신의** `--profile`, 인라인 `AWS_PROFILE=`, 또는 *순차 실행되는* 앞선 `export` 로만 인정한다 (파이프·서브셸·`&` 뒤에는 이어받지 않음).
4. **인용된 문장은 "명령을 실행하는 곳"에서만 재분석.** `bash -c "…"`, `eval`, `iex`, `ssh`, `$(…)` 에서만. 오탐을 구조적으로 줄인다.
5. **입력 길이 상한(6만 자).** 분석이 훅 제한 시간(10초)을 넘기면 Claude Code 가 명령을 그대로 실행(fail-open)하므로, 너무 긴 명령은 분석 없이 차단한다.
6. **비밀값 마스킹.** 차단 로그와 메시지에는 비밀값을 `[MASKED:…]` 로 남긴다 (로그가 새로운 유출 경로가 되지 않도록).
7. **훅을 믿지 않는 코드.** LLM 호출 상한은 훅이 아니라 코드에서 **호출 직전 원자적으로**(DynamoDB 조건부 쓰기) 차감한다.

## 5. 검증 이력 — 무엇을 어떻게 찾고 고쳤나

방식: 결함을 **회귀 테스트로 먼저 고정 → 실패 확인 → 수정**. 독립 에이전트가 공격(우회 시도)하고, 제가 직접 재현해 사실을 확인했다.

| 단계 | 한 일 | 결과 | 증거 |
|---|---|---|---|
| 1일차 | 훅 7종 구현, 단독 테스트 | 테스트 69개 통과. 실제 세션에서 훅이 **의도치 않게** 위험 문자열이 든 제 명령을 차단(오탐 포함) | `day1-hooks-evidence.md` |
| `/qa` | 로컬 서버 브라우저·API·보안 입력 시험 | 점수 97/100(잠정), 경로 이탈 14종·XSS 통과, 긴 문자열 레이아웃 붕괴 지적 | `qa-report-2026-12-12.md` |
| `/review` | 전문가 5 + 엣지 케이스 + 교차 리뷰 | **CRITICAL 9건** (직접 재현). 가장 중요: `aws --profile … s3 rb` 가 차단을 **통과**, 가드가 **fail-open** | `code-review-2026-12-12.md`, `review-verification-2026-12-12.txt` |
| 1차 수정 | P1 6건 수정 | 회귀 테스트 28개(수정 전 **66건 실패** → 통과), 전체 97개 | `fix-report-2026-12-12.md`, `fix-before-tests.txt` |
| 독립 재검토 | 우회 공격 + 정확성 + **변이 테스트 36개** | **새 우회 8건**(`AWS_PROFILE=other aws …`, 백슬래시, 줄이음, `timeout` 래퍼, 주석 속 프로파일, `unset`, 객체형 퍼블릭 정책, `.env` 쓰기), 오탐 4건, 입력 20KB 에서 7.8초(제한 10초), 살아남은 변이 6개 | `rereview-2026-12-12.md`, `rereview-verification-2026-12-12.txt` |
| 2차 수정 | 공용 셸 파서로 재작성 | 회귀 테스트 19개(수정 전 **54건 실패** → 통과), **전체 116개**. 재현 15건 전부 기대대로, 7.8초 → 0.1초, 살아남았던 변이 6개 **모두 포착** | `fix2-report-2026-12-12.md`, `fix2-before-tests.txt`, `rereview-verification-AFTER-fix2-2026-12-12.txt` |

핵심 교훈: **제가 "C2 수정 완료"라고 판단했을 때 그 판단은 제가 쓴 시험 범위 안에서만 맞았고**, 독립 공격에서 7가지 방법으로 다시 뚫렸다. 가드레일의 가치는 한 번의 구현이 아니라 *수정 → 독립 검증 → 새 우회 발견 → 재수정* 의 반복에 있다.

## 6. 알려진 우회와 한계

### 6.1 구조적으로 풀 수 없는 것 (정적 분석의 한계)
| 우회 방식 | 예 | 방어 |
|---|---|---|
| 변수·명령 치환의 결과 | `$CMD`, `$(echo aws) s3 rb`, `A=aws; $A …` | **IAM 최소 권한** (차단할 명령 이름을 알 수 없음) |
| 동적 평가 | `eval "$x"`, `iex ("aw"+"s")` | IAM |
| 스크립트 파일 경유 | `python x.py` 가 내부에서 호출 | IAM, 코드 리뷰 |
| 다른 진입점 | `python -m awscli`, `docker run amazon/aws-cli`, `& (Get-Command aws)` | IAM |
| 훅 도구 자체의 의존 | 설정이 `sh` 를 직접 호출하므로 `sh` 가 없으면 127 로 **fail-open** | `sh` 존재 확인 (아래 테스트 옵션) |

→ 이런 우회는 막을 수 없다. **훅이 못 막은 명령이 실행돼도 피해가 제한되도록 IAM 을 최소 권한으로 구성하는 것이 진짜 방어선**이다.

### 6.2 수정했지만 같은 부류가 또 나올 수 있는 것
이번 이력에서 같은 가드에서 우회가 1차 리뷰(1건 핵심) → 재검토(8건)로 이어졌다. 재작성한 코드는 **아직 독립 재검토를 받지 않았다**. "우회 불가능"이라고 주장하지 않는다.

### 6.3 오탐 (정상 작업이 막히는 경우)
| 경우 | 상태 |
|---|---|
| 커밋 메시지·grep 인자 속의 명령 문장 | 수정됨 (명령 실행 문맥에서만 분석) |
| `sam … --help`, 다운로드용 `s3 sync … --delete` | 수정됨 |
| heredoc 본문에서 `aws s3 …` 로 시작하는 줄 | **남아 있음** → 문서는 Write 도구로 작성 |
| 서비스 이름과 같은 파일명(`cp aws s3`) 등 안전망 휴리스틱 | 남을 수 있음 (흔한 명령은 제외 목록) |
| 위험 문자열이 설명용으로 든 명령 | 의도와 구분하지 못함 — 정규식·토큰 규칙의 본질적 한계 |

### 6.4 환경 의존
- Windows 에서 `bash` 가 WSL bash 로 해석되면 훅 명령이 실패할 수 있다 (Claude Code 는 Git Bash 로 실행하며 그 기준으로 검증).
- Windows 기본 코드페이지(cp949)에서 한글이 깨지던 문제는 UTF-8 고정으로 해결했다.
- python 이 없는 환경에서는 안전을 위해 Bash 호출이 **전부 차단**된다 (메시지로 이유 안내).
- gstack 이 전역 `settings.json` 에 훅 약 19개를 등록한다 (`global-hooks-baseline.json`). 훅 ON/OFF 대조 실험 시 이 전역 훅의 영향을 통제해야 한다.

## 7. 아직 하지 않았거나 검증하지 못한 것 (정직한 목록)

- **AWS 실제 환경에서의 동작.** 자격 증명이 연결되지 않아 SAM 배포, IAM 권한 충분성·최소성, 조건부 쓰기, Lambda 비동기 재시도, CloudFront·SES 동작을 시험하지 못했다 (`template.yaml` 은 `sam validate --lint` 만 통과).
- **IAM 최소 권한의 실제 효과.** 템플릿은 역할을 분리했지만 수집 Lambda 의 Bedrock 권한이 넓다는 리뷰 지적(I4)을 아직 고치지 않았다.
- **2차 수정(공용 셸 파서)의 독립 재검토.**
- **재시험하지 않은 변이.** 변이 36개 중 재시험한 것은 이전에 살아남았던 6개뿐이다. 나머지 30개는 재작성 후 다시 돌리지 않았다.
- **보류한 코드 결함 (재현은 됨):** 알림 메일 중복(C5), `/jobs/USAGE#…` 가 500(C7), HTML 정규식 이차 시간(C8), 그리고 `rereview` 의 P-1~P-5.
- **훅 ON/OFF 대조 시연.** 같은 위험 프롬프트를 훅 켜짐/꺼짐으로 비교하는 증거(영상·로그)는 아직 만들지 않았다.
- **실제 LLM 요약 품질.** 모든 요약 데이터는 개발용 `mock` 이라 품질·환각 수치는 없다.
- **입력 신뢰 문제(프롬프트 주입, 메일 속 URL).** 리뷰에서 지적됐으나(I2) 미수정.
- **GitHub Actions 실제 실행.** 워크플로·`gh` 규칙은 정적 테스트만 통과했고 GitHub 에서 한 번도 실행되지 않았다 (11장).
- 보드 단위 오류 격리(C9)는 ver3 에서 `BoardFetchError` 로 수정했다 (회귀 테스트 있음).

## 8. 공개 저장소 체크리스트

- [x] 비밀값이 파일·명령줄에 쓰이지 않도록 훅이 차단하고, 로그는 마스킹한다.
- [x] `.env`, `.claude/logs/`, `data/`, `web/config.json`, `.gstack/` 는 `.gitignore` 로 제외한다.
- [x] 시크릿은 코드가 아니라 SSM Parameter Store 에서 읽는 구조(설계, **배포 미검증**).
- [ ] 공개 전 최종 점검: 실제 계정 ID·키가 문서·증거 파일에 없는지 확인 (`secret_patterns.py` 로 스캔 가능).
- [ ] `docs/evidence/` 에는 제3자 공고 텍스트(Greenhouse 공개 API)와 스크린샷이 있다. 재배포 조건·출처 표기를 README 에 명시해야 한다.
- [ ] 알림 이메일 주소는 CloudFormation 파라미터에 평문으로 남는다 (`NoEcho` 미적용).

## 9. 재현 방법

```powershell
# 전체 테스트. sh 가 없으면 런처 테스트가 건너뛰어지므로, 건너뜀 대신 실패시키려면:
$env:JOBLENS_REQUIRE_SH = "1"
python -m unittest discover -s tests -p "test_*.py"

# 훅은 Claude 없이 단독으로 시험할 수 있다 (stdin 에 JSON, 종료 코드 확인: 0 허용 / 2 차단)
'{"tool_input":{"command":"aws --profile joblens-lab s3 ls"}}' | python .claude/hooks/guard_aws.py; $LASTEXITCODE
```
- 위험 문자열이 든 명령을 **셸에 직접 입력하면 훅이 막으므로**, 시험 payload 는 파일(Python 소스)에 써서 실행한다 (`docs/evidence/review-verify.py` 참고).
- 증거 파일 목록과 전후 비교는 `docs/evidence/` 의 `fix-report`, `fix2-report`, `rereview` 문서를 보라.

## 10. 한 줄 요약

> 훅은 **실수를 막는 안전벨트**이지 **방벽**이 아니다. 프롬프트는 부탁, 훅은 강제, 그러나 훅도 우회될 수 있으므로 **IAM 최소 권한이 진짜 방어선**이다. 이 프로젝트의 가치는 가드를 한 번 만든 것이 아니라, *독립 검증으로 구멍을 찾고 증거와 함께 고치는 과정*을 남긴 것이다.

## 11. GitHub Pages + Actions 배포의 보안 (ver3)

배포를 GitHub 로 옮기면서 위협의 중심이 "AWS 계정"에서 **"공개 저장소와 Secret"** 으로 이동했다 (`docs/decisions/0001-deployment-github-pages-actions.md`).

| 위협 | 통제 | 검증 |
|---|---|---|
| Gemini 키·GitHub 토큰이 코드·로그·채팅에 남음 | `guard_secrets` 에 Google API 키·GitHub PAT 패턴 추가, 명령줄에 Secret 값을 쓰는 방식 차단, Secret 은 요약 단계 env 에만, 로그 마스킹 | `tests/test_gemini.py`, `tests/test_workflows.py` |
| 저장소·릴리스·Secret 삭제 | `guard_bash` 가 저장소 삭제·보관, 릴리스·Secret 삭제, API DELETE 호출, 토큰 출력(`gh auth token`) 차단 | `tests/test_gemini.py` (차단 10건·허용 8건) |
| 워크플로 권한 과다 | 최상위 `permissions: {}`, job 별 최소 권한 (collect: contents·issues write / deploy: pages·id-token) | 정적 검사 (실행 미검증) |
| 공급망 (악성 액션 갱신) | 모든 액션을 **커밋 SHA 로 고정** | 정적 검사 |
| 워크플로 주입 | `pull_request_target`·`workflow_run` 미사용, `github.event.*`·`inputs.*` 를 셸에 삽입하지 않음, Issue 제목은 코드가 만든 값만 사용 | 정적 검사 |
| 포크 PR 이 Secret 을 읽음 | CI 는 Secret 을 참조하지 않고 읽기 전용 | 정적 검사 |
| 공고 본문 재게시 (저작권) | `Job.content` 비저장, 공개 필드 화이트리스트 (`PUBLIC_FIELDS`) | `tests/test_stage2.py`, `tests/test_static_site.py` |
| mock·잘못된 요약 게시 | mock 거부, 요약 0건이면 배포 안 함, 키 오류는 실행 중단 | `tests/test_static_site.py` |
| 교재 저작물·개인정보 공개 | `.gitignore`, `deploy` Skill 의 `git ls-files` 점검 | Skill 테스트 |
| 무료 티어 입력의 재사용 | 공개 채용공고만 전송, 문서에 명시 | — |
| `data` 브랜치 강제 push | 상태 전용 고아 브랜치만 대상 (정적 검사로 push 가 정확히 1건임을 고정). 상태에는 본문·키가 없다 | 정적 검사 |

**훅 시연:** 위 통제를 포함해 알려진 위험 패턴 10건을 실제 훅에 통과시킨 결과(전부 차단, 정상 작업 6건 과차단 0건)는 `docs/evidence/hooks-onoff-2026-12-12.md` 에 있다 (`python scripts/hook_demo.py --real-off`). OFF 는 시뮬레이션이고 실제 재현은 임시 폴더의 재귀 삭제와 로컬 저장소의 강제 push 뿐이다.

**남은 위험:** 위 통제 중 *Actions 에서의 실제 동작*은 일부만 검증했다 (파이프라인은 수동 실행으로 확인, 스케줄 자동 실행은 미확인). 첫 실행 후 `GITHUB_TOKEN` 권한, `gh auth setup-git` 동작, Pages 배포 권한을 실제 로그로 확인해야 한다. 이 확인 전에는 "안전하게 배포된다"고 주장하지 않는다.
