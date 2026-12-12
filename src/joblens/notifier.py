"""하루 1회 요약 메일 (SES). 새로 요약된 공고만 묶어 한 통으로 보낸다."""

import os
from typing import List, Tuple

from joblens.models import Job

MAX_ITEMS = 30
FOOTER = "※ AI가 요약한 내용입니다. 정확한 조건은 반드시 원문 링크에서 확인하세요."


def build_digest(jobs: List[Job], today: str) -> Tuple[str, str, List[Job]]:
    """(제목, 본문, 포함된 공고들). 최신 공고부터 MAX_ITEMS 개까지만 담는다."""
    picked = sorted(jobs, key=lambda j: (j.posted_at, j.collected_at), reverse=True)[:MAX_ITEMS]
    subject = f"[JobLens] {today} 새 공고 {len(picked)}건"
    lines = []
    for j in picked:
        lines.append(f"■ [{j.company}] {j.title} ({j.location or '근무지 미기재'})")
        lines += [f"  - {s}" for s in j.summary]
        if j.tags:
            lines.append("  태그: " + ", ".join(j.tags))
        lines += [f"  {j.url}", ""]
    rest = len(jobs) - len(picked)
    if rest > 0:
        lines.append(f"(외 {rest}건은 다음 메일에 포함됩니다)")
        lines.append("")
    lines.append(FOOTER)
    return subject, "\n".join(lines), picked


def run(store, ses, sender: str, recipient: str, today: str, log=print) -> int:
    """새 공고가 있을 때만 발송한다. 발송에 성공한 뒤에만 notified 를 갱신한다. 반환: 발송 건수."""
    fresh = [j for j in store.by_status("done") if not j.notified]
    if not fresh:
        log("[notifier] 새 공고 없음, 발송 안 함")
        return 0
    subject, body, picked = build_digest(fresh, today)
    ses.send_email(
        Source=sender,
        Destination={"ToAddresses": [recipient]},
        Message={
            "Subject": {"Data": subject, "Charset": "UTF-8"},
            "Body": {"Text": {"Data": body, "Charset": "UTF-8"}},
        },
    )
    for j in picked:
        j.notified = True
        store.put(j)
    log(f"[notifier] {len(picked)}건 발송")
    return len(picked)


def lambda_handler(event, context):  # pragma: no cover - 배포 후 사용
    import boto3

    from joblens.collector import today
    from joblens.store import DynamoStore

    ses = boto3.client(
        "ses", region_name=os.environ.get("SES_REGION", os.environ.get("AWS_REGION", "us-east-1"))
    )
    store = DynamoStore(os.environ["TABLE_NAME"])
    sent = run(store, ses, os.environ["SENDER_EMAIL"], os.environ["NOTIFY_EMAIL"], today())
    return {"sent": sent}
