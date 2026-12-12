---
name: deploy
description: JobLens 를 GitHub Pages 에 배포합니다 (GitHub Actions 파이프라인 실행 후 사이트 URL 확인). 공개 저장소에 코드가 올라가는 되돌리기 어려운 작업이라 사용자가 /deploy 를 직접 호출할 때만 사용합니다. AWS 배포는 /deploy-aws 입니다.
disable-model-invocation: true
allowed-tools: Bash(python -m unittest *) Bash(git status *) Bash(git log *) Bash(git remote *) Bash(git ls-files *) Bash(gh run list*) Bash(gh run view*) Bash(gh run watch*) Bash(gh secret list*)
---

# Deploy (JobLens → GitHub Pages)

인자: `$ARGUMENTS` (선택: 확인할 브랜치. 기본 `main`)

배포 방식은 `docs/decisions/0001-deployment-github-pages-actions.md` 를 따른다. 설정 방법·문제 해결은 `docs/deploy-pages.md`.
**저장소는 공개다. push 한 모든 내용이 전 세계에 보인다 — 0~1단계를 건너뛰지 않는다.**

## 절차

0. **전제 확인 (중단 조건)**
   - `git remote -v` 에 `origin` 이 없으면 **아무것도 하지 말고** 멈춘다. 저장소 생성은 사용자가 직접 한다 (`docs/deploy-pages.md` 1단계를 안내).
   - `gh secret list` 에 `GEMINI_API_KEY` **이름**이 없으면 멈추고 등록 방법만 안내한다 (`gh secret set GEMINI_API_KEY` 를 사용자가 터미널에서 프롬프트로 입력). **키 값은 묻지도, 받지도, 출력하지도 않는다.**
1. **사전 점검 (하나라도 실패하면 배포하지 않는다)**
   - `python -m unittest discover -s tests -p "test_*.py"` 가 모두 통과하는가
   - `git status --short` 로 **커밋되지 않은 변경**과 `git log origin/main..HEAD --oneline` 으로 **push 되지 않은 커밋**을 사용자에게 보여 준다. Pages 는 원격 저장소의 코드로 배포되므로, 커밋·push 되지 않은 변경은 배포되지 않는다. 커밋은 **사용자가 요청할 때만** 만든다.
   - 공개될 파일 점검: `git ls-files` 에 `.env`, `data/`, `state/`, 교재 복사본(`Day7-Hooks.md`, `Day8-Skills.md`), 개인 정보가 **없는지** 본다. 있으면 멈추고 알린다.
2. **사용자 승인** — AskUserQuestion 으로 묻는다. 승인 전에는 push·실행하지 않는다.
   - 보여 줄 것: 대상 저장소(`origin` URL), 올라갈 커밋 목록, **"이 저장소는 공개입니다"**, 하루 LLM 상한(50건), 요약은 Gemini 무료 API (무료 티어 입력은 제품 개선에 쓰일 수 있음), mock 요약은 게시되지 않음
3. **반영:** 사용자가 승인하면 `git push origin <브랜치>` (일반 push 만). 이미 원격과 같으면 건너뛴다.
4. **파이프라인 실행:** `gh workflow run pipeline.yml` 후 `gh run list --workflow pipeline.yml --limit 1` 로 실행 ID 를 얻고 `gh run watch <id>` 로 끝날 때까지 본다.
   - 실패하면 `gh run view <id> --log-failed` 의 **에러 원문**을 보여 주고 멈춘다. 임의로 재시도하지 않는다.
   - 종료 코드별 의미: 2 = 설정 오류(키 없음·mock 거부·게시할 공고 없음), 3 = 요약 중단(키·모델 오류). 어느 쪽이든 사이트는 배포되지 않는다.
5. **검증:** Pages 주소(`docs/deploy-pages.md` 의 `https://<사용자>.github.io/<저장소>/`)에서
   - 페이지가 200 이고 `data/jobs.json` 의 `generated_at` 이 방금 시각이며 `count` 가 0 보다 크고 `mock` 이 `false` 인지 확인한다.
   - 본문 필드(`content`)가 JSON 에 **없는지** 확인한다 (공개 필드만 나가야 한다).
6. **보고:** 사이트 URL, 실행 ID, 공고 수, 사용한 모델, 오늘 LLM 호출 수, 다음 단계(첫 요약 5건 채점은 `/eval-summaries`). 무료 티어 한도에 부딪혔다면 **실제로 본 값**을 기록해 두도록 안내한다.

## 하지 말 것

- 강제 push, `git reset --hard`, 브랜치·태그·릴리스 삭제 금지. **`data` 브랜치(상태 저장소)를 건드리지 않는다.**
- `gh repo delete`/`archive`, Secret 삭제, `gh secret set --body` (값을 명령줄에 쓰는 것) 금지. 훅이 막는다.
- `ALLOW_MOCK` 를 워크플로나 Secret 에 설정하지 않는다. mock 요약을 게시하지 않는다.
- **훅이 명령을 차단하면 우회하지 말고** 이유를 사용자에게 그대로 전하고 멈춘다 (명령을 쪼개거나 변형하는 시도 금지).
- 비밀값(API 키, 토큰)을 출력하거나 파일에 쓰지 않는다. 요약 품질·한도에 대해 **측정하지 않은 수치를 말하지 않는다.**
