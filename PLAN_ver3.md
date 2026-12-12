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
| 실제 Gemini 요약 | 있음. v1 5건 채점 3/5, v2 16건 채점 16/16 (같은 기준 아님, 비교 불가). 사이트는 v1·v2 요약이 섞여 있음 |
| 저장소 | 공개 저장소 `bbbj00/joblens` (main), CI 통과, 파이프라인 수동 실행 성공(테스트 게이트 포함) |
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
| 코드·테스트·문서 | 결과 확인·승인 | 전부 작성 |
| 계정·키·저장소·Secret·Pages 설정 | **직접 수행** (키는 채팅 금지) | 절차와 명령 제공 |
| 커밋·push | 요청할 때만 | 사용자 요청 시 수행 |
| 실제 요약 채점 | **직접 채점** | 표본 파일·기준표·리포트 도구 |

## 3. 체크리스트 (2026-12-12 기준)

### A. 확인·측정
- [x] 👤 배포 방식 확인: 정적 사이트 + Actions 인정 (교수 확인, 사용자 보고)
- [x] 👤 Gemini 키 발급, 로컬 시험 (키는 환경변수로만)
- [x] 👤 v1 요약 5건 채점 (사실 오류 없음 3/5) → `docs/evaluation.md`
- [x] 👤 v2 요약 16건 채점 (사실 오류 없음 16/16, v1 과 비교 불가) → `docs/evaluation-v2.md`. 20건 목표는 무료 한도 때문에 못 채움 — 추후 개선
- [ ] 👤 마감일·제출물 세부 확인 (아직 모름)

### B. 배포
- [x] 👤 공개 저장소 `bbbj00/joblens` 생성, push
- [x] 👤 `GEMINI_API_KEY` Secret 등록(첫 시도에서 키가 Secret 이름으로 들어가 폐기·재발급), Pages Source = GitHub Actions
- [x] 🤖 첫 파이프라인 실행·보정: 키 오류 원인 확인, 오류 사유 로그 추가, 429 대응, 모델 고정, 테스트 게이트 (`docs/evidence/pages-migration-2026-12-12.md`)
- [ ] 👤 휴대폰으로 사이트 접속 확인
- [ ] 스케줄 자동 실행(매일 21:00 UTC) 실제 동작 확인 — 미확인

### C. 품질·증거
- [x] 🤖 훅 ON/OFF 대조 시나리오 10건 시연·기록 (`scripts/hook_demo.py`, `docs/evidence/hooks-onoff-2026-12-12.md`)
- [ ] (선택) Claude Code 세션에서 훅을 직접 끄고 대조 — 전역 gstack 훅 상태 기록·복원이 필요해 하지 않음
- [ ] 🤖 gstack `/review` 를 Pages 전환 이후 변경에 재실행, 수정/보류/거절 기록
- [ ] 🤖 `/qa` 를 배포 URL 대상으로 실행

### D. 마무리·공개
- [x] 🤖 공개 전 점검: 비밀값 패턴 0건, 본문 포함 파일 제외, 증거 스크린샷 삭제 (공고 본문 일부가 보여서)
- [ ] 🤖 README 의 "알려진 한계"를 현재 상태로 갱신
- [ ] 👤 (선택) 개인 AWS 계정에 보조 배포: `/deploy-aws joblens-personal`

## 4. 위험과 대응
| 위험 | 대응 |
|---|---|
| Gemini 무료 한도·모델명 | 실제 값 기록, 오류 분류, 모델명 고정(env). 한도 종류(분당/일일)는 미확인 |
| 요약 품질 표본이 작고 편중됨 | 무료 한도 때문에 현재 형식 유지. 문서에 한계를 적고 추후 개선 과제로 둠. 측정하지 않은 품질은 주장하지 않음 |
| 공개 저장소 민감 정보 | 훅 + 공개 전 점검 + `.gitignore` |
| 60일 무활동으로 스케줄 중지 | 문서화, 수동 enable |

## 5. 미결 사항
- [ ] 마감일·제출물 세부 (배포 방식은 확인됨)
- [ ] 관심 기업 최종 선택 (`config/boards.txt`: 현재 stripe, databricks)
- [ ] AWS 보조 배포 여부와 시점 (필수 아님, 선택)
