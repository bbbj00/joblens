"""/review(2026-12-12)에서 재현된 결함의 회귀 테스트: 훅 우회·fail-open, 실패 공고 유실, 상한 초과.

문서: docs/evidence/code-review-2026-12-12.md (C1~C4, C6, I1)
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from test_hooks import FAKE_ANTHROPIC, bash, run_hook, run_raw  # noqa: E402

from joblens import collector  # noqa: E402
from joblens.llm.anthropic_client import AnthropicClient  # noqa: E402
from joblens.llm.base import LLMClient, LLMError, LLMResult  # noqa: E402
from joblens.llm.bedrock_client import BedrockClient  # noqa: E402
from joblens.models import Job  # noqa: E402
from joblens.sources import greenhouse  # noqa: E402
from joblens.store import DynamoStore, InMemoryStore  # noqa: E402

GOOD = json.dumps(
    {"summary": ["가", "나", "다"], "tags": ["aws"], "experience_level": "intern"},
    ensure_ascii=False,
)
SH = shutil.which("sh") or next(
    (
        p
        for p in ("C:/Program Files/Git/bin/sh.exe", "C:/Program Files/Git/usr/bin/sh.exe")
        if os.path.exists(p)
    ),
    None,
)


# ---------------------------------------------------------------- C1, C2: guard_aws 우회
class GuardAwsRegression(unittest.TestCase):
    MUST_BLOCK = [
        # C1: 전역 옵션이 서비스명 앞에 오는 정상 형태
        "aws --profile joblens-lab s3 rb s3://bucket",
        "aws --profile=joblens-lab s3 rb s3://bucket",
        "aws --region us-east-1 --profile joblens-lab cloudformation delete-stack --stack-name x",
        "aws --no-cli-pager --profile joblens-lab lambda delete-function --function-name f",
        "aws --profile joblens-lab iam create-access-key --user-name u",
        # C2: 프로파일은 호출마다 따로 검사해야 한다
        "echo --profile joblens-lab; aws s3 ls",
        "aws s3 ls --profile joblens-lab && aws s3 ls",
        # C2: 래퍼·서브셸·PowerShell 호출 연산자
        "sudo aws s3 ls",
        "xargs aws s3 ls",
        "(aws s3 ls)",
        'bash -c "aws s3 ls"',
        'bash -c "aws --profile joblens-lab s3 rb s3://b"',
        "& $sam deploy --stack-name joblens",
        '& "C:\\Program Files\\Amazon\\AWSSAMCLI\\bin\\sam.cmd" deploy',
        "aws.exe s3 ls",
        # I1: 값이 대화 기록에 남는 조회
        "aws secretsmanager get-secret-value --secret-id x --profile joblens-lab",
        "aws ssm get-parameter --name /joblens/k --with-decryption --profile joblens-lab",
        "aws --profile joblens-lab ssm get-parameter --with-decryption --name /x",
    ]
    MUST_ALLOW = [
        "aws --profile joblens-lab s3 ls",
        "aws --profile joblens-lab --region us-east-1 sts get-caller-identity",
        "aws s3 ls --profile joblens-personal",
        "AWS_PROFILE=joblens-lab aws s3 ls",
        "& $sam deploy --profile joblens-lab --stack-name joblens",
        '& "C:\\Program Files\\Amazon\\AWSSAMCLI\\bin\\sam.cmd" deploy --profile joblens-lab',
        "aws s3 ls --profile joblens-lab && aws sts get-caller-identity --profile joblens-lab",
        "export AWS_PROFILE=joblens-lab; aws s3 ls",
        '$env:AWS_PROFILE = "joblens-lab"; aws s3 ls',
        "$out = aws cloudformation describe-stacks --stack-name joblens --profile joblens-lab",
        "grep aws README.md",
        "ls aws",
        "cd aws-notes && ls",
        "echo hello",
        "aws --version",
        "sam build",
    ]

    def test_bypasses_are_blocked(self):
        for cmd in self.MUST_BLOCK:
            with self.subTest(cmd=cmd):
                self.assertEqual(run_hook("guard_aws.py", bash(cmd)).returncode, 2)

    def test_legitimate_forms_still_allowed(self):
        for cmd in self.MUST_ALLOW:
            with self.subTest(cmd=cmd):
                p = run_hook("guard_aws.py", bash(cmd))
                self.assertEqual(p.returncode, 0, p.stderr)


# ---------------------------------------------------------------- C3: fail-closed
class GuardsFailClosed(unittest.TestCase):
    BAD_INPUTS = [
        "not json",
        "[]",
        "null",
        '{"tool_input": "x"}',
        '{"tool_input": {"command": 5}}',
        "\xff",
    ]

    def test_pretooluse_guards_exit_2_on_bad_input(self):
        for script in ("guard_aws.py", "guard_bash.py", "guard_secrets.py"):
            for text in self.BAD_INPUTS:
                with self.subTest(script=script, text=text[:20]):
                    p = run_raw(
                        script, text, dict(os.environ, CLAUDE_PROJECT_DIR=tempfile.mkdtemp())
                    )
                    self.assertEqual(p.returncode, 2, p.stderr)

    def test_prompt_hook_does_not_block_the_user_on_malformed_input(self):
        # UserPromptSubmit 에서 exit 2 는 사용자의 프롬프트를 지운다. 비보안 훅은 fail-open 이 맞다.
        p = run_raw(
            "check_user_prompt.py",
            "not json",
            dict(os.environ, CLAUDE_PROJECT_DIR=tempfile.mkdtemp()),
        )
        self.assertNotEqual(p.returncode, 2)


@unittest.skipUnless(SH, "sh 가 필요하다")
class LauncherFailClosed(unittest.TestCase):
    """런처: python 없음, 가드 크래시(rc 1/127)를 모두 exit 2 로 바꿔야 한다."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="launcher-")
        shutil.copy(os.path.join(ROOT, ".claude", "hooks", "run-guard.sh"), cls.dir)
        for name, body in {
            "ok.py": "import sys; sys.exit(0)",
            "deny.py": "import sys; sys.exit(2)",
            "boom.py": "raise RuntimeError('x')",
            "one.py": "import sys; sys.exit(1)",
        }.items():
            with open(os.path.join(cls.dir, name), "w", encoding="utf-8") as f:
                f.write(body)

    def run_launcher(self, script, env=None):
        return subprocess.run(
            [SH, os.path.join(self.dir, "run-guard.sh"), script],
            input=b"{}",
            capture_output=True,
            env=env or dict(os.environ),
            timeout=30,
        )

    def test_exit_codes(self):
        self.assertEqual(self.run_launcher("ok.py").returncode, 0)
        self.assertEqual(self.run_launcher("deny.py").returncode, 2)
        self.assertEqual(self.run_launcher("boom.py").returncode, 2)
        self.assertEqual(self.run_launcher("one.py").returncode, 2)
        self.assertEqual(self.run_launcher("missing.py").returncode, 2)

    def test_no_python_interpreter_blocks(self):
        env = {"PATH": tempfile.mkdtemp(prefix="emptypath-")}
        p = self.run_launcher("ok.py", env=env)
        self.assertEqual(p.returncode, 2, p.stderr)


# ---------------------------------------------------------------- settings.json 연결
class SettingsWiring(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, ".claude", "settings.json"), encoding="utf-8") as f:
            self.hooks = json.load(f)["hooks"]

    def commands(self, event, matcher_part=None):
        out = []
        for g in self.hooks.get(event, []):
            if matcher_part is None or matcher_part in g.get("matcher", ""):
                out += [h["command"] for h in g["hooks"]]
        return " || ".join(out)

    def test_guards_registered_through_fail_closed_launcher(self):
        pre_bash = self.commands("PreToolUse", "Bash")
        for script in ("guard_aws.py", "guard_bash.py"):
            self.assertIn(f"run-guard.sh {script}", pre_bash.replace('"', ""), script)
        for tool in ("Write", "Edit", "Bash", "PowerShell"):
            self.assertIn(
                "run-guard.sh guard_secrets.py",
                self.commands("PreToolUse", tool).replace('"', ""),
                tool,
            )

    def test_other_hooks_registered(self):
        self.assertIn("format_and_log.py", self.commands("PostToolUse", "Edit"))
        self.assertIn("require_green_tests.py", self.commands("Stop"))
        self.assertIn("inject_status.py", self.commands("UserPromptSubmit"))
        self.assertIn("check_user_prompt.py", self.commands("UserPromptSubmit"))

    def test_every_referenced_script_exists(self):
        import re

        allcmds = " ".join(self.commands(e) for e in self.hooks)
        names = set(re.findall(r"([A-Za-z_\-]+\.(?:py|sh))", allcmds))
        self.assertTrue(names)
        for n in names:
            self.assertTrue(os.path.exists(os.path.join(ROOT, ".claude", "hooks", n)), n)


# ---------------------------------------------------------------- I1: Bash 명령의 비밀값
class BashSecrets(unittest.TestCase):
    def bash_secret(self, cmd, project=None):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=project or tempfile.mkdtemp())
        return run_raw("guard_secrets.py", json.dumps(bash(cmd)), env)

    def test_secret_on_command_line_is_blocked(self):
        for cmd in (
            f"echo {FAKE_ANTHROPIC} > notes.txt",
            f"aws ssm put-parameter --name /x --type SecureString --value {FAKE_ANTHROPIC} --profile joblens-lab",
        ):
            with self.subTest(cmd=cmd[:30]):
                self.assertEqual(self.bash_secret(cmd).returncode, 2)

    def test_writing_dotenv_from_shell_is_blocked(self):
        for cmd in ("echo A=1 > .env", "echo A=1 >> .env.local", "cat x | tee .env"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash_secret(cmd).returncode, 2)

    def test_ordinary_commands_pass(self):
        for cmd in ("ls -la", "python -m unittest", "echo A=1 > .env.example", "git status"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash_secret(cmd).returncode, 0)

    def test_guard_log_never_contains_the_secret(self):
        proj = tempfile.mkdtemp()
        self.assertEqual(self.bash_secret(f"echo {FAKE_ANTHROPIC} > notes.txt", proj).returncode, 2)
        with open(os.path.join(proj, ".claude", "logs", "guard.log"), encoding="utf-8") as f:
            self.assertNotIn(FAKE_ANTHROPIC, f.read())


# ---------------------------------------------------------------- C4: 실패 공고 유실, C6: 상한 초과
def raw_job(
    i,
    title="Cloud Engineer Intern",
    content="&lt;p&gt;We build things on AWS using Python and SQL daily.&lt;/p&gt;",
):
    return {
        "id": i,
        "title": title,
        "absolute_url": f"https://boards.greenhouse.io/x/jobs/{i}",
        "location": {"name": "Seoul"},
        "content": content,
        "updated_at": f"2026-12-{i % 28 + 1:02d}T00:00:00Z",
    }


def fetcher(jobs):
    return lambda board, ts, log=print: [greenhouse.normalize(board, r, ts) for r in jobs]


class Scripted(LLMClient):
    provider, model = "fake", "fake-1"

    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    def complete(self, system, user, max_tokens=600):
        self.calls += 1
        r = self.replies.pop(0) if self.replies else GOOD
        if isinstance(r, Exception):
            raise r
        return LLMResult(r, 10, 5)


def run(store, llm, jobs, cap=50):
    return collector.run(["b"], store, llm, daily_cap=cap, fetch=fetcher(jobs), log=lambda m: None)


class TransientFailuresAreRetried(unittest.TestCase):
    def test_transient_error_keeps_job_pending_then_succeeds_next_run(self):
        st, llm = InMemoryStore(), Scripted([LLMError("throttled")])
        s1 = run(st, llm, [raw_job(1)])
        job = st.all()[0]
        self.assertEqual((job.status, job.attempts), ("pending", 1))
        self.assertEqual(s1["failed"], 0)
        run(st, llm, [raw_job(1)])
        self.assertEqual(st.all()[0].status, "done")

    def test_gives_up_after_max_attempts(self):
        st = InMemoryStore()
        for _ in range(collector.MAX_ATTEMPTS):
            run(st, Scripted([LLMError("throttled")] * 5), [raw_job(1)])
        job = st.all()[0]
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.attempts, collector.MAX_ATTEMPTS)

    def test_fatal_error_aborts_run_and_keeps_jobs_pending(self):
        st = InMemoryStore()
        llm = Scripted([LLMError("AccessDenied", fatal=True)])
        s = run(st, llm, [raw_job(1), raw_job(2), raw_job(3)])
        self.assertTrue(s["aborted"])
        self.assertEqual(llm.calls, 1)  # 첫 호출 실패 후 더 부르지 않는다
        self.assertEqual(len(st.by_status("pending")), 3)
        self.assertEqual(len(st.by_status("failed")), 0)

    def test_schema_violation_is_still_a_permanent_failure(self):
        st = InMemoryStore()
        run(st, Scripted(["garbage", "garbage"]), [raw_job(1)])
        self.assertEqual(st.all()[0].status, "failed")


class ProviderErrorClassification(unittest.TestCase):
    def test_anthropic_http_codes(self):
        import urllib.error

        def make(code):
            def opener(req, timeout):
                raise urllib.error.HTTPError("u", code, "x", {}, None)

            return AnthropicClient("test-key", "m", opener=opener)

        for code, fatal in (
            (401, True),
            (403, True),
            (404, True),
            (400, True),
            (429, False),
            (500, False),
            (529, False),
        ):
            with self.subTest(code=code):
                with self.assertRaises(LLMError) as ctx:
                    make(code).complete("s", "u")
                self.assertEqual(ctx.exception.fatal, fatal)

    def test_bedrock_error_codes(self):
        class Boto(Exception):
            def __init__(self, code):
                self.response = {"Error": {"Code": code}}

        class Client:
            def __init__(self, code):
                self.code = code

            def converse(self, **kw):
                raise Boto(self.code)

        for code, fatal in (
            ("AccessDeniedException", True),
            ("ValidationException", True),
            ("ResourceNotFoundException", True),
            ("ThrottlingException", False),
            ("ModelTimeoutException", False),
            ("ServiceUnavailableException", False),
        ):
            with self.subTest(code=code):
                with self.assertRaises(LLMError) as ctx:
                    BedrockClient("m", "us-east-1", client=Client(code)).complete("s", "u")
                self.assertEqual(ctx.exception.fatal, fatal)


class DailyCapIsPerCall(unittest.TestCase):
    def test_retries_cannot_exceed_the_cap(self):
        st, llm = InMemoryStore(), Scripted(["garbage"] * 40)
        run(st, llm, [raw_job(i) for i in range(10, 15)], cap=5)
        self.assertLessEqual(llm.calls, 5)  # 수정 전: 10회
        self.assertEqual(st.get_usage(collector.today()), llm.calls)

    def test_empty_content_does_not_consume_the_cap(self):
        st, llm = InMemoryStore(), Scripted([])
        run(st, llm, [raw_job(1, content="")], cap=5)
        self.assertEqual(llm.calls, 0)
        self.assertEqual(st.get_usage(collector.today()), 0)

    def test_second_run_same_day_respects_remaining_cap(self):
        st, llm = InMemoryStore(), Scripted([])
        run(st, llm, [raw_job(i) for i in range(1, 5)], cap=3)
        run(st, llm, [], cap=3)
        self.assertEqual(llm.calls, 3)  # 두 번째 실행은 남은 상한이 없어 호출하지 않는다
        self.assertEqual(len(st.by_status("pending")), 0)
        self.assertEqual(len(st.by_status("skipped")), 1)  # 한도로 못 한 공고는 이월하지 않고 건너뜀

    def test_pending_jobs_are_processed_newest_first(self):
        st, llm = InMemoryStore(), Scripted([])
        run(st, llm, [raw_job(i) for i in (1, 20, 10)], cap=1)
        done = st.by_status("done")
        self.assertEqual(len(done), 1)
        self.assertTrue(done[0].url.endswith("/20"))

    def test_try_add_usage_is_all_or_nothing(self):
        st = InMemoryStore()
        self.assertTrue(st.try_add_usage("d", 2))
        self.assertTrue(st.try_add_usage("d", 2))
        self.assertFalse(st.try_add_usage("d", 2))
        self.assertEqual(st.get_usage("d"), 2)


# ---------------------------------------------------------------- DynamoStore (가짜 테이블)
class CondFail(Exception):
    def __init__(self):
        self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeTable:
    def __init__(self, page_size=2):
        self.d, self.page_size = {}, page_size

    def get_item(self, Key, **k):
        i = self.d.get(Key["job_id"])
        return {"Item": dict(i)} if i is not None else {}

    def put_item(self, Item):
        self.d[Item["job_id"]] = dict(Item)

    def update_item(self, Key, **k):
        i = self.d.setdefault(Key["job_id"], {"job_id": Key["job_id"]})
        vals = k["ExpressionAttributeValues"]
        if "ConditionExpression" in k and i.get("count", 0) > vals[":lim"]:
            raise CondFail()
        i["count"] = i.get("count", 0) + vals[":n"]
        return {"Attributes": {"count": i["count"]}}

    def scan(self, ExclusiveStartKey=None, **k):
        keys = sorted(self.d)
        start = keys.index(ExclusiveStartKey["job_id"]) + 1 if ExclusiveStartKey else 0
        page = keys[start : start + self.page_size]
        resp = {"Items": [dict(self.d[x]) for x in page]}
        if start + self.page_size < len(keys):
            resp["LastEvaluatedKey"] = {"job_id": page[-1]}
        return resp


class DynamoStoreTests(unittest.TestCase):
    def job(self, i, status="done"):
        return Job(
            f"j{i}", "gh", "A", "T", "L", "https://x", "c", status=status, summary=["a", "b", "c"]
        )

    def test_put_get_exists_roundtrip(self):
        ds = DynamoStore("t", table=FakeTable())
        ds.put(self.job(1))
        self.assertTrue(ds.exists("j1"))
        self.assertFalse(ds.exists("nope"))
        self.assertEqual(ds.get("j1").status, "done")
        self.assertIsNone(ds.get("nope"))

    def test_scan_follows_pagination_and_hides_usage_rows(self):
        ds = DynamoStore("t", table=FakeTable(page_size=2))
        for i in range(5):
            ds.put(self.job(i))
        ds.add_usage("2026-12-12", 3)
        self.assertEqual(len(ds.all()), 5)
        self.assertEqual(ds.get_usage("2026-12-12"), 3)

    def test_try_add_usage_enforces_cap_with_condition(self):
        ds = DynamoStore("t", table=FakeTable())
        self.assertTrue(ds.try_add_usage("d", 2))
        self.assertTrue(ds.try_add_usage("d", 2))
        self.assertFalse(ds.try_add_usage("d", 2))
        self.assertEqual(ds.get_usage("d"), 2)

    def test_unexpected_dynamo_errors_are_not_swallowed(self):
        class Boom(FakeTable):
            def update_item(self, Key, **k):
                e = RuntimeError("down")
                e.response = {"Error": {"Code": "InternalServerError"}}
                raise e

        with self.assertRaises(RuntimeError):
            DynamoStore("t", table=Boom()).try_add_usage("d", 2)


if __name__ == "__main__":
    unittest.main()
