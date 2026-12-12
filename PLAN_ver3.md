# JobLens 실행 계획 ver3 (GitHub Pages + Actions)

> 개인 프로젝트 / 사용자 투입 하루 2시간 / 나머지는 Claude 가 수행
> **ver3:** 배포를 GitHub Pages + Actions 로 전환 (`docs/decisions/0001-deployment-github-pages-actions.md`). `PLAN.md`, `PLAN_ver2.md` 는 보존. 관련 문서: `PRD_ver3.md`

## 0. 현재 상태 (2026-12-12 기준)

| 항목 | 상태 |
|---|---|
| 코어 코드 (수집·요약·상태·정적 내보내기·파이프라인 스크립트·웹) | 완료, 로컬 테스트 통과 |
| Hooks 7종 (fail-closed, `gh` 규칙·Google/GitHub 키 패턴 추가) | 완료, 우회·오탐 보강 완료 |
| Skills | `deploy`·`rollback`(Pages), `deploy-aws`·`rollback-aws`, `draft-release-notes`, `eval-summaries` — **한 번도 실제 실행하지 않음** |
| Actions 워크플로 (`ci.yml`, `pipeline.yml`) | **2026-12-12 첫 실행 성공** (사이트 https://bbbj00.github.io/joblens/ , Issue #1, `data` 브랜치). 스케줄 자동 실행은 미확인 |
| 실제 Gemini 요약 | 있음. 5건 채점 결과 사실 오류 없음 3/5(60%) — 목표(90%) 미달. 429 한도 초과 대응(F13) 구현, **푸시 전** |
| 저장소 | 공개 저장소 `bbbj00/joblens` (main). 로컬에 커밋 안 된 변경 있음 (429 대응, PRD 지표) |
| AWS | 연결 안 됨 (보조 경로, 선택) |

## 1. 확정 사항 (ADR 0001)

| 영역 | 결정 |
|---|---|
| 배포 | GitHub Pages(Actions 배포) + Actions 하루 1회. AWS 는 보조 |
| 저장소 | 공개. `Day7-Hooks.md`, `Day8-Skills.md` 제외 |
| 데이터 | 본문 비저장, 상태는 `data` 브랜치(JSON), 사라진 공고는 `closed` |
| LLM | Gemini 무료 API(Secret `GEMINI_API_KEY`), 하루 50건, mock 게시 거부 |
| 알림 | GitHub Issue 하루 1건 |
| 문서 | ver3 신규, 이전 버전 보존 |

## 2. 역할 분담

| 구분 | 사용자 | Claude |
|---|---|---|
| 코드·테스트·문서·슬라이드 | 결과 확인·승인 | 전부 작성 |
| 계정·키·저장소·Secret·Pages 설정 | **직접 수행** (키는 채팅 금지) | 절차와 명령 제공 |
| 커밋·push | 요청할 때만 | 사용자 요청 시 수행 |
| 실제 요약 채점 | **직접 채점** (약 30분) | 표본 파일·리포트 도구 |
| 교수 확인 | 질문 전달 | 질문 초안 |

## 3. 남은 일 체크리스트

### A. 즉시 (사용자, 약 1시간)
- [x] 👤 **배포 방식 확인 완료:** 정적 사이트 + Actions 인정 (교수 확인, 사용자 보고)
- [ ] 👤 마감일·발표 형식·제출물 세부 확인 (아직 모름)
- [ ] 👤 Google AI Studio 에서 Gemini 키 발급 (화면에서만 확인, 채팅에 붙여넣지 않음)
- [ ] 👤 로컬 5건 시험: 터미널에서 키를 환경변수로 설정 → `python scripts/local.py collect stripe --provider gemini --limit 5`
- [ ] 👤 `/eval-summaries sample 5` → CSV 채점 (약 30분) → `report`
- [ ] 👤 한도·오류 관찰을 `docs/evidence/` 에 기록하도록 Claude 에게 전달 (추측 수치 금지)

### B. 배포 (사용자 + Claude, 약 30분)
- [ ] 👤 공개 저장소 생성, `git remote add origin`, 커밋·push (`docs/deploy-pages.md` 1~2단계)
- [ ] 👤 `gh secret set GEMINI_API_KEY` (프롬프트로 입력), Pages Source = GitHub Actions
- [ ] 👤🤖 `/deploy` 로 사전 점검 → 승인 → 파이프라인 실행 → 사이트 확인
- [ ] 🤖 첫 실행 결과로 워크플로 보정 (SHA 고정 액션·권한·`gh` 동작은 실제 실행 전까지 미검증)
- [ ] 👤 휴대폰으로 사이트 접속 확인

### C. 품질·증거 (Claude 중심)
- [ ] 🤖 gstack `/review` 를 이번 변경(Pages 전환)에 재실행, 수정/보류/거절 기록
- [ ] 🤖 `/qa` 를 정적 사이트(로컬 `_site` → 배포 URL)로 실행
- [ ] 🤖 훅 ON/OFF 대조 시나리오 정리 (`gh repo delete`, `gh secret set --body`, 키 패턴 포함), 전역 훅 상태 기록·복원
- [ ] 👤 대조 화면 녹화 (대본은 Claude)

### D. 발표·공개 (Claude 중심)
- [ ] 🤖 README, 발표 자료(10분 + 데모 3분), 예상 Q&A, `PRD_ver3` 의 `[측정값]` 채우기
- [ ] 🤖 공개 전 점검: 키·계정 ID·개인정보·교재 복사본이 `git ls-files` 에 없는지
- [ ] 👤 리허설 2회 → 피드백 → 🤖 반영
- [ ] 👤 (선택) 개인 AWS 계정에 보조 배포: `/deploy-aws joblens-personal`

## 4. 발표 구성 (10분 + 데모 3분)
1. 문제: 공고 정리의 번거로움 + AI 개발의 위험 (1분)
2. 서비스와 라이브 데모 — 공개 URL, 필터, 요약, Issue 알림 (3분)
3. 아키텍처와 설계 결정: 왜 Pages+Actions 인가, 무료 한도와 한계 (1.5분)
4. **Hooks:** 차단 사례, ON/OFF 대조, 우회와 보강, 공개 저장소 위험 (2분)
5. **gstack·Skills:** 기획→검토→QA→리뷰→배포, 지적 사항 처리 (1.5분)
6. 품질 평가 결과(측정값)와 한계 (0.5분)
7. 향후 발전 — AWS 보조 배포 (0.5분)

## 5. 위험과 대응
| 위험 | 대응 |
|---|---|
| Actions 미실행 상태의 숨은 오류 | 첫 실행을 최우선(B). 실패 시 로그 원문으로 보정 |
| Gemini 무료 한도·모델명 | 실제 값 기록, 오류 분류, 모델명 env |
| 평가 기준이 AWS 를 요구 | **해소**: 정적 사이트 + Actions 인정 확인됨. `deploy-aws` 는 선택 |
| 요약 품질 미측정으로 발표 | 실제 5건 이상 채점 전에는 품질 수치 주장 금지 |
| 공개 저장소 민감 정보 | 훅 + 공개 전 점검 + `.gitignore` |
| 60일 무활동으로 스케줄 중지 | 문서화, 수동 enable |
| 일정 초과 | P0(A·B)를 먼저, 나머지는 후속 과제로 문서화 |

## 6. 미결 사항
- [ ] 마감일·발표 형식·제출물 세부 (배포 방식은 확인됨)
- [ ] Gemini 키와 실제 요약 품질
- [ ] 관심 기업 최종 선택 (`config/boards.txt`)
- [ ] AWS 보조 배포 여부와 시점 (필수 아님, 포트폴리오용 선택)
