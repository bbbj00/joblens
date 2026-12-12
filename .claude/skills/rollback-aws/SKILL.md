---
name: rollback-aws
description: 배포된 JobLens 를 이전에 정상이던 커밋 상태로 되돌려 다시 배포합니다. 되돌리기 어려운 부작용이 있어 사용자가 /rollback-aws 를 직접 호출할 때만 사용합니다. 인자로 대상 프로파일(joblens-lab 또는 joblens-personal)과 복구할 커밋 또는 태그를 받습니다.
disable-model-invocation: true
allowed-tools: Bash(git log *) Bash(git status *) Bash(git rev-parse *) Bash(sam validate *) Bash(sam build*)
---

# Rollback AWS (JobLens)

인자: `$ARGUMENTS` (예: `joblens-lab a1b2c3d`)

"롤백"은 스택을 삭제하는 것이 아니다. **이전에 정상이던 커밋의 코드로 같은 스택을 다시 배포**하는 것이다.
데이터(DynamoDB)는 되돌려지지 않는다 — 코드만 이전 상태가 된다.

## 절차

0. **대상 확인 (중단 조건)**
   - 인자에서 프로파일(`joblens-lab`/`joblens-personal`)과 복구할 커밋·태그를 읽는다. **둘 중 하나라도 없으면 실행하지 말고 묻고 멈춘다.**
   - 모든 aws/sam 명령에 `--profile <대상>` 을 명시한다. 계정 ID 전체는 출력하지 않는다.
1. **현재 상태 파악 (읽기만)**
   - `aws cloudformation describe-stacks --stack-name joblens --profile <대상> --region us-east-1` 로 상태와 **현재 파라미터**를 읽는다.
   - 스택이 `ROLLBACK_COMPLETE`/`UPDATE_ROLLBACK_FAILED` 등이면 `describe-stack-events` 로 **첫 실패 이유**를 먼저 사용자에게 보여 준다 (원인을 모른 채 되돌리면 같은 실패가 반복된다).
2. **복구 대상 검증**
   - `git log --oneline -15` 로 대상 커밋이 존재하는지, 무엇이 달라지는지 보여 준다. 대상이 없으면 멈춘다.
   - 현재 작업 트리를 건드리지 않는다: **별도 작업 폴더**(`git worktree add <임시폴더> <커밋>`)에서 작업한다. `git checkout`/`git reset --hard`/`stash` 로 현재 변경을 건드리지 않는다.
3. **사용자 승인** — 계정, 현재 → 복구 대상 커밋, 데이터는 되돌려지지 않는다는 점, 템플릿(스키마)이 달라지는 부분을 보여 주고 AskUserQuestion 으로 확인한다. 승인 전에는 배포하지 않는다.
4. **복구 배포 (임시 작업 폴더에서)**
   - 테스트 통과 확인 → `sam validate --lint` → `sam build`
   - `sam deploy --profile <대상> --region us-east-1 --stack-name joblens --resolve-s3 --capabilities CAPABILITY_IAM --parameter-overrides <1단계에서 읽은 현재 파라미터 그대로>`
   - 웹 정적 파일도 그 커밋의 `web/` 으로 다시 올린다 (`aws s3 sync web s3://<버킷> --exclude "config.example.json" --profile <대상>`, `--delete` 금지). `config.json` 은 현재 `ApiUrl` 로 다시 만든다.
5. **검증:** `<ApiUrl>/health` 와 `<SiteUrl>` 확인. 가능하면 `/jobs?limit=1` 로 데이터가 읽히는지도 본다.
6. **보고:** 복구한 커밋, 이전에 배포돼 있던 커밋(알 수 있다면), 남은 임시 작업 폴더 위치. **임시 작업 폴더는 삭제하지 말고** 위치만 알려 사용자가 직접 정리하게 한다.

## 하지 말 것

- 스택·버킷·테이블을 **삭제하지 않는다** (`delete-stack`, `sam delete`, `s3 rb`, 테이블 삭제 금지). 스택이 깨져서 "삭제 후 재생성"이 필요해 보이면 사용자에게 설명하고 **사용자가 직접** 하도록 안내한다.
- `git reset --hard`, `git clean`, 강제 push, 작업 트리를 덮어쓰는 명령 금지.
- 파라미터를 임의로 바꾸지 않는다 (특히 `NotifyEmail`, `DailyLlmCap`, `LlmProvider`).
- **훅이 차단하면 우회하지 말고** 이유를 전하고 멈춘다. 실패하면 에러 원문을 보여 주고 재시도하지 않는다.
- 비밀값을 출력하거나 파일에 쓰지 않는다.
