# JobLens

[![CI](https://github.com/bbbj00/joblens/actions/workflows/ci.yml/badge.svg)](https://github.com/bbbj00/joblens/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

클라우드·AI **신입/인턴 공개 채용공고**(Greenhouse)를 하루 1회 모아 LLM(Gemini 무료 API)이 **한국어 3줄**로 요약하고, 정적 웹사이트(GitHub Pages)와 일일 GitHub Issue 로 알려 주는 서비스입니다.

**라이브 사이트:** https://bbbj00.github.io/joblens/

이 프로젝트에서 서비스만큼 중요한 것은 **AI 코딩 에이전트(Claude Code)를 안전하게 쓰며 개발·배포한 방식**입니다. 위험한 명령을 코드로 막는 Hooks, 반복 절차를 담은 Skills, 기획 → 검토 → QA → 리뷰의 기록이 이 저장소에 함께 있습니다 ([안전 체계](#안전-체계-ai-에이전트를-안전하게-쓰기) 참고).

> **현재 상태 (2026-12-13)**
> 배포되어 동작합니다: CI 와 파이프라인(수동 실행)이 GitHub 에서 성공했고 사이트에 38건이 올라와 있습니다.
> 아직 확인하지 못한 것은 [알려진 한계](#알려진-한계)에 모았습니다. 측정하지 않은 수치는 쓰지 않습니다.

## 기획 의도와 풀려는 문제

### 기획 의도

**"AI 코딩 에이전트에게 클라우드·저장소 작업을 맡기면서도 안전하게 개발·배포·운영할 수 있는가"**를 실제로 동작하는 서비스 하나로 보여 주려는 프로젝트입니다. 서비스(채용공고 요약)는 그 개발 체계를 적용해 볼 **현실적이고 작은 대상**으로 골랐습니다. 그래서 이 저장소에는 서비스 코드와 함께 위험한 명령을 코드로 막는 Hooks, 반복 절차를 담은 Skills, 검토·시연 기록이 같이 들어 있습니다. 모두 **무료 구성**(공개 저장소의 GitHub Actions·Pages, Gemini 무료 티어)으로 운영 가능하게 만든 것도 의도입니다.

### 풀려는 문제 ①: 신입·인턴 구직자의 공고 탐색

| 항목 | 내용 |
|---|---|
| **대상** | 클라우드·AI 직무의 신입/인턴 공고를 찾는 구직자 (현재는 Greenhouse 를 쓰는 해외 기업 Stripe·Databricks 공고만 수집) |
| **문제** | 공고가 기업별 채용 페이지에 흩어져 있고, 본문이 길어 "내 조건에 맞는가"를 판단하는 데 시간이 든다. 새 공고가 올라와도 놓치기 쉽다 |
| **원인** | 채용 정보가 기업마다 따로 게시되고, 본문이 긴 서술형 원문이라 핵심(하는 일 · 필수 자격 · 근무지)을 직접 찾아 읽어야 한다. 새 공고를 알려 주는 방법도 사이트마다 제각각이다 |
| **해결책** | 공개 API 로 매일 자동 수집 → 신입/인턴만 선별 → **한국어 3줄 요약**(하는 일 / 필수 자격 / 근무지·조건) → 검색·필터가 되는 한 페이지로 게시 + 새 공고는 GitHub Issue 로 하루 1건 알림. 요약은 참고용이라 **항상 원문 링크를 함께** 보여 준다 |

### 풀려는 문제 ②: AI 에이전트에게 작업을 맡길 때의 안전

| 항목 | 내용 |
|---|---|
| **대상** | Claude Code 같은 AI 코딩 에이전트에게 클라우드·저장소 작업을 맡기는 개발자 (이 프로젝트에서는 개발자 본인) |
| **문제** | 에이전트의 실수 한 번이 **계정·저장소 삭제, 요금 폭탄, API 키 유출**로 이어질 수 있다. 저장소를 공개하면 키·개인정보·저작물이 전 세계에 노출될 위험도 생긴다 |
| **원인** | "조심해 달라"는 프롬프트는 **지켜진다는 보장이 없다**(모델이 어길 수 있음). 정규식 같은 단순 규칙은 우회되거나 정상 작업을 막는다 |
| **해결책** | 부탁이 아니라 **코드로 강제**: 도구 실행 전에 차단하는 Hooks(fail-closed), 사용자 승인 단계가 있는 Skills, 하루 호출 상한, 공개 필드 화이트리스트, 최소 권한 워크플로. 독립 검토로 우회를 찾고 고친 과정을 기록으로 남김 ([안전 체계](#안전-체계-ai-에이전트를-안전하게-쓰기)) |

> **참고:** 위 "원인"은 기획 단계(`PRD_ver3.md` 1장)의 판단이며 구직자 인터뷰나 사용자 조사로 **검증하지는 않았습니다.** 해결책이 실제로 탐색 시간을 줄이는지도 측정하지 않았습니다 (사용자 지표는 비목표, [알려진 한계](#알려진-한계) 참고).

## 사용법 한눈에

**구직자(사용자)**
1. https://bbbj00.github.io/joblens/ 접속
2. 검색창에 회사·직무·기술을 입력하거나, 왼쪽 필터에서 경력(인턴·신입·주니어)·회사·기술을 고른다
3. 목록에서 공고를 누르면 오른쪽(모바일은 다음 화면)에 **3줄 요약**이 나온다
4. 마음에 들면 **원문 보기**로 이동해 조건을 확인하고 지원한다 (AI 요약은 틀릴 수 있다)
5. 새 공고를 메일로 받고 싶다면 저장소를 **Watch → Custom → Issues** 로 설정한다

**개발자(직접 운영)**: [시작하기](#시작하기) — 로컬 실행 → Secret 등록 → Pages 설정 → 파이프라인 실행

## 목차

1. [기획 의도와 풀려는 문제](#기획-의도와-풀려는-문제)
2. [사용법 한눈에](#사용법-한눈에)
3. [무엇을 하나](#무엇을-하나)
4. [동작 구조](#동작-구조)
5. [화면 사용법](#화면-사용법)
6. [시작하기](#시작하기)
7. [설정](#설정)
8. [테스트](#테스트)
9. [안전 체계 (AI 에이전트를 안전하게 쓰기)](#안전-체계-ai-에이전트를-안전하게-쓰기)
10. [요약 품질 평가](#요약-품질-평가)
11. [데이터·보안 원칙](#데이터보안-원칙)
12. [저장소 구조](#저장소-구조)
13. [문서](#문서)
14. [알려진 한계](#알려진-한계)
15. [후속 과제](#후속-과제)
16. [출처와 면책](#출처와-면책)

## 무엇을 하나

| 하는 일 | 방법 |
|---|---|
| 공고 수집 | Greenhouse **공개** 보드 API 만 사용 (`config/boards.txt` 의 보드). 로그인이 필요한 곳은 쓰지 않음 |
| 대상 선별 | 제목에서 신입·인턴급 + 개발/클라우드/AI/데이터 직무만 통과, 시니어 계열 제외 |
| 요약 | Gemini 가 **한국어 3줄**(하는 일 / 필수 자격 / 근무지·조건) + 기술 태그 + 경력 수준을 JSON 으로 생성, 스키마를 검증 |
| 게시 | 정적 사이트(`data/jobs.json` + 브라우저 필터)를 GitHub Pages 로 배포 |
| 알림 | 새로 요약된 공고가 있으면 GitHub Issue 하루 1건 |
| 비용 통제 | 하루 LLM 호출 **50건 상한**, 한도 초과(429)·상한에서는 실행을 멈춤 |

## 동작 구조

```
GitHub Actions (매일 21:00 UTC = 한국 06:00, 또는 수동 실행)
│
├─ test     전체 테스트 — 실패하면 아래 단계가 시작되지 않음 (읽기 전용, 비밀값 없음)
│
├─ collect  1) data 브랜치에서 이전 상태 복원
│           2) Greenhouse 공개 API 수집 → 신입/인턴 필터 → 새 공고 pending
│           3) 최신 공고부터 Gemini 요약 (하루 50건 상한, 호출 단위로 원자적 차감)
│           4) _site/ 생성 (data/jobs.json, index.html, filter.js)
│           5) 새 요약이 있으면 GitHub Issue 게시 → 성공한 뒤에만 notified 표시
│           6) 상태를 data 브랜치에 저장 (실패해도 진행분은 보존)
│
└─ deploy   _site 를 GitHub Pages 에 배포 (collect 가 성공해야 실행)
```

### 공고 상태

| 상태 | 의미 |
|---|---|
| `pending` | 수집됐고 아직 요약 전 (키·모델 오류로 멈춘 경우에도 이 상태로 남아 키를 고치면 이어서 처리) |
| `done` | 요약 완료 — 사이트와 Issue 에 나오는 유일한 상태 |
| `failed` | 재시도 후에도 응답이 스키마를 어기거나, 일시 오류(5xx·네트워크)가 3회 누적 |
| `closed` | 보드를 정상 조회했는데 목록에서 사라진 공고 (조회 실패한 보드의 공고는 닫지 않음) |
| `skipped` | 하루 상한·무료 한도(429)로 요약하지 못한 공고. **다음 실행으로 이월하지 않고** 다시 요약하지 않음 |

> `skipped` 를 단순 삭제하지 않고 기록으로 남기는 이유: 공고가 보드에 계속 있으면 다음 실행에서 "새 공고"로 다시 잡혀 결국 재요약되기 때문입니다.

### 오류 처리

| 상황 | 동작 |
|---|---|
| 보드 하나 조회 실패 | 그 보드만 건너뛰고 나머지 계속 (`0건 응답`과 `조회 실패`를 구분) |
| Gemini 키·모델 오류 (400/401/403/404) | 실행 중단, **배포하지 않음**, 공고는 `pending` 유지 |
| 무료 한도 초과 (429) | 그 실행의 요약을 멈추고 남은 공고를 `skipped`, 시도 횟수에 넣지 않음 |
| 5xx·네트워크 | 최대 3회까지 재시도 |
| 긴 문장 (160자 초과) | 한 번 재시도, 그래도 길면 단어 경계에서 `…` 로 줄임 (문장 중간 절단 방지) |
| mock 요약이 섞임 / 요약된 공고 0건 | 게시를 거부 (파이프라인 종료 코드 2) |

## 화면 사용법

데스크톱은 **필터 · 목록 · 상세** 3단, 모바일은 목록 → 상세 화면입니다 (가로 스크롤 없음).

- **목록:** 한 건당 제목, 회사 · 근무지, 경력 배지, 게시 시점. 같은 회사·제목의 공고는 **한 행으로 묶고** `▸ N곳`을 눌러 근무지별로 펼칩니다. 1년 이상 지난 공고는 흐리게 + "오래된 공고" 표시.
- **상세:** 요약 3줄, 기술·분야, 근무지별 원문 링크. 묶인 공고는 근무지를 고르면 그 공고의 요약으로 바뀝니다.
- **검색:** **단어 시작 일치**입니다. `c` 는 Cloud·C++·California 처럼 c 로 시작하는 단어만 찾고 `Databricks` 의 가운데 c 는 찾지 않습니다. 제목·회사·근무지·태그는 1글자부터, **요약은 2글자부터**. 띄어쓰기로 나눈 단어는 모두 일치해야 합니다(`stripe python`). 일치한 부분이 강조되고, 화면에 보이지 않는 곳(숨은 근무지·태그·요약)에서 걸리면 그 근거가 한 줄로 표시됩니다.
- **필터:** 경력(인턴·신입·주니어), 회사, 기술(언어 / 직무 / 분야 / 학력 아코디언 — 여러 개를 열어 둘 수 있고 상태가 유지됨). 회사·경력과 겹치는 태그는 칩에서 제외하고 `software_engineer` 같은 변형은 합칩니다.
- **즐겨찾기 ★:** 회사·기술 항목 옆의 별을 누르면 그 목록 맨 위로 올라옵니다. 이 브라우저의 저장소에만 저장되며 기기 간 동기화는 없습니다.
- 외부 라이브러리 없이 순수 HTML/JS, 라이트·다크 자동, 모든 외부 텍스트는 `textContent` 로만 그립니다.

## 시작하기

필요한 것: **Python 3.13 또는 3.14** (CI 에서 두 버전으로 시험했고, 다른 버전은 시험하지 않았습니다). 외부 패키지는 없습니다 (표준 라이브러리만 사용, AWS 보조 경로의 Lambda 만 런타임 내장 `boto3`). 테스트 일부는 `node` 가 있으면 추가로 실행됩니다.

### 1) 로컬에서 먼저 보기 (키 없이)

```powershell
git clone https://github.com/bbbj00/joblens.git
cd joblens
python scripts/local.py collect stripe databricks --provider mock --limit 30   # 수집 + 개발용 요약
python scripts/local.py serve                                                  # http://127.0.0.1:8000
```

`mock` 은 본문 첫 문장을 뽑는 **개발용 요약기**(LLM 이 아님)입니다. 화면에는 "샘플" 로 표시되고 게시용 파이프라인은 mock 을 거부합니다. 품질 평가에도 쓰지 않습니다.

실제 요약을 보려면 Google AI Studio 에서 Gemini 무료 키를 발급받아 **이 터미널의 환경변수로만** 설정합니다 (파일·명령줄·채팅에 키를 쓰지 마세요):

```powershell
$env:GEMINI_API_KEY = Read-Host "Gemini 키"
python scripts/local.py collect stripe --provider gemini --limit 5
python scripts/local.py status
```

`--limit` 는 그날의 전체 호출 상한입니다 (이미 호출했다면 그만큼 뺀 만큼만 요약).

### 2) 내 저장소에 배포하기 (GitHub Pages + Actions)

1. **공개** 저장소를 만들고 이 코드를 push 합니다 (공개 저장소여야 Actions·Pages 가 무료).
2. 키를 저장소 Secret 으로 등록합니다. 값은 프롬프트에 입력하세요 (명령줄에 쓰면 기록에 남습니다):
   ```powershell
   gh secret set GEMINI_API_KEY
   ```
3. 저장소 **Settings → Pages → Source** 를 **GitHub Actions** 로 설정합니다.
4. **Actions → pipeline → Run workflow** (또는 `gh workflow run pipeline.yml`).
5. 첫 실행 뒤 `https://<사용자>.github.io/<저장소>/` 에서 확인합니다.

실제 요약이 하나도 없거나 키가 틀리면 **의도적으로 배포가 실패**합니다 (샘플이 게시되는 것을 막기 위해). 자세한 순서와 운영 팁: [docs/deploy-pages.md](docs/deploy-pages.md).

메일로 받고 싶다면 저장소를 **Watch → Custom → Issues** 로 설정하세요 (계정의 이메일 알림도 켜져 있어야 합니다).

### 3) 파이프라인을 로컬에서 미리 보기

```powershell
$env:LLM_PROVIDER = "mock"; $env:ALLOW_MOCK = "true"     # 로컬 미리보기 전용 — 게시 불가
python scripts/pipeline.py run --state data/pipeline-state.json
python -m http.server 8080 --directory _site             # http://127.0.0.1:8080
```

## 설정

### 수집 대상: `config/boards.txt`

한 줄에 Greenhouse 보드 이름 하나 (`https://boards.greenhouse.io/<이름>` 의 `<이름>`), `#` 은 주석. 현재 `stripe`, `databricks` 두 곳입니다. 회사를 늘리면 새 공고가 하루 상한(50건)보다 많아질 수 있고, 그 경우 오래된 공고는 `skipped` 가 됩니다.

### 파이프라인 환경변수 (`scripts/pipeline.py`)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `GEMINI_API_KEY` | (Secret) | Gemini 키. Actions 에서는 요약 단계에만 주입 |
| `GEMINI_MODEL` | `gemini-flash-lite-latest` (별칭) | 워크플로에서 `gemini-3.5-flash-lite` 로 **고정**합니다. 별칭은 가리키는 모델이 바뀔 수 있어 시점 간 품질 비교가 안 됩니다 |
| `LLM_PROVIDER` | `gemini` | `gemini` / `anthropic` / `bedrock` / `mock` |
| `DAILY_LLM_CAP` | `50` | 하루 LLM 호출 상한 |
| `ALLOW_MOCK` | (없음) | `true` 면 mock 허용 — **로컬 미리보기 전용**, 워크플로에는 절대 설정하지 않음 |

종료 코드: `0` 정상 · `2` 설정 오류(mock 거부·게시할 공고 없음 등) · `3` 요약 중단(키·모델 오류). 2·3 이면 배포하지 않습니다.

### LLM 제공자

기본은 Gemini 무료 API 입니다. Anthropic·Bedrock 클라이언트도 같은 인터페이스(`LLMClient`)로 남아 있지만, 이 저장소의 배포·평가는 Gemini 로만 했습니다.

## 테스트

```powershell
python -m unittest discover -s tests -p "test_*.py"     # 292건 (2026-12-13 기준)
```

| 영역 | 파일 | 확인하는 것 |
|---|---|---|
| 수집·요약 | `test_pipeline`, `test_stage2`, `test_skip_policy`, `test_ratelimit`, `test_truncation`, `test_prompt_versions` | 중복 방지, 상한·이월 아닌 건너뜀, 429, 문장 절단, 프롬프트 버전(v1 은 해시로 고정) |
| 클라이언트 | `test_gemini` | 응답 파싱, 키가 URL 에 없음, 오류 분류, 키 마스킹 |
| 사이트 생성 | `test_static_site`, `test_workflows` | mock 게시 거부, 본문 미포함, 워크플로 권한·액션 SHA 고정·주입 방지 |
| 화면 로직 | `test_web_logic` (node) | 단어 시작 검색, 필터, 태그 정규화, 날짜, 묶기, 근거 줄. 핵심 규칙을 일부러 망가뜨려 7곳 모두 테스트가 잡는지 확인 |
| 안전 체계 | `test_hooks`, `test_hook_hardening`, `test_hook_demo`, `test_skills`, `test_review_regressions` | 훅 차단·우회·오탐, Skill 구조·드리프트 |
| 평가 도구 | `test_evaluation`, `test_eval_filters` | mock 제외, 표본 재현, 채점 값 검증 |

CI(`ci.yml`)는 push·PR 마다 Python 3.13·3.14 로, 파이프라인(`pipeline.yml`)은 매 실행 앞에 **같은 테스트를 게이트로** 돌립니다.

## 안전 체계 (AI 에이전트를 안전하게 쓰기)

Claude Code 가 클라우드·저장소 작업을 하다 실수해도 피해가 나지 않도록 **프롬프트의 부탁이 아니라 코드로** 강제합니다 (`.claude/`, 저장소에 포함되어 clone 만으로 같은 규칙이 적용).

### Hooks (7종)

| 훅 | 이벤트 | 하는 일 |
|---|---|---|
| `guard_aws` | PreToolUse (Bash·PowerShell) | 위험 AWS 명령 차단, 모든 `aws`/`sam` 호출에 허용된 `--profile` 강제 |
| `guard_bash` | PreToolUse | `rm -r`, 강제 push, `curl \| sh`, **`gh` 위험 명령**(저장소·릴리스·Secret 삭제, Secret 값을 명령줄에 지정, 토큰 출력) 차단 |
| `guard_secrets` | PreToolUse (Write·Edit·Bash) | 파일·명령에 API 키(AWS·Anthropic·Google·GitHub)·실제 계정 ID 기록 차단 |
| `check_user_prompt` | UserPromptSubmit | 프롬프트에 붙여 넣은 비밀값 차단 |
| `require_green_tests` | Stop | 테스트가 실패하면 작업을 끝내지 못하게 함 (무한 루프 방지 포함) |
| `format_and_log` | PostToolUse | 자동 포맷 + 비밀값을 마스킹한 감사 로그 |
| `inject_status` | UserPromptSubmit | 프로젝트 상태·예산 메모를 매 프롬프트에 주입 |

- 보안 가드는 **fail-closed**(자체 오류·python 없음·비정상 종료 시 차단)입니다. `UserPromptSubmit` 만 의도적으로 fail-open — exit 2 가 사용자의 프롬프트를 지우기 때문입니다.
- 정규식 덧대기 대신 **공용 셸 파서**(따옴표·이스케이프·줄잇기·주석·래퍼 `sudo`/`timeout`·`VAR=` 를 분해)로 판단해 우회와 오탐을 줄였습니다.
- **시연:** `python scripts/hook_demo.py --real-off` — 알려진 위험 패턴 **10건이 모두 차단**되고 정상 작업 6건은 막히지 않았습니다. OFF 쪽은 위험한 AWS·`gh` 명령을 **실행하지 않는 시뮬레이션**이며, 재귀 삭제와 강제 push 만 임시 폴더·로컬 저장소에서 실제로 재현했습니다 ([결과](docs/evidence/hooks-onoff-2026-12-12.md)).

### Skills (6종, 배포·복구는 직접 호출만)

| Skill | 용도 |
|---|---|
| `/deploy`, `/rollback` | GitHub Pages 배포·복구 (사전 점검 → 사용자 승인 → 실행 → 검증, 강제 push 금지) |
| `/deploy-aws`, `/rollback-aws` | AWS(SAM) 보조 경로. 모든 명령에 `--profile` 필수 |
| `/draft-release-notes` | 변경 내용을 한국어 릴리스 노트 초안으로 (커밋하지 않음) |
| `/eval-summaries` | 실제 요약 표본 추출 → **사람이 채점** → 리포트 (mock 제외, LLM 이 대신 채점하지 않음) |

### 검토 기록

gstack(`/office-hours`, `/qa`, `/review`) 결과와, 지적 사항마다 **수정/보류/거절과 이유**를 `docs/evidence/` 에 남겼습니다. 예: `/review` 에서 CRITICAL 9건 → 수정 → 독립 재검토에서 **새 우회 8건·오탐 4건**이 다시 나와 셸 파서로 재작성 ([과정](docs/security.md)). 가드는 한 번의 구현이 아니라 *수정 → 독립 검증 → 새 구멍 발견 → 재수정* 의 반복으로 만들었습니다.

### 한계 (정직하게)

정적 규칙은 `eval "$x"`, 변수·명령 치환, 스크립트 파일 경유 같은 방식을 **막지 못합니다**. 훅은 실수를 막는 안전벨트이지 방벽이 아니며, 진짜 방어선은 IAM 최소 권한입니다. 재작성한 가드와 `gh` 규칙은 독립 재검토를 받지 않았습니다. 자세한 내용: [docs/security.md](docs/security.md).

## 요약 품질 평가

요약 품질은 **제가 직접 채점**한 결과만 씁니다 (LLM 이 대신 채점하지 않고 mock 은 평가하지 않음). 채점 기준은 채점 전에 고정했습니다 ([기준표](docs/evaluation/rubric.md)).

| | v1 프롬프트 | v2 프롬프트 |
|---|---|---|
| 모델 | `gemini-flash-lite-latest` (별칭) | `gemini-3.5-flash-lite` (고정) |
| 표본 | 5건 (모두 Stripe) | **16건 전수** (Stripe 14, Databricks 2) |
| 사실 오류 없음 | 3/5 (60%) | 16/16 (100%) |
| 중요한 내용 누락 | 3/5 | 0/16 |
| 태그 적절 | 5/5 | 16/16 |
| 채점 기준표 | 없었음 | 있음 |

**이 숫자를 이렇게 읽으면 안 됩니다:**
- v1 과 v2 는 **모델·기준·표본이 모두 달라** "프롬프트가 60% 를 100% 로 개선했다"고 말할 수 없습니다.
- 표본이 작고(16건) Stripe 에 편중, 채점자 1명, 채점자가 v2 임을 알고 있었음(눈가림 없음).
- 같은 채점에서 **문장이 200자에서 끊긴 건이 6/16** 발견됐고 (원인은 저장 코드의 하드 컷), 이후 수정했습니다. 수정 후 요약은 채점하지 않았습니다.
- 20건 목표에 못 미친 이유는 무료 한도(429)입니다. 현재 형식을 유지하며 개선은 후속 과제입니다.

[v1 리포트](docs/evaluation.md) · [v2 리포트](docs/evaluation-v2.md)

## 데이터·보안 원칙

- **공고 본문을 저장하지도 게시하지도 않습니다.** 상태 파일(`data` 브랜치)과 사이트에는 요약·태그·메타·원문 링크만 있습니다. 대기 중 공고는 다음 실행에서 본문을 다시 가져옵니다.
- **공개 필드 화이트리스트:** 사이트 데이터는 `job_id, company, title, location, url, posted_at, summary, tags, experience_level, llm_provider` 만 내보냅니다.
- **키:** 코드·문서·로그·채팅에 쓰지 않습니다. 저장소 Secret 은 요약 단계에만 주입되며 포크·PR 워크플로에는 노출되지 않습니다 (`pull_request_target` 미사용).
- **Actions 권한:** 최상위 `permissions: {}`, job 별 최소 권한, 모든 액션을 **커밋 SHA 로 고정**, 외부 입력을 셸에 끼워 넣지 않음.
- **무료 티어 주의:** Google 의 무료 티어 입력은 제품 개선에 쓰일 수 있습니다. 그래서 **공개된 채용공고만** 보냅니다. 비공개 데이터를 이 파이프라인에 넣지 마세요.
- **출처 표기:** 요약은 "AI 요약"으로 표시하고 항상 원문 링크를 함께 보여 줍니다.

## 저장소 구조

```
.
├─ src/joblens/          수집·요약·상태·정적 내보내기 코어 (Lambda 와 로컬이 공유)
│  ├─ sources/greenhouse.py   공개 보드 API 어댑터 (보드 단위 오류 격리)
│  ├─ llm/                    gemini · anthropic · bedrock · mock 클라이언트 + factory
│  ├─ collector.py            수집 → 요약 → 상태 갱신, 호출 단위 상한 (CappedClient)
│  ├─ summarizer.py           프롬프트 v1·v2, 스키마 검증, 문장 길이 처리
│  ├─ store.py                InMemory / File(본문 제외 저장) / DynamoDB
│  ├─ static_export.py        공개 데이터 내보내기, mock 게시 거부
│  └─ evaluation.py           평가 표본·채점 검증·리포트
├─ scripts/                pipeline.py(Actions) · local.py(로컬) · eval_summaries.py · hook_demo.py
├─ web/                    index.html(화면) · filter.js(순수 로직, node 테스트)
├─ config/boards.txt       수집 대상 보드
├─ .github/workflows/      ci.yml · pipeline.yml
├─ .claude/                hooks/ · skills/ · settings.json  (안전 체계)
├─ tests/                  unittest (292건)
├─ docs/                   아키텍처·배포·보안·결정·평가·증거
├─ template.yaml           AWS(SAM) 보조 배포 템플릿
├─ LICENSE                 MIT
└─ PRD_ver3.md · PLAN_ver3.md   기획서·일정 (ver1·ver2 는 이력으로 보존)
```

## 문서

| 문서 | 내용 |
|---|---|
| [PRD_ver3.md](PRD_ver3.md) | 기획서: 목표, 요구사항, 성공 지표(실측값), 위험 |
| [PLAN_ver3.md](PLAN_ver3.md) | 일정·체크리스트·현재 상태 |
| [docs/architecture.md](docs/architecture.md) | 아키텍처와 설계 요점 |
| [docs/deploy-pages.md](docs/deploy-pages.md) | GitHub Pages 배포·운영·되돌리기 |
| [docs/decisions/0001-…](docs/decisions/0001-deployment-github-pages-actions.md) | 배포 방식 전환 결정(ADR) |
| [docs/security.md](docs/security.md) | 위협 모델, 훅 검증 이력, 알려진 우회 |
| [docs/skills.md](docs/skills.md) | Skill 설계와 검증 |
| [docs/designs/ui-redesign-2026-12-13.md](docs/designs/ui-redesign-2026-12-13.md) | UI 사례 조사, 규칙, 한계 |
| [docs/local-development.md](docs/local-development.md) | 로컬 개발 |
| [docs/deploy-aws-runbook.md](docs/deploy-aws-runbook.md) | AWS 보조 경로 (최신 코드로 시험하지 않음) |
| `docs/evidence/` | gstack QA·리뷰, 수정 보고, 훅 ON/OFF 시연, 전환 검증 |

## 알려진 한계

**운영·검증**
- 파이프라인은 **수동 실행으로만** 확인했고, 매일 스케줄 실행은 아직 확인하지 못했습니다.
- `test` 가 실패할 때 배포가 막히는 경로는 실제로 시험하지 않았습니다 (성공 경로만 확인).
- **메일 알림:** Watch(Custom → Issues)와 계정 이메일 알림을 설정한 뒤 **메일 알림이 뜨는 것을 사용자가 확인했습니다** (2026-12-13, 사용자 보고). 수신 주소는 계정의 기본 알림 메일이며, 설정 전에는 Issue 가 생성돼도 알림 목록에 나타나지 않았습니다. 어떤 Issue(새 공고 Issue 인지 테스트 댓글인지)로 확인했는지는 기록하지 않았습니다.
- 새 `skipped` 정책은 테스트로만 검증했고 실제 한도 상황에서 작동한 적은 아직 없습니다.
- 공개 저장소는 **60일간 활동이 없으면 스케줄 워크플로가 자동 중지**됩니다.

**데이터·품질**
- 요약 품질 평가는 소규모입니다 (위 [평가](#요약-품질-평가) 참고). 사이트의 요약은 프롬프트 v1(24건)과 v2(14건)가 섞여 있습니다.
- 수집 회사가 2곳이라 편중되어 있습니다. 회사를 늘리면 하루 상한에서 오래된 공고가 `skipped` 됩니다.
- Gemini 무료 한도·모델명은 바뀔 수 있습니다. 429 는 관찰했지만 **분당/일일 한도 종류와 수치는 확인하지 못했습니다.**

**화면**
- 실제 휴대폰, Safari, Firefox 에서는 확인하지 못했습니다 (Chromium 계열 데스크톱·모바일 폭만 확인).
- 검색은 단어 **중간**부터 입력하면 못 찾고, 한글 초성 검색·오타 허용·자동완성은 없습니다.
- 기술 분류는 현재 데이터에 맞춰 만든 **사전**이라 새 기술은 필터 목록에 나오지 않습니다 (검색에는 포함).
- 즐겨찾기는 이 브라우저에만 저장됩니다.

**안전 체계**
- 훅은 정적 분석이라 우회 가능성이 남아 있습니다. 재작성한 가드와 `gh` 규칙은 독립 재검토 전입니다.
- 훅 ON/OFF 대조는 **스크립트 시연**입니다. Claude Code 세션에서 훅을 직접 끄고 같은 명령을 실행해 본 것은 아닙니다.
- AWS 보조 경로(`template.yaml`, `deploy-aws`)는 최신 코드로 시험하지 않았고 유지 대상이 아닙니다.

## 후속 과제

- 스케줄 자동 실행·`test` 실패 시 차단 경로 확인
- 요약 품질 평가 확대: 20건 이상, 여러 회사·직무, 복수 채점자와 눈가림, 절단 수정 후 요약 재채점
- 수집 회사 확대와 한도 정책 재검토 (필요 시 오래된 공고 처리 방식 변경)
- 검색 자동완성, 즐겨찾기만 보기 필터
- 가드레일(훅) 키트를 독립 저장소로 분리, 독립 재검토

## 출처와 면책

- 채용공고 데이터는 각 기업의 **공개 Greenhouse 보드 API** 에서 가져오며 원문 링크를 병기합니다. 원문 본문은 재게시하지 않습니다.
- 요약은 AI 가 만든 **참고용**이며 틀릴 수 있습니다. **지원 전에 반드시 원문에서 조건을 확인하세요.**
- 교재 복사본(`Day7-Hooks.md`, `Day8-Skills.md`)은 저장소에 포함하지 않습니다.
- **라이선스:** 이 저장소의 코드와 문서는 [MIT License](LICENSE) 입니다. 단 수집한 공고의 내용(제목·요약의 원문 등)에 대한 권리는 각 기업에 있고, 위 라이선스는 그 데이터에 적용되지 않습니다.
