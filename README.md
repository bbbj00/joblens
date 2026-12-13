# JobLens

클라우드·AI **신입/인턴 공개 채용공고**(Greenhouse)를 하루 1회 모아, LLM(Gemini 무료 API)이 **한국어 3줄**로 요약하고, 정적 웹페이지(GitHub Pages)와 일일 GitHub Issue 로 알려 주는 서비스입니다.

이 프로젝트의 핵심은 서비스 자체보다 **AI 코딩 에이전트(Claude Code)로 안전하게 개발·배포하는 체계**입니다 — 위험 명령을 막는 Hooks, 반복 절차를 담은 Skills, 기획→검토→QA→리뷰 증거.

> 상태: 배포됨(GitHub Pages + Actions, 파이프라인 수동 실행·CI 성공). **스케줄 자동 실행은 아직 확인하지 않았습니다.** 요약 품질은 사용자가 직접 채점한 결과만 있습니다(v2 16건 16/16, 소규모·Stripe 편중, 아래 한계 참고). 측정하지 않은 수치는 쓰지 않습니다 (`PRD_ver3.md` 의 `[측정값]` 참고).

## 동작

```
Actions(하루 1회) ─▶ Greenhouse 공개 API ─▶ 신입/인턴 필터 ─▶ Gemini 요약(하루 50건 상한)
                                              ├─▶ GitHub Pages (data/jobs.json + 브라우저 필터)
                                              └─▶ GitHub Issue (새 공고 요약)
```

- 공고 **본문은 저장·게시하지 않습니다.** 요약·태그·메타·원문 링크만 공개합니다.
- mock 요약은 게시되지 않고, 요약된 공고가 없거나 키 오류면 배포하지 않습니다.
- 요약은 AI 가 만든 참고용입니다. 지원 전에 원문 링크에서 조건을 확인하세요.

## 빠른 시작

```
python -m unittest discover -s tests -p "test_*.py"             # 테스트
python scripts/local.py collect stripe --provider mock --limit 10   # 로컬 시험 (mock: 개발용, 게시 불가)
python scripts/local.py serve                                     # http://127.0.0.1:8000
python scripts/hook_demo.py --real-off                            # 훅 ON/OFF 대조 시연 10건 (위험 명령은 실행하지 않음)
```

실제 요약은 `--provider gemini` 와 터미널 환경변수 `GEMINI_API_KEY` 가 필요합니다. **키를 코드·채팅·파일에 쓰지 마세요.**
배포 설정은 [docs/deploy-pages.md](docs/deploy-pages.md), 결정 배경은 [ADR 0001](docs/decisions/0001-deployment-github-pages-actions.md).

## 구성

| 경로 | 내용 |
|---|---|
| `src/joblens/` | 수집·요약·상태·정적 내보내기 코어 (AWS Lambda 와 공유) |
| `scripts/` | `pipeline.py`(Actions 용), `local.py`(로컬), `eval_summaries.py`(품질 평가), `hook_demo.py`(훅 ON/OFF 시연) |
| `web/` | 단일 HTML + `filter.js` (정적 모드 / API 모드) |
| `.github/workflows/` | `ci.yml`(테스트), `pipeline.yml`(수집·요약·배포·알림) |
| `.claude/hooks/` | 안전 가드레일 7종 (fail-closed) |
| `.claude/skills/` | `deploy`, `rollback`, `deploy-aws`, `rollback-aws`, `draft-release-notes`, `eval-summaries` |
| `template.yaml` | AWS(SAM) 보조 배포 템플릿 |
| `docs/` | 아키텍처, 배포, 보안, 결정 기록, QA·리뷰 증거 |

## 안전 체계 (요약)

- **Hooks:** 위험 AWS·셸·`gh` 명령 차단, 코드·프롬프트 속 비밀값 차단, 테스트 실패 시 종료 불가. 우회 가능성과 보강은 [docs/security.md](docs/security.md).
- **훅 ON/OFF 시연 (10건):** 알려진 위험 패턴 10건이 실제 훅에서 모두 차단되고, 정상 작업 6건은 막히지 않았습니다. OFF는 위험한 AWS·`gh` 명령을 실행하지 않는 시뮬레이션이며, 재귀 삭제와 강제 push만 임시 폴더·로컬 저장소에서 실제로 재현했습니다. 정적 규칙의 한계(변수·`eval` 우회)와 `gh` 규칙의 미검토 상태는 문서에 적었습니다. [docs/evidence/hooks-onoff-2026-12-12.md](docs/evidence/hooks-onoff-2026-12-12.md)
- **Skills:** 배포·복구는 사용자가 직접 호출할 때만, 승인 단계를 거칩니다. [docs/skills.md](docs/skills.md).
- **리뷰 증거:** gstack `/qa`·`/review` 결과와 수정/보류/거절 기록은 `docs/evidence/`.

## 알려진 한계

- **요약 품질 평가는 소규모입니다.** 16건(Stripe 14건 편중), 채점자 1명, 눈가림 없음, v1(5건, 다른 모델·기준 없음)과 직접 비교 불가. Gemini 무료 한도(429) 때문에 표본을 늘리기 어려워 현재 형식을 유지하며, 개선은 후속 과제입니다 (`docs/evaluation-v2.md`).
- Gemini 무료 티어의 한도·모델명은 바뀔 수 있습니다. 429 가 관찰됐지만 분당/일일 한도 종류와 한도 수치는 아직 확인하지 못했습니다.
- 사이트의 요약은 프롬프트 v1·v2 가 섞여 있습니다.
- **Issue 의 메일 알림은 확인하지 못했습니다.** Issue 는 생성되지만(#1, #2) 그 시점에 GitHub 알림 목록에는 Issue 알림이 없었습니다(CI 실패 알림만 있음). 메일을 받으려면 저장소 Watch(Custom → Issues) 설정이 필요하며, 설정한 뒤에도 실제로 메일이 도착하는지는 아직 확인하지 못했습니다 (`docs/deploy-pages.md`).
- **한도(하루 50건·무료 429)로 요약하지 못한 공고는 다음 실행으로 이월하지 않고 건너뜁니다(`skipped`).** 새 공고가 하루 한도보다 많으면 오래된 공고는 사이트에 나오지 않습니다.
- 무료 티어 입력은 Google 제품 개선에 쓰일 수 있어 공개 채용공고만 보냅니다.
- 공개 저장소는 60일간 활동이 없으면 스케줄 워크플로가 자동 중지됩니다.
- 파이프라인은 수동 실행으로만 확인했고 매일 스케줄 실행은 아직 확인하지 못했습니다.
- 훅 ON/OFF 대조는 스크립트 시연입니다. Claude Code 세션에서 훅을 직접 끄고 같은 명령을 실행한 대조는 하지 않았습니다.
- 이 저장소에서 `test` 가 실패할 때 배포가 막히는 경로는 실제로 시험하지 않았습니다 (성공 경로만 확인).

## 라이선스·출처

채용공고 데이터는 각 기업의 공개 Greenhouse 보드 API 에서 가져오며 원문 링크를 병기합니다. 교재 복사본(`Day7-Hooks.md`, `Day8-Skills.md`)은 저장소에 포함하지 않습니다.
