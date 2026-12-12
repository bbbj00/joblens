"""저장소 계층. 로컬/테스트는 InMemoryStore, 배포는 DynamoStore(단일 테이블 + scan)."""

import json
import os
import time
from typing import Dict, Iterable, List, Optional

from joblens.models import Job

USAGE_PREFIX = "USAGE#"


class InMemoryStore:
    def __init__(self):
        self._jobs: Dict[str, dict] = {}
        self._usage: Dict[str, int] = {}

    def exists(self, job_id: str) -> bool:
        return job_id in self._jobs

    def put(self, job: Job) -> None:
        self._jobs[job.job_id] = job.to_dict()

    def get(self, job_id: str) -> Optional[Job]:
        d = self._jobs.get(job_id)
        return Job.from_dict(d) if d else None

    def all(self) -> List[Job]:
        return [Job.from_dict(d) for d in self._jobs.values()]

    def by_status(self, status: str) -> List[Job]:
        return [j for j in self.all() if j.status == status]

    def get_usage(self, day: str) -> int:
        return self._usage.get(day, 0)

    def add_usage(self, day: str, n: int = 1) -> int:
        self._usage[day] = self._usage.get(day, 0) + n
        return self._usage[day]

    def try_add_usage(self, day: str, cap: int, n: int = 1) -> bool:
        """상한(cap)을 넘지 않을 때만 사용량을 더한다 (전부 아니면 전무). 넘으면 False."""
        if self._usage.get(day, 0) + n > cap:
            return False
        self.add_usage(day, n)
        return True


class FileStore(InMemoryStore):
    """로컬 개발용: InMemoryStore 에 JSON 파일 영속화를 더한다 (AWS 없이 전체 흐름 확인)."""

    def __init__(self, path: str, keep_content: bool = True):
        super().__init__()
        self._path = path
        self._keep_content = keep_content  # False: 공고 본문은 메모리에만 두고 파일에는 쓰지 않는다 (공개 저장소용)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self._jobs, self._usage = data.get("jobs", {}), data.get("usage", {})

    def _save(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self._path)), exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            jobs = self._jobs
            if not self._keep_content:
                jobs = {k: {**v, "content": ""} for k, v in jobs.items()}
            json.dump({"jobs": jobs, "usage": self._usage}, f, ensure_ascii=False, indent=1)
        for attempt in range(6):  # Windows 에서 백신·인덱서가 파일을 잠깐 잡고 있으면 PermissionError 가 난다
            try:
                os.replace(tmp, self._path)  # 쓰는 도중 중단돼도 기존 파일이 깨지지 않는다
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def put(self, job: Job) -> None:
        super().put(job)
        self._save()

    def add_usage(self, day: str, n: int = 1) -> int:
        total = super().add_usage(day, n)
        self._save()
        return total  # try_add_usage 는 부모가 add_usage 를 호출하므로 여기서 함께 저장된다


class DynamoStore:
    """DynamoDB 단일 테이블. 데이터가 수백 건 이하라 scan 으로 충분하다 (GSI 생략)."""

    def __init__(self, table_name: str, table=None):
        if table is None:
            import boto3

            table = boto3.resource("dynamodb").Table(table_name)
        self._t = table

    def exists(self, job_id: str) -> bool:
        return "Item" in self._t.get_item(Key={"job_id": job_id}, ProjectionExpression="job_id")

    def put(self, job: Job) -> None:
        self._t.put_item(Item=job.to_dict())

    def get(self, job_id: str) -> Optional[Job]:
        item = self._t.get_item(Key={"job_id": job_id}).get("Item")
        return Job.from_dict(item) if item else None

    def _scan(self) -> Iterable[dict]:
        kwargs = {}
        while True:
            resp = self._t.scan(**kwargs)
            yield from resp.get("Items", [])
            if "LastEvaluatedKey" not in resp:
                return
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    def all(self) -> List[Job]:
        return [
            Job.from_dict(i) for i in self._scan() if not str(i["job_id"]).startswith(USAGE_PREFIX)
        ]

    def by_status(self, status: str) -> List[Job]:
        return [j for j in self.all() if j.status == status]

    def get_usage(self, day: str) -> int:
        item = self._t.get_item(Key={"job_id": USAGE_PREFIX + day}).get("Item")
        return int(item["count"]) if item else 0

    def add_usage(self, day: str, n: int = 1) -> int:
        resp = self._t.update_item(
            Key={"job_id": USAGE_PREFIX + day},
            UpdateExpression="ADD #c :n",
            ExpressionAttributeNames={"#c": "count"},
            ExpressionAttributeValues={":n": n},
            ReturnValues="UPDATED_NEW",
        )
        return int(resp["Attributes"]["count"])

    def try_add_usage(self, day: str, cap: int, n: int = 1) -> bool:
        """조건부 쓰기로 원자적으로 상한을 지킨다: 동시 실행이 읽기-갱신 경합으로 상한을 넘길 수 없다."""
        if n > cap:
            return False
        try:
            self._t.update_item(
                Key={"job_id": USAGE_PREFIX + day},
                UpdateExpression="ADD #c :n",
                ConditionExpression="attribute_not_exists(#c) OR #c <= :lim",
                ExpressionAttributeNames={"#c": "count"},
                ExpressionAttributeValues={":n": n, ":lim": cap - n},
            )
            return True
        except Exception as exc:  # botocore ClientError: 상한 초과만 False, 나머지는 그대로 올린다
            code = ((getattr(exc, "response", None) or {}).get("Error") or {}).get("Code")
            if code == "ConditionalCheckFailedException":
                return False
            raise
