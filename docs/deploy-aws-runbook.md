# 배포 절차서 (사용자가 터미널에서 직접 실행)

> 모든 명령은 **`--profile`을 명시**한다. `guard_aws` 훅이 프로파일 없는 `aws`/`sam` 계정 접근 명령을 차단한다.
> 허용 프로파일: `joblens-lab`(기업 실습 계정), `joblens-personal`(개인 계정).
> 계정 ID, 키, 토큰은 채팅·문서·코드에 붙여넣지 않는다. 결과는 "된다/안 된다"로만 알려 준다.

PowerShell 기준. 먼저 한 번만:

```powershell
$env:SAM_CLI_TELEMETRY = "0"
$env:AWS_DEFAULT_REGION = "us-east-1"
$sam = "C:\Program Files\Amazon\AWSSAMCLI\bin\sam.cmd"   # PATH에 없으면 이 경로 사용
```

## 0. 계정 연결 (한 번)
```powershell
aws configure --profile joblens-lab          # 키 방식. SSO 계정이면: aws configure sso --profile joblens-lab
aws sts get-caller-identity --profile joblens-lab
```
- 임시 자격 증명(세션 토큰)이라면 만료 시각을 확인하세요. 만료되면 이 단계를 다시 합니다.
- 실습 계정이 허용하는 리전을 확인하세요(기본 us-east-1).

## 1. Bedrock 모델 확인 (기업 실습 계정, 키 불필요)
```powershell
aws bedrock list-foundation-models --by-provider anthropic --region us-east-1 --profile joblens-lab `
  --query "modelSummaries[].[modelId,modelName]" --output table
```
- 사용할 **소형 모델의 modelId**를 고릅니다(없으면 "추론 프로파일"이 필요할 수 있음: `aws bedrock list-inference-profiles ...`).
- 짧은 호출 확인(권한·모델 접근):
```powershell
aws bedrock-runtime converse --model-id <모델ID> --profile joblens-lab --region us-east-1 `
  --messages '[{"role":"user","content":[{"text":"한 문장으로 인사해줘"}]}]'
```

## 2. 빌드와 배포
```powershell
cd <프로젝트 폴더>
& $sam validate --lint --region us-east-1
& $sam build

& $sam deploy --profile joblens-lab --region us-east-1 `
  --stack-name joblens --resolve-s3 --capabilities CAPABILITY_IAM `
  --parameter-overrides LlmProvider=bedrock BedrockModelId=<모델ID> `
      GreenhouseBoards=stripe,databricks NotifyEmail=<알림받을주소> DailyLlmCap=50
```
- 변경 세트 확인 창이 뜨면 내용을 읽고 `y`.
- `NotifyEmail`을 비우면 메일 기능을 만들지 않습니다(나중에 추가 가능).
- 배포가 끝나면 Outputs(SiteUrl, ApiUrl, BucketName, CollectorFunctionName)가 출력됩니다.

## 3. 메일 인증 (NotifyEmail을 넣은 경우)
- AWS가 보낸 **"Amazon Web Services – Email Address Verification"** 메일의 링크를 클릭합니다. (스팸함 확인)
- 인증 전에는 요약 메일이 발송되지 않습니다.

## 4. 웹페이지 올리기
```powershell
$out  = aws cloudformation describe-stacks --stack-name joblens --profile joblens-lab --region us-east-1 `
          --query "Stacks[0].Outputs" | ConvertFrom-Json
$api  = ($out | Where-Object OutputKey -eq "ApiUrl").OutputValue
$bkt  = ($out | Where-Object OutputKey -eq "BucketName").OutputValue
$site = ($out | Where-Object OutputKey -eq "SiteUrl").OutputValue

@{ apiBase = $api } | ConvertTo-Json | Set-Content web\config.json -Encoding utf8
aws s3 sync web s3://$bkt --exclude "config.example.json" --profile joblens-lab --region us-east-1
$site
```

## 5. 첫 수집 실행 (스케줄을 기다리지 않고 수동 실행)
```powershell
$fn = ($out | Where-Object OutputKey -eq "CollectorFunctionName").OutputValue
aws lambda invoke --function-name $fn --profile joblens-lab --region us-east-1 `
  --cli-read-timeout 700 out.json
Get-Content out.json
aws logs tail /aws/lambda/$fn --since 15m --profile joblens-lab --region us-east-1
```
- `out.json`에 `fetched/new/summarized/failed` 통계가 나옵니다.
- 이후 `SiteUrl`을 브라우저와 휴대폰에서 엽니다.

## 6. 문제 해결
| 증상 | 확인 |
|---|---|
| `AccessDenied` | 실습 계정 정책이 해당 서비스를 막는지 (Bedrock 모델 접근, SES, CloudFront) |
| 스택 롤백 | `aws cloudformation describe-stack-events --stack-name joblens --profile joblens-lab` 의 첫 실패 이유 |
| 요약이 안 됨 | `aws lambda invoke`가 `RuntimeError: ... 요약이 중단되었습니다`로 실패하면 모델 ID·권한·키 설정 오류다(로그의 `중단:` 줄 확인). **공고는 pending으로 남아 있으므로** 설정을 고친 뒤 같은 명령으로 다시 invoke하면 된다. 스로틀링 같은 일시 오류는 공고당 최대 3회까지 다음 실행에서 자동 재시도된다. 스키마 위반만 영구 `failed`다. |
| 웹에 "불러오지 못했습니다" | `config.json`의 apiBase, API CORS(SiteUrl과 일치), `/health` |
| SES 메일 안 옴 | 이메일 인증 완료 여부(샌드박스: 인증된 주소로만 발송) |

## 7. 정리 (실습 종료 시)
스택 삭제는 `guard_aws` 훅이 막습니다. **사용자가 직접** 터미널에서 실행하세요.
S3 버킷이 비어 있어야 스택이 삭제됩니다.
```powershell
aws s3 rm s3://$bkt --recursive --profile joblens-lab --region us-east-1
& $sam delete --stack-name joblens --profile joblens-lab --region us-east-1
```
