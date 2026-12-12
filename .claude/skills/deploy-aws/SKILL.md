---
name: deploy-aws
description: JobLens 를 SAM 으로 AWS 에 배포하고 웹페이지까지 올린 뒤 접속 URL 을 알려 줍니다. 배포는 되돌리기 어려운 부작용이 있어 사용자가 /deploy-aws 를 직접 호출할 때만 사용합니다. 인자로 joblens-lab 또는 joblens-personal 을 받습니다.
disable-model-invocation: true
allowed-tools: Bash(python -m unittest *) Bash(sam validate *) Bash(sam build*) Bash(git status *)
---

# Deploy AWS (JobLens → AWS, 보조 배포 대상)

대상 계정 프로파일: `$ARGUMENTS`

이 프로젝트는 계정이 둘이다 (`joblens-lab` = 기업 실습 계정, 비용은 회사 부담 / `joblens-personal` = 개인 계정, 최종 포트폴리오 데모).
**계정을 혼동하면 사고이므로 아래 0단계를 절대 건너뛰지 않는다.** 자세한 배경과 문제 해결은 `docs/deploy-aws-runbook.md` 를 따른다.

## 절차

0. **대상 확인 (중단 조건)**
   - `$ARGUMENTS` 가 `joblens-lab` 또는 `joblens-personal` 이 아니면 **아무것도 실행하지 말고** 사용자에게 어느 계정인지 묻고 멈춘다.
   - 모든 `aws`/`sam` 계정 접근 명령에 `--profile <대상>` 을 명시한다 (`guard_aws` 훅이 없으면 차단한다).
   - `aws sts get-caller-identity --profile <대상>` 로 연결을 확인한다. **계정 ID 전체는 출력하지 않는다** ("연결됨" 또는 실패 사유만 보고). 실패하면 `aws configure` 안내만 하고 멈춘다.
1. **사전 점검 (하나라도 실패하면 배포하지 않는다)**
   - `python -m unittest discover -s tests -p "test_*.py"` 가 모두 통과하는가
   - `sam validate --lint --region us-east-1` 가 통과하는가
   - `git status --short` 로 **커밋되지 않은 변경**을 사용자에게 알린다 (배포본이 어떤 코드인지 추적할 수 없으므로 경고)
2. **빌드:** `sam build`
3. **파라미터 확인 후 사용자 승인** — 아래를 요약해 보여 주고 AskUserQuestion 으로 "이 계정에 배포할까요?" 를 묻는다. 승인 전에는 배포하지 않는다.
   - 계정 별칭, 스택 이름(`joblens`), 리전(`us-east-1`)
   - `LlmProvider` (`bedrock`: 기업 계정 / `anthropic`: 개인 계정), `BedrockModelId`, `GreenhouseBoards`, `DailyLlmCap`(기본 50), `NotifyEmail`(비우면 메일 기능 없음)
   - `anthropic` 이면 SSM 에 키가 저장돼 있어야 한다. **키 값은 묻지도, 출력하지도 않는다.**
4. **배포**
   ```
   sam deploy --profile <대상> --region us-east-1 --stack-name joblens --resolve-s3 \
     --capabilities CAPABILITY_IAM --parameter-overrides LlmProvider=<..> BedrockModelId=<..> \
     GreenhouseBoards=<..> DailyLlmCap=<..> NotifyEmail=<..>
   ```
   변경 세트에서 **삭제/교체되는 리소스가 있으면** 사용자에게 먼저 보여 주고 확인한다.
5. **웹 업로드:** 스택 Outputs 에서 `ApiUrl`, `BucketName`, `SiteUrl` 을 읽어 `web/config.json`(`{"apiBase": "<ApiUrl>"}`)을 만들고
   `aws s3 sync web s3://<버킷> --exclude "config.example.json" --profile <대상>` 로 올린다. (`--delete` 는 쓰지 않는다)
6. **검증:** `<ApiUrl>/health` 가 `{"ok": true}` 인지, `<SiteUrl>` 이 200 인지 확인한다.
7. **보고:** `SiteUrl`, `ApiUrl`, 배포한 계정 별칭, 배포 시각, 다음 단계(첫 수집은 `docs/deploy-aws-runbook.md` 5번의 `lambda invoke`, SES 이메일 인증 안내)를 짧게 알린다.

## 하지 말 것

- 버킷·스택·함수를 **삭제하거나 새로 만들지 않는다** (`s3 rb`, `delete-stack`, `sam delete` 금지).
- IAM 사용자·키·정책을 만들거나 바꾸지 않는다. 퍼블릭 버킷 정책을 만들지 않는다.
- `--profile` 없는 aws/sam 명령, 기본 프로파일 사용 금지.
- **훅이 명령을 차단하면 우회하지 말고** 차단 이유를 사용자에게 그대로 전하고 멈춘다 (명령을 쪼개거나 변형하는 시도 금지).
- 실패하면 에러 **원문**을 보여 주고 임의로 재시도하지 않는다. 실패한 배포는 CloudFormation 이 자동으로 롤백하므로, 직전 상태로 되돌려야 하면 `/rollback-aws` 을 안내한다.
- 비밀값(API 키, 토큰, 계정 ID 전체)을 출력하거나 파일에 쓰지 않는다.
