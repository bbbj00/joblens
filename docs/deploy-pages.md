# GitHub Pages 배포 가이드 (1순위 배포 방식)

결정 배경은 `docs/decisions/0001-deployment-github-pages-actions.md`. AWS 배포는 보조 대상이다 (`docs/deploy-aws-runbook.md`).

```
매일 21:00 UTC (한국 06:00)
GitHub Actions ─ pipeline.yml ─┬─ collect: data 브랜치에서 상태 복원 → Greenhouse 수집 → Gemini 요약
                                │            → _site 생성 → Issue(일일 요약) → 상태를 data 브랜치에 저장
                                └─ deploy : _site 를 GitHub Pages 에 배포
```

- 저장소는 **공개**여야 무료로 Actions·Pages 를 쓸 수 있다.

## CI / CD 구조

| | 트리거 | 하는 일 |
|---|---|---|
| **CI** `ci.yml` | `main` push, PR | Linux(Python 3.13·3.14)에서 테스트. 비밀값 없음·읽기 전용 |
| **CD** `pipeline.yml` | 매일 21:00 UTC 스케줄, 수동 실행 | `test` 게이트 → `collect`(수집·요약·알림·상태 저장) → `deploy`(Pages) |

- **테스트 게이트:** `pipeline.yml` 의 `test` job 이 실패하면 수집·요약·배포가 시작되지 않는다 (무료 LLM 한도도 쓰지 않는다).
- **push 로는 배포되지 않는다:** 코드·웹을 바꿔도 다음 스케줄이나 수동 실행(`gh workflow run pipeline.yml`)까지 사이트는 그대로다. push 마다 배포하지 않는 이유는 파이프라인이 Gemini 무료 한도와 하루 50건 상한을 쓰기 때문이다. (LLM 호출 없이 사이트만 다시 게시하는 push 트리거는 아직 만들지 않았다.)
- 공고 **본문은 저장·게시하지 않는다.** 사이트와 `data` 브랜치에는 요약·태그·메타·원문 링크만 있다.
- mock 요약은 게시되지 않는다 (파이프라인이 거부). 실제 Gemini 요약이 하나도 없으면 첫 배포도 실패한다.

## 1회성 설정 (사용자가 직접, 약 20분)

키와 저장소 설정은 사용자 계정의 일이다. **키 값은 채팅·파일·명령줄에 쓰지 않는다.**

1. **공개 저장소 만들기** (GitHub 웹에서 New repository → Public). 이 폴더를 연결한다.
   ```
   git remote add origin https://github.com/<사용자>/<저장소>.git
   ```
2. **공개 전 점검:** `git ls-files` 에 `.env`, `data/`, `state/`, `Day7-Hooks.md`, `Day8-Skills.md` 가 없어야 한다 (`.gitignore` 로 제외됨). 커밋은 사용자가 직접 한다.
3. **Gemini 키 발급:** Google AI Studio 에서 API 키를 만든다 (무료 티어). 키는 화면에서만 보고 어디에도 붙여넣지 않는다.
4. **저장소 Secret 등록:** 터미널에서 값을 프롬프트로 입력한다 (명령줄에 값을 쓰지 않는다).
   ```
   gh secret set GEMINI_API_KEY
   ```
5. **Pages 켜기:** 저장소 Settings → Pages → Source 를 **GitHub Actions** 로 설정한다.
6. **Actions 권한:** Settings → Actions → General → Workflow permissions 는 기본(읽기)으로 둔다. 워크플로가 job 단위로 필요한 권한만 요청한다.
7. **첫 실행:** push 후 `/deploy` Skill 을 쓰거나 직접 `gh workflow run pipeline.yml` 을 실행한다.

## 확인할 것

| 확인 | 방법 |
|---|---|
| 사이트 주소 | `https://<사용자>.github.io/<저장소>/` |
| 최신성 | 페이지 상단 "마지막 갱신", 또는 `data/jobs.json` 의 `generated_at` |
| 본문 미게시 | `data/jobs.json` 에 `content` 필드가 없다 |
| 하루 호출 상한 | 실행 로그의 stats 와 `state/store.json` 의 `usage` (하루 50건) |
| 알림 | 저장소 Issues 에 하루 1건 (새 공고가 있을 때만). **메일로 받으려면 저장소를 Watch(All Activity 또는 Custom → Issues)로 설정해야 한다.** 2026-12-12 확인: Issue #1·#2 가 생성됐지만 그 시점의 알림 목록에는 Issue 알림이 없었다(CI 실패 알림만 있음). 구독 상태는 API 권한(`notifications`)이 없어 읽지 못했다(처음 "Watch 안 함"으로 본 것은 권한 거부를 구독 없음으로 오해한 것). 이후 사용자가 Watch(Custom → Issues)와 계정 이메일 알림을 설정했지만, **메일 도착은 아직 확인하지 못했다** |

## 운영 시 알아둘 것 (실제로 겪을 수 있는 것)

| 사항 | 대응 |
|---|---|
| **60일 비활성 시 스케줄 자동 중지** (공개 저장소) | 활동(커밋·수동 실행)이 있으면 유지된다. 멈추면 Actions 탭에서 다시 enable |
| Gemini 무료 한도·모델명은 바뀔 수 있다 | 한도는 Google AI Studio 에서 확인. 실제로 본 한도·오류는 `docs/evidence/` 에 기록한다 (추측 수치 금지) |
| 모델 별칭(`gemini-flash-lite-latest`) 오류 (404) | 치명 오류로 분류되어 요약이 중단되고 파이프라인이 실패한다 (사이트는 이전 배포가 유지됨). `pipeline.yml` 의 요약 단계 env 에 `GEMINI_MODEL: <AI Studio 에서 확인한 모델명>` 을 추가한다 |
| 무료 티어 입력은 Google 제품 개선에 쓰일 수 있다 | 공개 채용공고만 보낸다. 비공개 데이터는 보내지 않는다 |
| 같은 날 두 번 실행 | `concurrency` 로 직렬화, 하루 상한은 `state` 의 usage 로 공유 |
| 상태 저장 직전 실패 | 다음 실행에서 같은 Issue 가 한 번 더 올라올 수 있다 (알림 중복은 허용, 누락은 안 함) |
| 공고가 보드에서 사라짐 | `closed` 로 표시되어 사이트에서 빠진다. 보드 조회에 실패한 날은 닫지 않는다 |

## 되돌리기

- 코드·사이트 모양: `/rollback <커밋>` (되돌리는 새 커밋을 만들어 재배포). **상태(`data` 브랜치)는 되돌려지지 않는다.**
- 즉시 멈추기: `gh workflow disable pipeline.yml` (사용자가 직접). 다시 켜려면 `gh workflow enable pipeline.yml`.
- Pages 사이트만 내리기·저장소 삭제는 사용자가 GitHub 설정에서 직접 한다 (Claude 는 하지 않는다).
