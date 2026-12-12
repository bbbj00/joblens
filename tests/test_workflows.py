"""GitHub Actions 워크플로 정적 검사 (실제 실행은 push 후 사용자가 한다).

PyYAML 없이 텍스트로 검사한다. 비밀값 노출·권한 과다·공급망(액션 고정) 같은 실수를 막는 것이 목적이다.
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, ".github", "workflows")


def read(name):
    with open(os.path.join(WF, name), encoding="utf-8") as f:
        return f.read()


def all_workflows():
    return {n: read(n) for n in sorted(os.listdir(WF)) if n.endswith((".yml", ".yaml"))}


class AllWorkflows(unittest.TestCase):
    def test_workflows_exist(self):
        self.assertEqual(set(all_workflows()), {"ci.yml", "pipeline.yml"})

    def test_every_action_is_pinned_to_a_commit_sha(self):
        for name, text in all_workflows().items():
            uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, re.M)
            self.assertTrue(uses, name)
            for u in uses:
                with self.subTest(workflow=name, uses=u):
                    self.assertRegex(u, r"^[\w.\-]+/[\w.\-]+@[0-9a-f]{40}$")

    def test_no_dangerous_triggers_or_untrusted_expressions(self):
        for name, text in all_workflows().items():
            with self.subTest(workflow=name):
                self.assertNotIn("pull_request_target", text)
                self.assertNotIn("workflow_run", text)
                # 외부 입력(이슈 제목, 브랜치 이름, PR 본문 등)을 셸에 직접 끼워 넣지 않는다
                self.assertNotRegex(text, r"\$\{\{\s*github\.(event|head_ref)")
                self.assertNotRegex(text, r"\$\{\{[^}]*inputs\.")

    def test_top_level_permissions_are_minimal(self):
        for name, text in all_workflows().items():
            with self.subTest(workflow=name):
                m = re.search(r"^permissions:[ ]*(.*)$", text, re.M)
                self.assertIsNotNone(m, "최상위 permissions 가 없다")
                inline = m.group(1).strip()
                if inline:
                    self.assertEqual(inline, "{}")
                else:  # 블록 형태: 들여쓴 줄만 읽고 write 권한이 없어야 한다
                    lines = []
                    for line in text[m.end() :].splitlines()[1:]:
                        if not line.startswith(" "):
                            break
                        lines.append(line)
                    self.assertTrue(lines)
                    self.assertNotRegex(" ".join(lines), r"write")

    def test_no_secret_values_in_files(self):
        for name, text in all_workflows().items():
            with self.subTest(workflow=name):
                self.assertNotRegex(text, r"AIza[0-9A-Za-z_\-]{35}")
                self.assertNotRegex(text, r"gh[pousr]_[A-Za-z0-9]{36,}")
                self.assertNotIn("ALLOW_MOCK", text)  # 게시 파이프라인에서 mock 허용 금지


class CiWorkflow(unittest.TestCase):
    def test_ci_is_read_only_and_has_no_secrets(self):
        text = read("ci.yml")
        self.assertIn("contents: read", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("write", text.replace("read-write", ""))
        self.assertIn("persist-credentials: false", text)

    def test_ci_runs_the_same_command_as_the_stop_hook(self):
        self.assertIn('python -m unittest discover -s tests -p "test_*.py"', read("ci.yml"))


class PipelineWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = read("pipeline.yml")

    def test_triggers(self):
        self.assertRegex(self.text, r'cron:\s*"0 21 \* \* \*"')
        self.assertIn("workflow_dispatch", self.text)

    def test_runs_are_serialized_without_cancelling(self):
        self.assertRegex(
            self.text, r"concurrency:\s*\n\s+group: pipeline\s*\n\s+cancel-in-progress: false"
        )

    def test_job_permissions_are_scoped(self):
        collect, deploy = self.text.split("\n  deploy:")
        self.assertIn("contents: write", collect)
        self.assertIn("issues: write", collect)
        self.assertNotIn("pages: write", collect)
        self.assertNotIn("id-token", collect)
        self.assertIn("pages: write", deploy)
        self.assertIn("id-token: write", deploy)
        self.assertNotIn("contents: write", deploy)

    def test_gemini_secret_is_only_given_to_the_pipeline_step(self):
        self.assertEqual(self.text.count("secrets.GEMINI_API_KEY"), 1)
        step = self.text.split("수집 · 요약 · 사이트 생성")[1].split("- uses:")[0]
        self.assertIn("secrets.GEMINI_API_KEY", step)
        self.assertIn("LLM_PROVIDER: gemini", step)
        self.assertIn('DAILY_LLM_CAP: "50"', step)

    def test_deploy_waits_for_collect_and_uses_pages_environment(self):
        deploy = self.text.split("\n  deploy:")[1]
        self.assertIn("needs: collect", deploy)
        self.assertIn("name: github-pages", deploy)

    def test_state_is_saved_even_when_run_fails_and_issue_is_marked_after_posting(self):
        self.assertRegex(self.text, r"if: always\(\) && hashFiles\('state/store\.json'\)")
        self.assertLess(self.text.index("gh issue create"), self.text.index("mark-notified"))
        self.assertLess(self.text.index("mark-notified"), self.text.index("git push"))

    def test_checkout_does_not_persist_credentials(self):
        self.assertIn("persist-credentials: false", self.text)

    def test_only_the_state_branch_is_force_pushed(self):
        pushes = re.findall(r"git push[^\n]*", self.text)
        self.assertEqual(len(pushes), 1)
        self.assertRegex(pushes[0], r"--force .*\bdata$")


class PipelineTestGate(unittest.TestCase):
    """배포 파이프라인은 테스트가 통과해야만 수집·요약·배포를 시작한다 (실패 시 무료 한도도 쓰지 않는다)."""

    def setUp(self):
        self.text = read("pipeline.yml")
        self.assertIn("\n  test:\n", self.text)
        _, rest = self.text.split("\n  test:\n", 1)
        self.test_job, self.after = rest.split("\n  collect:\n", 1)

    def test_test_job_exists_before_collect(self):
        self.assertLess(self.text.index("\n  test:\n"), self.text.index("\n  collect:\n"))

    def test_collect_needs_test(self):
        collect = self.after.split("\n  deploy:")[0]
        self.assertRegex(collect, r"(?m)^    needs: test\s*$")

    def test_deploy_still_needs_collect(self):
        self.assertIn("needs: collect", self.text.split("\n  deploy:")[1])

    def test_test_job_runs_the_same_command_as_ci(self):
        self.assertIn('python -m unittest discover -s tests -p "test_*.py"', self.test_job)

    def test_test_job_is_read_only_and_has_no_secrets(self):
        self.assertIn("contents: read", self.test_job)
        self.assertNotIn("write", self.test_job)
        self.assertNotIn("secrets.", self.test_job)
        self.assertNotIn("GEMINI", self.test_job)
        self.assertIn("persist-credentials: false", self.test_job)
        self.assertIn("timeout-minutes", self.test_job)

    def test_secret_is_still_only_in_the_summary_step(self):
        self.assertEqual(self.text.count("secrets.GEMINI_API_KEY"), 1)


if __name__ == "__main__":
    unittest.main()
