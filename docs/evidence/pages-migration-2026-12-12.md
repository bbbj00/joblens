# GitHub Pages + Actions 전환 검증 기록 (2026-12-12)

결정: `docs/decisions/0001-deployment-github-pages-actions.md`. 이 문서는 **실제로 실행해 확인한 것**과 **확인하지 못한 것**만 적는다.

## 확인한 것 (실행 결과)

| 항목 | 방법 | 결과 |
|---|---|---|
| 전체 테스트 (Windows, Python 3.14) | `python -m unittest discover -s tests -p "test_*.py"` | 201건 통과 |
| 전체 테스트 (Linux, WSL Ubuntu, Python 3.14.4) | 같은 명령, 복사본에서, `JOBLENS_REQUIRE_SH=1` | 201건 통과, 1건 건너뜀 (WSL 에 node 없음 → 클라이언트 필터 일치 테스트) |
| 클라이언트 필터 ↔ API 필터 일치 | node 로 `web/filter.js` 와 `api.list_jobs` 를 7개 질의로 비교 (Windows, node 26) | 일치 |
| 로컬 파이프라인 (mock, 미리보기 전용) | `ALLOW_MOCK=true`, 실제 Greenhouse 공개 API (stripe, databricks), 하루 상한 30 | 수집 1536건 → 대상 38건 → 요약 30건(mock), 이월 8건, 보드 오류 0 |
| 본문 비저장 | 상태 파일 38건의 `content` | 비어 있지 않은 것 0건 (상태 32 KB, 사이트 JSON 15 KB) |
| 정적 사이트 렌더링 | gstack browse 로 `_site` 를 로컬 서버로 열어 확인 | 카드 30개, 태그 칩 9개, "마지막 갱신" + "개발용 샘플 데이터" 안내, 카드마다 "샘플(개발용)" 배지 |
| 클라이언트 필터 동작 | 검색 `databricks` / 태그 칩 / 경력 `intern` | 4건 / 16건 / 7건으로 좁혀짐 |
| mock 게시 거부 | `tests/test_static_site.py` | `ALLOW_MOCK` 없이 mock 이면 종료 코드 2, `_site` 생성 안 됨 |
| 보드 단위 오류 격리·`closed` 처리 | `tests/test_stage2.py` (11건) | 보드 실패가 다른 보드를 막지 않음, 실패·0건 응답은 닫지 않음 |
| `gh` 위험 명령 차단 | `tests/test_gemini.py` | 차단 10건·허용 8건 기대대로 |
| 워크플로 정적 검사 | `tests/test_workflows.py` (15건) | 액션 SHA 고정, 최소 권한, 주입 방지, Secret 단일 참조, 강제 push 는 `data` 브랜치 1건뿐 |

## 이번 작업 중 발견·수정한 문제

1. `secret_patterns.py` 에 새로 넣은 정규식 3곳에 제어문자(0x08)가 섞여 Google 키·GitHub PAT 패턴이 **조용히 동작하지 않았다** (새 테스트가 잡음). 수정하고, 소스에 제어문자가 없음을 검사하는 회귀 테스트를 추가했다.
2. `fetch_board` 가 실패를 빈 목록으로 숨겨 "공고 0건"과 "조회 실패"를 구분할 수 없었다 → `BoardFetchError` 로 분리 (보류했던 C9 해결).
3. 전체 테스트 중 Windows 에서 `os.replace` 가 한 번 `PermissionError` 로 실패 (파일 잠금 추정, 재현은 못 함) → 재시도 로직과 회귀 테스트 추가.
4. 새 `gh` 가드가 heredoc 본문 속 문구까지 막았다 (기존 알려진 한계와 같은 부류). 문서는 Write/Edit 도구로 작성한다.

## 확인하지 못한 것 (주장하지 않는다)

- **GitHub Actions 에서의 실제 실행.** `pipeline.yml`, `ci.yml` 은 GitHub 에서 한 번도 실행되지 않았다. `gh auth setup-git`, `GITHUB_TOKEN` 권한, `data` 브랜치 push, `upload-pages-artifact`/`deploy-pages`, Issue 생성은 문서와 정적 테스트에만 근거한다.
- **Gemini 호출.** 키가 없어 실제 요청을 한 번도 보내지 않았다. 엔드포인트·모델 별칭(`gemini-flash-lite-latest`)·응답 형식·무료 한도는 가짜 응답 테스트와 공개 문서에만 근거한다.
- **실제 요약 품질.** mock 만 있다. 품질 수치 없음 (`PRD_ver3.md` 의 `[측정값]` 빈칸 유지).
- **모바일 실기기 확인, 배포 URL 대상 `/qa`.**
- **새 훅 규칙의 독립 재검토.** `gh` 규칙은 이번에 처음 추가했고 우회 시도를 받지 않았다.
- Skill(`deploy`/`rollback`)의 실제 호출. 구조·문구 테스트만 통과.
