"""조회 API (API Gateway HTTP API v2 + Lambda). 요약이 끝난 공고만, 필요한 필드만 공개한다."""

import json
import os
from collections import Counter

PUBLIC_FIELDS = (
    "job_id",
    "company",
    "title",
    "location",
    "url",
    "posted_at",
    "summary",
    "tags",
    "experience_level",
    "llm_provider",
)
DEFAULT_LIMIT, MAX_LIMIT = 50, 100


def _public(job):
    d = job.to_dict()
    return {k: d[k] for k in PUBLIC_FIELDS}


def _resp(status, body, cache=60):
    return {
        "statusCode": status,
        "headers": {
            "content-type": "application/json; charset=utf-8",
            "cache-control": f"public, max-age={cache}" if status == 200 else "no-store",
        },
        "body": json.dumps(body, ensure_ascii=False),
    }


def _int(value, default, lo, hi):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def list_jobs(store, params):
    jobs = store.by_status("done")
    tag = (params.get("tag") or "").strip().lower()
    q = (params.get("q") or "").strip().lower()
    company = (params.get("company") or "").strip().lower()
    level = (params.get("level") or "").strip().lower()
    if tag:
        jobs = [j for j in jobs if tag in j.tags]
    if company:
        jobs = [j for j in jobs if company in j.company.lower()]
    if level:
        jobs = [j for j in jobs if j.experience_level == level]
    if q:
        jobs = [j for j in jobs if q in " ".join([j.title, j.company, *j.summary, *j.tags]).lower()]
    jobs.sort(key=lambda j: (j.posted_at, j.collected_at), reverse=True)
    limit = _int(params.get("limit"), DEFAULT_LIMIT, 1, MAX_LIMIT)
    return {"count": len(jobs), "jobs": [_public(j) for j in jobs[:limit]]}


def list_tags(store):
    c = Counter(t for j in store.by_status("done") for t in j.tags)
    return {"tags": [{"tag": t, "count": n} for t, n in c.most_common(30)]}


def handle(event, store):
    """HTTP API v2 이벤트를 처리한다 (순수 함수: 테스트 가능)."""
    route = (
        event.get("routeKey")
        or f"{event.get('requestContext', {}).get('http', {}).get('method', 'GET')} {event.get('rawPath', '/')}"
    )
    params = event.get("queryStringParameters") or {}
    if route == "GET /health":
        return _resp(200, {"ok": True}, cache=0)
    if route == "GET /jobs":
        return _resp(200, list_jobs(store, params))
    if route == "GET /tags":
        return _resp(200, list_tags(store))
    if route == "GET /jobs/{id}":
        job = store.get((event.get("pathParameters") or {}).get("id", ""))
        if job is None or job.status != "done":
            return _resp(404, {"error": "not_found"})
        return _resp(200, _public(job))
    return _resp(404, {"error": "not_found"})


_store = None


def lambda_handler(event, context):  # pragma: no cover - 배포 후 사용
    global _store
    if _store is None:
        from joblens.store import DynamoStore

        _store = DynamoStore(os.environ["TABLE_NAME"])
    try:
        return handle(event, _store)
    except Exception as exc:  # 내부 오류 상세를 외부에 노출하지 않는다
        print(f"[api] error: {type(exc).__name__}: {exc}")
        return _resp(500, {"error": "internal"})
