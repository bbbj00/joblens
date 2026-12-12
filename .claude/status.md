# JobLens 상태 (UserPromptSubmit 훅이 매 프롬프트에 주입)
단계: 1순위 배포를 GitHub Pages + Actions 로 전환 (ADR 0001, PRD_ver3/PLAN_ver3). 코드·테스트·워크플로 작성 완료, 문서 갱신 중. Skills 6종(deploy/rollback=Pages, deploy-aws/rollback-aws=보조, draft-release-notes, eval-summaries)
배포: 안 됨. GitHub 저장소 없음(로컬 git 만, 커밋 안 함). Actions 워크플로는 한 번도 실행되지 않음. AWS 는 보조(미연결)
LLM: Gemini 무료 API 기본(Secret GEMINI_API_KEY, 키는 채팅 금지). 실제 요약 아직 없음 — mock 은 평가·게시 금지(파이프라인이 거부)
데이터: 공고 본문 저장·게시 금지, 저장소는 공개 전제
예산: 하루 LLM 50건 상한. 무료 티어 한도는 측정 전
