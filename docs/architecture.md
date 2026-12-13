# 아키텍처

같은 코어(`src/joblens/`)를 세 가지 환경에서 쓴다. **1순위는 GitHub Pages + Actions**, AWS 는 보조다.

| 구성 요소 | GitHub Pages + Actions (1순위) | AWS (보조) | 로컬 개발 |
|---|---|---|---|
| 실행 | Actions `pipeline.yml` (하루 1회) | EventBridge → Lambda | `scripts/local.py` |
| 저장소 | `FileStore` JSON → `data` 브랜치 (본문 제외) | DynamoDB (`DynamoStore`) | `FileStore` (`data/`) |
| LLM | **Gemini 무료 API** (Secret) | Bedrock / Anthropic | mock / 선택 |
| 웹 | 정적 사이트 + `data/jobs.json` (브라우저에서 필터) | S3 + CloudFront + API Gateway | `localdev` 서버 |
| 알림 | GitHub Issue 하루 1건 | SES 메일 | `FileOutbox` |
| 시크릿 | GitHub Actions Secret | SSM Parameter Store | 터미널 환경변수 |

## 데이터 흐름 (Pages)

```
config/boards.txt ─▶ Greenhouse 공개 API ─▶ 정규화·필터(신입/인턴) ─▶ 새 공고 pending
                                                                        │
 data 브랜치(store.json) ◀── 상태 저장 ◀── 요약(Gemini, 하루 50건 상한, 호출 단위 차감) ◀┘
                                  │
                                  └─▶ static_export ─▶ _site/data/jobs.json ─▶ Pages
                                  └─▶ digest.md ─▶ GitHub Issue ─▶ notified 표시
```

## 설계 요점

- **본문 비저장:** `Job.content` 는 메모리에서만 쓰고 `FileStore(keep_content=False)` 가 파일에 쓰지 않는다. 요약 대기(pending) 공고는 다음 실행에서 다시 가져온다.
- **보드 단위 격리:** 한 보드 실패(`BoardFetchError`)는 다른 보드를 막지 않는다. 실패한 보드의 공고를 `closed` 로 오판하지 않기 위해 "0건"과 "실패"를 구분한다.
- **호출 상한:** `CappedClient` 가 LLM 호출 직전에 상한을 원자적으로 차감한다 (스키마 재시도 포함).
- **게시 안전장치:** `static_export` 는 `PUBLIC_FIELDS` 만 내보내고 mock 요약이 섞이면 거부한다. 요약된 공고가 0건이면 배포하지 않는다.
- **오류 분류:** 키·모델 오류(400/401/403/404)는 치명(실행 중단·배포 안 함). **하루 상한(50건)과 429(무료 한도 초과)로 요약하지 못한 공고는 다음 실행으로 쌓아 두지 않고 `skipped` 로 기록한다** (다시 요약하지 않고 사이트·Issue 에도 나오지 않는다. 단순히 지우면 보드에 남은 공고가 다음 실행에 신규로 다시 잡히기 때문). 429 는 시도 횟수에 넣지 않고, 키·모델 오류(치명)로 멈춘 공고는 `skipped` 가 아니라 `pending` 으로 남아 키를 고치면 이어서 처리된다. 5xx·네트워크는 일시 오류(최대 3회 재시도). 긴 문장(160자 초과)은 한 번 재시도하고 그래도 길면 경계에서 "…"로 줄인다.
- **웹 두 모드:** `config.json` 의 `mode` 가 `static` 이면 `data/jobs.json` 을 받고, 아니면 API(`/jobs?limit=100`)에서 받는다. 두 모드 모두 **같은 화면 로직(`web/filter.js`)**으로 거르고 묶는다. 화면 검색은 단어 시작 일치·태그 정규화로 서버의 `q`(부분 일치)와 **의도적으로 다르며**, 이 규칙은 `tests/test_web_logic.py`(node)가 검증한다. 파이프라인이 내보내는 공개 필드와 화면의 계약은 `tests/test_static_site.py` 가 확인한다.

## CI / CD
`ci.yml`(push·PR 테스트) 과 `pipeline.yml`(스케줄·수동: `test` 게이트 → `collect` → `deploy`). push 만으로는 배포되지 않는다. 자세한 내용은 `docs/deploy-pages.md`.

## 보안 경계

| 경계 | 통제 |
|---|---|
| 공개 저장소·사이트 | 본문·키 없음. `.gitignore`, `guard_secrets`, 공개 필드 화이트리스트 |
| Actions 권한 | 최상위 `permissions: {}`, job 별 최소 권한, 액션 SHA 고정, 외부 입력을 셸에 삽입하지 않음 |
| Secret | 요약 단계에만 주입. PR·포크 워크플로에는 노출되지 않음 (`pull_request_target` 미사용) |
| LLM 입력 | 공개 채용공고만. 무료 티어 입력은 제품 개선에 쓰일 수 있음 |
