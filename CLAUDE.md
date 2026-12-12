# JobLens — 프로젝트 규칙

서버리스 AI 채용공고 요약 알리미. 기획은 `PRD_ver3.md`, 일정은 `PLAN_ver3.md`가 기준이다 (배포 결정: `docs/decisions/0001-deployment-github-pages-actions.md`).
1순위 배포는 **GitHub Pages + GitHub Actions**(공개 저장소), AWS(SAM)는 보조 대상이다.

## 구조
- `src/joblens/` 수집·요약 코어 (Lambda와 로컬이 공유), `tests/` unittest, `scripts/` 로컬 실행
- `.github/workflows/` Actions(`ci.yml` 테스트, `pipeline.yml` 수집·요약·배포·알림), `config/boards.txt` 수집 대상 보드
- `.claude/hooks/` 안전 가드레일(Python), `.claude/skills/` 운영 절차
- 외부 의존성 최소화: Lambda 코드는 표준 라이브러리 + 런타임 내장 boto3만 사용

## 명령
- 테스트: `python -m unittest discover -s tests -p "test_*.py"` (Stop 훅이 같은 명령을 실행)
- 로컬 샘플: `python scripts/local.py collect <보드> --provider mock --limit 5` (실제 요약은 `--provider gemini`, 키 `GEMINI_API_KEY` 는 터미널 환경변수로만)
- 파이프라인(Actions 와 같은 코드): `python scripts/pipeline.py run` (mock 은 거부, 로컬 미리보기만 `ALLOW_MOCK=true`)

## 반드시 지킬 것
- 비밀값(API 키, AWS 키, 실제 계정 ID)을 코드·문서·로그·채팅에 쓰지 않는다. 시크릿은 GitHub Actions Secret(`GEMINI_API_KEY`), AWS 보조 경로는 SSM Parameter Store. `gh secret set` 의 값은 명령줄에 쓰지 않는다.
- 파괴적·고비용 AWS 작업(삭제, 퍼블릭 개방, 대형 리소스)은 하지 않는다. 필요하면 사용자가 터미널에서 직접 실행하도록 안내한다.
- **저장소는 공개다.** 공고 **본문을 저장·게시하지 않는다** (요약·메타·원문 링크만). mock 요약은 게시하지 않는다. 교재 복사본(`Day7-Hooks.md`, `Day8-Skills.md`)은 커밋하지 않는다. 저장소·릴리스·Secret 삭제 같은 `gh` 작업은 사용자가 직접 한다. 커밋·push 는 사용자가 요청할 때만.
- 수집은 공개 API만 사용한다. 로그인이 필요하거나 약관이 금지하는 곳은 쓰지 않는다.
- LLM 호출은 하루 50건 상한을 지킨다. 새 호출 경로를 만들면 상한 계산에 포함한다.
- 측정하지 않은 수치는 문서·발표에 쓰지 않는다 (`[측정값]` 빈칸 유지).

## AWS 계정 규칙 (보조 배포 대상)
- 계정은 둘이다: `joblens-lab`(기업 실습 계정, 개발·Bedrock), `joblens-personal`(개인, 최종 포트폴리오 데모).
- 모든 `aws`/`sam` 계정 접근 명령에 `--profile joblens-lab|joblens-personal` 을 명시한다 (`guard_aws` 훅이 강제).
- 기업 계정은 회사 비용이다. 하루 LLM 50건 상한을 지키고, 발표 후 만료·삭제 가능성을 전제로 한다.
- 템플릿에는 계정 ID·리전·키를 넣지 않는다. 같은 `template.yaml` 로 두 계정에 배포한다 (`docs/deploy-aws-runbook.md`).

## 개발 흐름
- gstack: `/office-hours`(기획) → `/plan-eng-review`(검토) → `/qa`(배포 URL) → `/review`(코드).
  지적 사항은 수정/보류/거절과 이유를 `docs/evidence/`에 기록한다.
- 배포는 자체 `deploy`/`rollback` Skill(GitHub Pages, 직접 호출만). AWS 는 `deploy-aws`/`rollback-aws`. `/gstack-ship`은 쓰지 않는다.
- 측정하지 않은 것은 "검증했다"고 쓰지 않는다: Actions 워크플로는 GitHub 에서 실행해 보기 전까지 미검증이다.
- 훅 ON/OFF 대조 실험 시 gstack 전역 훅 상태를 먼저 기록하고, 끝나면 복원한다.
