# 로컬 개발 가이드 (AWS·GitHub 없이)

AWS 연결 전에도 수집 → 요약 → 저장 → API → 웹 → 메일 흐름을 전부 실행해 볼 수 있다.
핵심 로직은 배포 코드와 **같은 코드**이고, 저장소와 발송기만 로컬용으로 바뀐다.

| 구성 요소 | 로컬 | 배포 (AWS, 보조) |
|---|---|---|
| 저장소 | `FileStore` (`data/local-store.json`) | `DynamoStore` (DynamoDB) |
| 메일 | `FileOutbox` (`data/outbox/*.txt`) | SES |
| API + 웹 | `localdev` 서버 (127.0.0.1) | API Gateway + Lambda, S3 + CloudFront |
| 스케줄 | 수동 실행 | EventBridge (하루 1회) |
| LLM | `mock`(키 불필요) 또는 Gemini 무료 API | Bedrock(기업 계정) 또는 Anthropic(개인 계정) |

## 명령
```powershell
python scripts/local.py collect stripe databricks --provider mock --limit 30   # 수집+요약
python scripts/local.py status                                                  # 건수 확인
python scripts/local.py serve --port 8000                                       # http://127.0.0.1:8000
python scripts/local.py notify --to me@example.com                              # data/outbox 에 메일 저장
python -m unittest discover -s tests -p "test_*.py"                             # 전체 테스트
```

## 실제 LLM 요약을 보고 싶을 때 (Gemini 무료 키가 있을 때만)
Google AI Studio 에서 키를 발급받아, 채팅에 붙여넣지 말고 **이 터미널에서만** 설정한다.
```powershell
$env:GEMINI_API_KEY = "<발급받은 키>"
python scripts/local.py collect stripe --provider gemini --limit 5
```
- 5건만 호출하므로 무료 한도 안이다. 하루 상한(`--limit`)이 호출 수를 제한한다. 무료 티어 입력은 제품 개선에 쓰일 수 있어 공개 채용공고만 보낸다.
- 결과 화면에는 mock 이 아니라 **"AI 요약"** 배지가 붙는다.
- Anthropic(`--provider anthropic`, `ANTHROPIC_API_KEY`)과 Bedrock 은 선택 제공자로 남아 있다.

## 파이프라인을 로컬에서 미리 보기 (Actions 와 같은 코드)
```powershell
$env:LLM_PROVIDER = "mock"; $env:ALLOW_MOCK = "true"   # 로컬 미리보기 전용 (게시 불가)
python scripts/pipeline.py run --state data/pipeline-state.json
python -m http.server 8080 --directory _site            # http://127.0.0.1:8080 (상단에 샘플 데이터 안내가 보인다)
```
- `ALLOW_MOCK` 없이 mock 으로 실행하면 파이프라인이 거부한다 (실수로 샘플을 게시하지 않도록).
- 상태 파일에는 공고 본문이 저장되지 않는다. `_site/`, `out/`, `state/` 는 git 에서 제외된다.

## mock 요약기에 대하여 (중요)
- LLM이 아니다. 본문 첫 문장 추출 + 키워드 태그일 뿐이다.
- **요약 품질 평가, 발표 수치, 이력서 문장에 쓰지 않는다.** 화면에는 "샘플(개발용)"로 표시된다.
- 같은 회사의 공고는 회사 소개 문장이 반복되어 요약이 비슷해 보인다 (실제 LLM에서는 달라진다).

## 로컬에서 검증 가능한 것 / AWS가 있어야 검증되는 것
| 로컬에서 가능 | AWS 연결 후에만 가능 |
|---|---|
| 훅 7종, 단위 테스트, 수집·필터·중복 처리, 정적 사이트 생성 | GitHub Actions 실제 실행, Pages 배포, Secret 주입 (`docs/deploy-pages.md`) |
| 워크플로 정적 검사 (권한·SHA 고정·주입 방지) | IAM 권한, 서비스 제한(Bedrock/SES/CloudFront) — AWS 보조 경로 |
| API 응답 형식, 웹 UI, 모바일 레이아웃 | SAM 배포 성공 여부, 스택 롤백 |
| 하루 상한·이월·실패 격리 동작 | 스케줄 실행(EventBridge), 실제 메일 수신 |
| gstack `/office-hours`, `/plan-eng-review`, `/qa`(localhost) | 공개 URL 대상 `/qa`, 비용 실측 |
| 로컬 화면 점검(gstack browse) | Bedrock 실제 요약 품질 |

## 알려진 사항
- gstack browse 는 **첫 실행 때 15초 안에 서버가 뜨지 않아** 빈 페이지가 찍힐 수 있다. 같은 명령을 다시 실행하면 정상 동작한다 (콜드 스타트).
- `data/` 는 git 에서 제외된다 (수집 데이터, 메일 파일, 스크린샷).
