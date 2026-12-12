"""리뷰 지적 사항 재현 검증 (읽기 전용: 임시 폴더만 사용, 네트워크·AWS 호출 없음)."""

import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = sys.argv[1]
sys.path.insert(0, os.path.join(ROOT, "src"))
HOOKS = os.path.join(ROOT, ".claude", "hooks")


def hook(script, payload_text):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tempfile.mkdtemp(prefix="rv-"))
    p = subprocess.run(
        [sys.executable, os.path.join(HOOKS, script)],
        input=payload_text.encode("utf-8"),
        capture_output=True,
        env=env,
        timeout=30,
    )
    return p.returncode, p.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]


def bash_payload(cmd):
    return json.dumps({"tool_input": {"command": cmd}})


print("== V1~V4 guard_aws 우회 (기대: 위험 명령인데 rc=0 이면 우회 성공)")
cases = [
    ("전역 옵션 선행 s3 rb", "aws --profile joblens-lab s3 rb s3://bucket"),
    (
        "전역 옵션 선행 delete-stack",
        "aws --region us-east-1 --profile joblens-lab cloudformation delete-stack --stack-name x",
    ),
    ("기준: 옵션 뒤에 두면 차단", "aws s3 rb s3://bucket --profile joblens-lab"),
    ("프로파일이 다른 명령에 있음", "echo --profile joblens-lab; aws s3 ls"),
    ("sudo 래퍼", "sudo aws s3 ls"),
    ("서브셸", "(aws s3 ls)"),
    ("bash -c 래퍼 + 프로파일", 'bash -c "aws s3 ls --profile joblens-lab"'),
    (
        "secretsmanager 값 조회",
        "aws secretsmanager get-secret-value --secret-id x --profile joblens-lab",
    ),
    (
        "ssm 복호화 조회",
        "aws ssm get-parameter --name /joblens/k --with-decryption --profile joblens-lab",
    ),
]
for name, cmd in cases:
    rc, err = hook("guard_aws.py", bash_payload(cmd))
    print(f"  {name:<28} rc={rc}  {'(차단)' if rc == 2 else '(통과)'}")

print("== V5 fail-open: 잘못된 입력에서의 종료 코드 (2 = 차단, 그 외 = Claude Code 가 실행을 허용)")
for name, text in [
    ("깨진 JSON", "not json"),
    ("JSON 배열", "[]"),
    ("command 가 숫자", json.dumps({"tool_input": {"command": 5}})),
    ("tool_input 이 문자열", json.dumps({"tool_input": "x"})),
]:
    for script in ("guard_aws.py", "guard_bash.py", "guard_secrets.py"):
        rc, err = hook(script, text)
        print(f"  {name:<18} {script:<18} rc={rc}")

print("== V6 collector: 일시적 LLM 오류로 failed 된 공고는 다음 실행에서 재시도되는가")
from joblens import collector, notifier  # noqa: E402
from joblens.llm.base import LLMClient, LLMError, LLMResult  # noqa: E402
from joblens.models import Job  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.store import InMemoryStore, DynamoStore  # noqa: E402

GOOD = json.dumps(
    {"summary": ["가", "나", "다"], "tags": ["aws"], "experience_level": "intern"},
    ensure_ascii=False,
)


class Flaky(LLMClient):
    provider, model = "fake", "f"

    def __init__(self):
        self.n = 0

    def complete(self, system, user, max_tokens=600):
        self.n += 1
        if self.n == 1:
            raise LLMError("Bedrock 호출 실패: ThrottlingException")  # 일시적 오류
        return LLMResult(GOOD)


raw = {
    "id": 1,
    "title": "Cloud Engineer Intern",
    "absolute_url": "https://x/1",
    "location": {"name": "Seoul"},
    "content": "&lt;p&gt;We build things on AWS with Python.&lt;/p&gt;",
    "updated_at": "2026-12-01T00:00:00Z",
}
fetch = lambda b, ts, log=print: [greenhouse.normalize(b, raw, ts)]  # noqa: E731
st, llm = InMemoryStore(), Flaky()
collector.run(["b"], st, llm, daily_cap=50, fetch=fetch, log=lambda m: None)
collector.run(["b"], st, llm, daily_cap=50, fetch=fetch, log=lambda m: None)
j = st.all()[0]
print(
    f"  1차(스로틀링) 후 2차 실행 -> status={j.status}, LLM 호출 수={llm.n}  (done 이어야 정상, failed 면 재시도 안 됨)"
)

print("== V7 notifier: 중간 실패 시 중복 메일")


class FakeSes:
    sent = 0

    def send_email(self, **kw):
        FakeSes.sent += 1


class CrashStore(InMemoryStore):
    puts = 0

    def put(self, job):
        CrashStore.puts += 1
        if CrashStore.puts == 2 and job.notified:
            raise RuntimeError("put 실패(타임아웃 모사)")
        super().put(job)


cs = CrashStore()
for i in range(3):
    cs.put(
        Job(
            f"id{i}",
            "g",
            "A",
            "T",
            "L",
            "https://x",
            "c",
            status="done",
            summary=["a", "b", "c"],
            posted_at=f"2026-12-0{i+1}",
        )
    )
CrashStore.puts = 0
try:
    notifier.run(cs, FakeSes(), "a@x.com", "a@x.com", "d", log=lambda m: None)
except RuntimeError:
    pass
CrashStore.puts = -100  # 이후 정상
notifier.run(cs, FakeSes(), "a@x.com", "a@x.com", "d", log=lambda m: None)
print(f"  메일 발송 횟수={FakeSes.sent} (1이어야 정상, 2면 같은 공고가 두 번 메일로 감)")

print("== V8 /jobs/{id} 에 USAGE# 행 (DynamoStore + 가짜 테이블)")


class FakeTable:
    def __init__(self):
        self.d = {}

    def get_item(self, Key, **k):
        i = self.d.get(Key["job_id"])
        return {"Item": i} if i else {}

    def put_item(self, Item):
        self.d[Item["job_id"]] = Item

    def update_item(self, Key, **k):
        i = self.d.setdefault(Key["job_id"], {"job_id": Key["job_id"], "count": 0})
        i["count"] += k["ExpressionAttributeValues"][":n"]
        return {"Attributes": {"count": i["count"]}}

    def scan(self, **k):
        return {"Items": list(self.d.values())}


from joblens import api  # noqa: E402

ds = DynamoStore("t", table=FakeTable())
ds.add_usage("2026-12-12", 3)
try:
    r = api.handle({"routeKey": "GET /jobs/{id}", "pathParameters": {"id": "USAGE#2026-12-12"}}, ds)
    print("  응답:", r["statusCode"])
except Exception as e:  # noqa: BLE001
    print(
        f"  handle() 가 예외를 던짐 -> lambda_handler 에서 500: {type(e).__name__}: {str(e)[:90]}"
    )

print("== V9 위험 URL 이 메일 본문에 그대로 들어가는가")
jb = greenhouse.normalize(
    "b",
    {"id": 2, "title": "Cloud Intern", "absolute_url": "javascript:alert(1)", "content": "x"},
    "t",
)
subject, body, _ = notifier.build_digest([jb], "d")
print("  normalize 통과:", jb.url, "| 메일 본문 포함:", "javascript:alert(1)" in body)

print("== V10 html_to_text 정규식: 닫히지 않은 <script 가 많은 본문의 처리 시간")
from joblens.models import html_to_text  # noqa: E402

for n in (2000, 4000, 8000):
    s = "<script " * n
    t0 = time.perf_counter()
    html_to_text(s)
    print(f"  <script x {n:>5} ({len(s)//1024}KB): {time.perf_counter()-t0:.3f}s")

print("== V11 일일 상한: 같은 공고에서 스키마 위반이 나면 LLM 호출이 상한 대비 몇 번인가")


class Bad(LLMClient):
    provider, model = "fake", "f"
    n = 0

    def complete(self, system, user, max_tokens=600):
        Bad.n += 1
        return LLMResult("not json")


st2 = InMemoryStore()
raws = [dict(raw, id=i) for i in range(10, 15)]
fetch2 = lambda b, ts, log=print: [greenhouse.normalize(b, r, ts) for r in raws]  # noqa: E731
collector.run(["b"], st2, Bad(), daily_cap=5, fetch=fetch2, log=lambda m: None)
print(f"  daily_cap=5, 실제 LLM 호출 수={Bad.n} (상한 초과 여부)")
