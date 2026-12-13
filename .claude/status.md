# JobLens 상태 (UserPromptSubmit 훅이 매 프롬프트에 주입)
단계: GitHub Pages + Actions 로 배포됨 (https://bbbj00.github.io/joblens/). 429 대응(F13)·문장 절단 수정(F14)·프롬프트 v2·모델 고정(gemini-3.5-flash-lite) 구현, v2 16건 채점 완료(사실 오류 없음 16/16, v1 과 비교 불가). 훅 ON/OFF 시연 10건 완료(스크립트), README 정리 완료. 다음: 스케줄 자동 실행 확인 정도. 증거 스크린샷 삭제함(공고 본문 노출)
배포: 완료(공개 저장소 bbbj00/joblens). 스케줄 자동 실행은 미확인. AWS 는 보조·유지 안 함(최신 코드로 미시험)
LLM: Gemini 무료 API(Secret GEMINI_API_KEY, 키는 채팅 금지). 429 관찰(분당/일일 미확인)
데이터: 공고 본문 저장·게시 금지, 저장소는 공개. 채점 CSV 는 본문 발췌가 있어 커밋 금지
예산: 하루 LLM 50건 상한, 429·상한 시 실행 중단, 남은 공고는 skipped(이월 안 함)
