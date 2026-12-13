"""수집 → 신규 저장 → (하루 상한 내) 요약. Lambda 핸들러와 로컬 실행이 공유한다."""

import os
import time
from typing import Callable, Dict, Iterable, List

from joblens.llm.base import LLMClient, LLMError, LLMResult
from joblens.models import Job
from joblens.sources import greenhouse
from joblens.summarizer import PROMPT_VERSION, SummaryError, summarize

DEFAULT_DAILY_CAP = 50
MAX_ATTEMPTS = 3  # 일시적 LLM 오류로 요약에 실패해도 이 횟수까지는 다음 실행에서 다시 시도한다


class CapExceeded(Exception):
    """하루 LLM 호출 상한에 도달했다."""


class CappedClient(LLMClient):
    """모든 LLM 호출을 '호출 단위'로 상한에 계산한다.

    사용량을 호출 직전에 원자적으로 차감한다(store.try_add_usage). 그래서
      - 스키마 위반 재시도도 상한에 포함되고,
      - 동시 실행(수동 + 스케줄, 비동기 재시도)이 읽기-갱신 경합으로 상한을 넘길 수 없으며,
      - 호출이 일어나지 않는 공고(본문 없음 등)는 상한을 쓰지 않는다.
    """

    def __init__(self, inner: LLMClient, store, day: str, cap: int):
        self._inner, self._store, self._day, self._cap = inner, store, day, cap
        self.provider, self.model = inner.provider, inner.model

    def complete(self, system: str, user: str, max_tokens: int = 600) -> LLMResult:
        if not self._store.try_add_usage(self._day, self._cap):
            raise CapExceeded()
        return self._inner.complete(system, user, max_tokens)


def skip_rest(jobs, store, reason: str) -> int:
    """남은 공고를 skipped 로 기록한다 (다시 요약하지 않고, 사이트·알림에도 나오지 않는다). 건너뛴 개수를 반환."""
    for job in jobs:
        job.status, job.fail_reason = "skipped", reason
        store.put(job)
    return len(jobs)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def run(
    boards: Iterable[str],
    store,
    client: LLMClient,
    daily_cap: int = DEFAULT_DAILY_CAP,
    fetch: Callable = greenhouse.fetch_board,
    log: Callable[[str], None] = print,
    only_targets: bool = True,
) -> Dict[str, object]:
    """한 번 실행한 결과 통계를 반환한다. 공고 단위 오류는 격리한다."""
    stats: Dict[str, object] = {
        "fetched": 0,
        "new": 0,
        "summarized": 0,
        "failed": 0,
        "retried": 0,
        "closed": 0,
        "board_errors": 0,
        "rate_limited": False,
        "skipped": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "aborted": "",
    }
    ts, day = now_iso(), today()

    # 1) 수집: 보드별로 격리. 중복은 job_id 로 걸러 새 공고만 pending 으로 저장
    content_by_id: Dict[str, str] = {}  # 이번 실행에서 다시 가져온 본문 (저장소에는 본문이 없을 수 있다)
    for board in boards:
        try:
            fetched = fetch(board, ts, log=log)
        except greenhouse.BoardFetchError as exc:
            stats["board_errors"] += 1
            log(f"[collector] {exc}")
            continue
        live_ids = {j.job_id for j in fetched}
        for job in fetched:
            stats["fetched"] += 1
            content_by_id[job.job_id] = job.content
            if only_targets and not greenhouse.matches_target(job.title):
                continue
            if store.exists(job.job_id):
                continue
            store.put(job)
            stats["new"] += 1
        # 보드를 정상적으로 받았고 공고가 있는데 목록에 없으면 내려간 공고다 (0건 응답은 오류일 수 있어 제외)
        if live_ids:
            for old in list(store.by_status("pending")) + list(store.by_status("done")):
                if old.board == board and old.job_id not in live_ids:
                    old.status = "closed"
                    store.put(old)
                    stats["closed"] += 1

    # 2) 요약: 최신 공고부터, 하루 상한 안에서만. 한도(상한·429)로 못 한 공고는 이월하지 않고 skipped 로 버린다
    #    (상태에서 지우면 보드에 남은 공고가 다음 실행에 신규로 다시 잡히므로, skipped 로 기록해 다시 요약하지 않는다)
    capped = CappedClient(client, store, day, daily_cap)
    pending: List[Job] = sorted(
        store.by_status("pending"), key=lambda j: (j.posted_at, j.collected_at), reverse=True
    )
    for idx, job in enumerate(pending):
        if not job.content:  # 본문을 저장하지 않으므로 이번에 다시 가져온 것으로 채운다
            job.content = content_by_id.get(job.job_id, "")
            if not job.content:
                continue  # 보드를 못 가져온 날: 요약하지 않고 pending 으로 두어 다음 실행에서 재시도
        try:
            s = summarize(job, capped)
        except CapExceeded:
            stats["skipped"] = skip_rest(pending[idx:], store, "하루 호출 상한으로 건너뜀")
            log(f"[collector] 하루 상한 도달, {stats['skipped']}건 건너뜀 (이월하지 않음)")
            break
        except SummaryError as exc:  # 스키마 위반·빈 본문: 같은 입력은 다시 해도 같으므로 영구 실패
            job.status, job.fail_reason = "failed", str(exc)[:200]
            store.put(job)
            stats["failed"] += 1
            log(f"[collector] 요약 실패(스키마) {job.job_id}: {job.fail_reason}")
            continue
        except LLMError as exc:
            if (
                exc.fatal
            ):  # 키·모델·권한 설정 오류: 계속해도 전부 실패하므로 중단하고 공고는 pending 으로 둔다
                stats["aborted"] = str(exc)[:200]  # 공고 탓이 아니므로 건너뛰지 않고 pending 으로 둔다
                log(f"[collector] 중단: 재시도로 해결되지 않는 오류 — {stats['aborted']}")
                break
            if exc.rate_limited:  # 한도 초과: 더 호출해도 소용없다 → 멈추고 남은 공고(이번 공고 포함)는 건너뜀
                stats["rate_limited"] = True
                stats["skipped"] = skip_rest(pending[idx:], store, "무료 한도 초과(429)로 건너뜀")
                log(f"[collector] 한도 초과로 요약을 멈춤, {stats['skipped']}건 건너뜀 — {str(exc)[:400]}")
                break
            job.attempts += 1  # 5xx·네트워크: 다음 실행에서 다시 시도
            job.fail_reason = str(exc)[:200]
            if job.attempts >= MAX_ATTEMPTS:
                job.status = "failed"
                stats["failed"] += 1
            else:
                stats["retried"] += 1
            store.put(job)
            log(
                f"[collector] 일시 오류 {job.job_id} ({job.attempts}/{MAX_ATTEMPTS}): {job.fail_reason}"
            )
            continue
        job.summary, job.tags, job.experience_level = s.summary, s.tags, s.experience_level
        job.llm_provider, job.llm_model, job.prompt_version = (
            client.provider,
            client.model,
            PROMPT_VERSION,
        )
        job.status, job.fail_reason = "done", None
        store.put(job)
        stats["summarized"] += 1
        stats["tokens_in"] += s.input_tokens
        stats["tokens_out"] += s.output_tokens

    log(f"[collector] {stats}")
    return stats


def lambda_handler(event, context):  # pragma: no cover - 배포 후 사용
    from joblens.llm.factory import get_client
    from joblens.store import DynamoStore

    boards = [b.strip() for b in os.environ.get("GREENHOUSE_BOARDS", "").split(",") if b.strip()]
    cap = int(os.environ.get("DAILY_LLM_CAP", DEFAULT_DAILY_CAP))
    store = DynamoStore(os.environ["TABLE_NAME"])
    stats = run(boards, store, get_client(), daily_cap=cap)
    if stats["aborted"]:  # 조용히 성공으로 끝내지 않고 호출을 실패로 만들어 CloudWatch 에 드러낸다
        raise RuntimeError(f"수집은 끝났지만 요약이 중단되었습니다: {stats['aborted']}")
    return stats
