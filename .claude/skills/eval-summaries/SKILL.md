---
name: eval-summaries
description: 실제 LLM 이 만든 공고 요약에서 표본을 뽑아 사람이 채점할 파일을 만들고, 채점 결과로 요약 품질(사실 오류·누락·태그) 리포트를 만듭니다. 사용자가 "요약 품질 평가", "표본 뽑아줘", "채점 결과 정리" 라고 하거나 /eval-summaries 를 호출할 때 사용합니다. mock 요약은 평가하지 않습니다.
allowed-tools: Bash(python scripts/eval_summaries.py *) Bash(python scripts/local.py status*)
---

# Eval Summaries (요약 품질 평가)

인자: `$ARGUMENTS` (예: `sample 5`, `report docs/evaluation/sample-2026-12-12.csv`)

PRD 8.3 의 평가 방법을 도구로 만든 것이다. **README·이력서에 쓰는 품질 수치는 이 절차로 측정한 값만 쓴다.**

## 지켜야 할 원칙 (어기면 평가가 무효)

1. **mock 요약은 평가하지 않는다.** 도구가 자동으로 제외하고, 채점 파일에 섞여 있으면 거부한다. 실제 LLM 요약이 없으면 평가를 시작하지 않고 수집 방법을 안내한다.
2. **채점은 사람이 한다.** `fact_error`, `omission`, `tags_ok` 열은 **절대 대신 채우지 않는다** (LLM 이 자기 요약을 채점하면 평가가 아니다). 사용자가 채우도록 안내만 한다.
3. **표본이 5건 미만이면 비율을 주장하지 않는다.** 도구가 자동으로 "수치 주장 불가" 를 표시한다. 20건은 목표이며, 문서에는 **실제로 채점한 건수**를 그대로 적는다.
4. 결과가 나빠도 표본을 다시 뽑아 좋은 결과만 고르지 않는다 (같은 `--seed` 로 재현 가능한 표본을 쓴다).

## 절차

### sample — 표본 만들기
1. 실제 LLM 요약이 있는지 확인: `python scripts/local.py status` (제공자가 `mock` 뿐이면 평가 불가).
   없으면 사용자에게 안내만 한다: 키는 **사용자가 자신의 터미널 환경변수로** 설정하고
   `python scripts/local.py collect <보드> --provider gemini --limit 5` 를 실행한다 (Gemini 무료 키: Google AI Studio 에서 발급, 환경변수 `GEMINI_API_KEY`). 키는 묻지도, 출력하지도 않는다.
2. `python scripts/eval_summaries.py sample --n <건수, 기본 5> --out docs/evaluation/sample-<날짜>.csv`
   - 프롬프트 버전을 비교할 때는 **버전별로 따로** 뽑는다: `--prompt-version v2 --model gemini-3.5-flash-lite`. 버전이 섞인 채점 결과는 리포트가 경고한다.
3. 사용자에게 안내한다: CSV 를 열어 각 행을 **원문 링크(`url`)와 비교하며** 채점한다.
   - `fact_error`: 요약에 원문에 없는 내용이 있으면 `1`, 없으면 `0`
   - `omission`: 지원 판단에 중요한 내용(직무, 자격, 근무지)이 빠졌으면 `1`, 아니면 `0`
   - `tags_ok`: 태그가 적절하면 `1`, 아니면 `0` (태그가 없으면 비워 둠)
   - 약 30분. 엑셀에서 열어도 한글이 깨지지 않는다.

### report — 결과 정리
1. 사용자가 채점을 끝냈다고 하면: `python scripts/eval_summaries.py report --graded <CSV> --out docs/evaluation.md`
2. 형식 오류(0/1 이 아닌 값, mock 행)는 도구가 행 번호와 함께 알려 준다. 그대로 전달하고 사용자가 고치게 한다.
3. 출력된 표를 요약해서 보고한다: 채점 건수, 사실 오류 없음 비율, 누락, 태그. **claimable 이 아니면 "수치 주장 불가" 를 먼저 말한다.**
4. 사용자가 원하면 `PRD_ver2.md` 8.1 의 `[측정값]` 칸에 옮길 값을 **제안**만 한다 (직접 고치지 않는다).

## 하지 말 것

- 채점 열을 채우거나, "대체로 정확해 보인다" 같은 **측정 없는 품질 평가**를 하지 않는다.
- mock 결과를 근거로 품질을 말하지 않는다.
- 비밀값(API 키)을 출력하거나 파일에 쓰지 않는다. 공고 본문을 외부로 보내지 않는다.
