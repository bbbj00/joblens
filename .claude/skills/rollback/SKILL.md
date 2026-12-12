---
name: rollback
description: GitHub Pages 에 배포된 JobLens 를 이전에 정상이던 커밋 상태로 되돌립니다 (되돌리는 새 커밋을 만들어 다시 배포). 사용자가 /rollback 을 직접 호출할 때만 사용합니다. 인자로 복구할 커밋 또는 태그를 받습니다. AWS 복구는 /rollback-aws 입니다.
disable-model-invocation: true
allowed-tools: Bash(git log *) Bash(git status *) Bash(git rev-parse *) Bash(git diff *) Bash(git remote *) Bash(gh run list*) Bash(gh run view*) Bash(gh run watch*)
---

# Rollback (JobLens → GitHub Pages)

인자: `$ARGUMENTS` (예: `a1b2c3d` — 정상이던 커밋 또는 태그)

"롤백"은 이력을 지우는 것이 아니다. **정상이던 커밋 이후의 변경을 되돌리는 새 커밋(`git revert`)을 만들어 push 하고 파이프라인을 다시 돌리는 것**이다.
**상태(`data` 브랜치)는 되돌려지지 않는다** — 이미 요약된 공고와 `notified` 표시, 하루 호출 수는 그대로 남는다. 코드와 사이트 모양만 이전으로 간다.

## 절차

0. **대상 확인 (중단 조건):** 인자에 복구할 커밋·태그가 없거나 `git rev-parse` 로 확인되지 않으면 **실행하지 말고 묻고 멈춘다.** `origin` 이 없어도 멈춘다.
1. **현재 상태 파악 (읽기만)**
   - `gh run list --workflow pipeline.yml --limit 5` 로 최근 실행의 성공·실패를 본다. 실패 원인이 코드가 아니라 설정(키 만료·한도)이면 **되돌려도 해결되지 않는다** — 이유를 먼저 사용자에게 보여 준다.
   - 급히 멈춰야 하는 상황(잘못된 요약이 계속 게시됨)이면, 사용자에게 `gh workflow disable pipeline.yml` (되돌리기 쉬움, 다시 enable) 을 터미널에서 직접 실행하도록 안내한다.
2. **복구 범위 검증:** `git log --oneline <대상>..HEAD` 로 되돌려질 커밋 목록과 `git diff --stat <대상> HEAD` 를 보여 준다. 비어 있으면 멈춘다. 작업 트리에 커밋되지 않은 변경이 있으면(`git status --short`) 멈추고 먼저 정리하게 한다 (**스스로 stash/checkout/reset 하지 않는다**).
3. **사용자 승인** — AskUserQuestion 으로 묻는다: 현재 → 복구 대상, 되돌려질 커밋 수, 상태는 되돌려지지 않는다는 점. 승인 전에는 아무것도 바꾸지 않는다.
4. **되돌리기:** 승인되면 `git revert --no-commit <대상>..HEAD` 후 테스트(`python -m unittest discover -s tests -p "test_*.py"`)가 통과하면 한 번에 커밋(메시지: `revert: <대상> 상태로 복구`)하고 `git push origin <브랜치>` (일반 push). 충돌하면 `git revert --abort` 로 중단하고 충돌 파일을 사용자에게 보여 준다.
5. **재배포·검증:** `gh workflow run pipeline.yml` → `gh run watch` 로 완료를 확인하고, 사이트의 `data/jobs.json` 에서 `generated_at` 이 갱신되었는지 본다. 실패하면 에러 원문을 보여 주고 멈춘다.
6. **보고:** 복구한 커밋, 되돌린 커밋 수, 새 커밋 해시, 실행 결과. 상태가 그대로라는 점을 한 번 더 알린다.

## 하지 말 것

- 강제 push, `git reset --hard`, `git clean`, 브랜치·태그 삭제 금지. **`data` 브랜치를 수정·삭제하지 않는다.**
- 저장소·릴리스·Secret 삭제 금지 (`gh repo delete` 등은 훅이 막는다).
- **훅이 차단하면 우회하지 말고** 이유를 전하고 멈춘다. 실패하면 임의로 재시도하지 않는다.
- 비밀값을 출력하거나 파일에 쓰지 않는다.
