# Skills (`.claude/skills/`)

반복 절차를 한 마디로 맡기기 위한 프로젝트 Skill 6종 (1순위 배포는 GitHub Pages, AWS 는 `-aws` 접미 Skill). 교재(Day 8) 기준: `description` 은 "무엇을 + 언제", 본문은 후배에게 남기는 업무 매뉴얼, 부작용이 있는 Skill 은 자동 호출을 끈다.

| Skill | 호출 | 하는 일 | 자동 호출 | 허용 도구(`allowed-tools`) |
|---|---|---|---|---|
| `deploy` | `/deploy` | **GitHub Pages**: 테스트·공개 파일 점검 → 사용자 승인 → push → 파이프라인 실행 → 사이트·데이터 검증 | **끔** | 테스트, `git status/log/remote/ls-files`, `gh run list/view/watch`, `gh secret list` (push·실행은 허용하지 않아 매번 승인) |
| `rollback` | `/rollback <커밋>` | `git revert` 로 되돌리는 새 커밋을 만들어 재배포 (이력·`data` 브랜치는 보존) | **끔** | `git log/status/rev-parse/diff/remote`, `gh run list/view/watch` |
| `deploy-aws` | `/deploy-aws joblens-lab` | (보조) 테스트·lint → 승인 → SAM 배포 → 웹 업로드 → 검증 | **끔** | 테스트, `sam validate/build`, `git status` |
| `rollback-aws` | `/rollback-aws joblens-lab <커밋>` | (보조) 이전 정상 커밋을 별도 작업 폴더에서 재배포 | **끔** | `git log/status/rev-parse`, `sam validate/build` |
| `draft-release-notes` | `/draft-release-notes` | git 이력·증거 문서로 한국어 릴리스 노트 초안 (커밋 안 함) | 켬 | `git log/diff/status/tag` (읽기 전용) |
| `eval-summaries` | `/eval-summaries sample 5` | 실제 LLM 요약에서 표본 추출 → **사람이 채점** → 품질 리포트 | 켬 | `scripts/eval_summaries.py`, `scripts/local.py status` |

## 안전 설계
- **저장소·키 보호 (Pages):** `deploy`/`rollback` 은 push 전에 공개될 파일을 점검하고, 강제 push·`data` 브랜치 변경·저장소 삭제를 시키지 않으며, Secret 값은 묻지도 받지도 않는다 (위험한 `gh` 명령은 훅이 이중으로 차단).
- **계정 혼동 방지 (AWS):** `deploy-aws`, `rollback-aws` 는 인자가 `joblens-lab`/`joblens-personal` 이 아니면 아무것도 실행하지 않고, 모든 aws/sam 명령에 `--profile` 을 명시한다 (`guard_aws` 훅이 이중으로 강제). 계정 ID 전체는 출력하지 않는다.
- **삭제 금지:** 스택·버킷·테이블 삭제, IAM 변경, `s3 sync --delete`, `git reset --hard` 를 시키지 않는다. 필요해 보이면 사용자가 직접 하도록 안내한다.
- **훅을 우회하지 않는다:** 훅이 차단하면 이유를 전하고 멈춘다.
- **사용자 확인:** 배포·복구 전에 계정, 파라미터, 영향을 보여 주고 AskUserQuestion 으로 승인받는다.
- **평가의 정직성(`eval-summaries`):** mock 요약은 자동 제외, **채점은 LLM 이 대신하지 않는다**, 5건 미만이면 비율을 주장하지 않는다 (`src/joblens/evaluation.py` 가 강제, 17개 테스트).

## 검증
| 항목 | 방법 | 결과 |
|---|---|---|
| 구조·안전 규칙·드리프트 | `tests/test_skills.py` 14개 (frontmatter 필드·이름, 자동 호출 설정, 허용 도구에 위험 명령 없음, **명령 단위로 `--profile` 존재**, 본문이 가리키는 파일·CLI 옵션이 실제 코드와 일치) | 통과 |
| 테스트가 실제로 실패할 수 있는가 | Skill 복사본에 변이 11개 (`skills-mutation-check-2026-12-12.txt`) | **11/11 포착** |
| 평가 도구 | `tests/test_evaluation.py` 17개 (mock 제외, 재현 가능한 표본, 채점 값 검증, 표본 크기 규칙, CLI 종단) | 통과 |
| 전체 | `python -m unittest discover -s tests` | 전부 통과 (수치는 최신 실행 결과 참고) |

### 검증 과정에서 배운 것
1. **내장 명령과 이름이 충돌했다.** 기획서의 `release-notes` 는 Claude Code 내장 `/release-notes` 와 겹쳐 Skill 로 호출되지 않았다 ("UI 명령"이라는 오류). 구조 테스트로는 못 잡는 결함이라 `draft-release-notes` 로 바꿨다. **Skill 이름은 내장 명령과 겹치지 않게 지어야 한다.**
2. **변이 시험 도구 자체가 틀려 있었다.** 첫 실행에서 10/10 포착으로 나왔지만, 복사본에 `docs/` 를 빼먹어 모든 변이가 무관한 이유로 실패한 것이었다. 변이 전 기준 상태(통과)를 먼저 확인하도록 고친 뒤 9/10 이 되었다.
3. **살아남은 변이가 약한 테스트를 드러냈다.** `--profile` 문자열이 본문에 한 군데라도 있으면 통과하는 테스트였다. 실제 위험은 *배포 명령줄에서* 빠지는 것이므로 명령 단위 검사로 바꿔 11/11 이 되었다.

## 사용 전 확인 (사용자)
- 이 세션처럼 Skill 폴더가 **중간에 새로 생겼다면** `/reload-skills` 를 실행한다. 안 보이면 `/exit` 후 다시 실행. 그다음 `/skills` 로 `draft-release-notes`·`eval-summaries` 가 보이는지 (`deploy` 계열은 직접 호출 전용이라 목록에 안 보일 수 있다) 확인한다.
- **구조는 검증했지만 실제 호출은 아직 해 보지 못했다** (이 세션의 Skill 목록이 갱신되지 않아 호출이 `Unknown skill`). 직접 호출 시험은 새 세션에서 한다.
- `deploy`/`rollback`(Pages)은 GitHub 저장소가 없어, `deploy-aws`/`rollback-aws` 는 AWS 연결이 없어 **한 번도 실행되지 않았다.** 절차는 `docs/deploy-aws-runbook.md` 와 `template.yaml` 에 근거하지만 실제 계정에서의 동작은 미검증이다.
