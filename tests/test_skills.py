"""프로젝트 Skills(.claude/skills/*/SKILL.md) 구조 검증.

교재 Day 8 의 'Skill 이 안 동작할 때 점검 순서'를 자동화한다: 파일 위치·이름, frontmatter 형식, 자동 호출 설정,
allowed-tools 범위. 그리고 Skill 본문이 가리키는 파일·명령 옵션이 실제 코드와 어긋나지 않는지(드리프트) 확인한다.
"""

import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "hooks"))
SKILLS_DIR = os.path.join(ROOT, ".claude", "skills")

from secret_patterns import find_secret  # noqa: E402

AWS_SKILLS = {"deploy-aws", "rollback-aws"}  # 보조 배포 대상(AWS): 계정 안전 규칙이 핵심
PAGES_SKILLS = {"deploy", "rollback"}  # 1순위 배포 대상(GitHub Pages)
EXPECTED = AWS_SKILLS | PAGES_SKILLS | {"draft-release-notes", "eval-summaries"}
SIDE_EFFECT = AWS_SKILLS | PAGES_SKILLS  # 배포·복구는 사용자가 직접 호출할 때만
ALLOWED_KEYS = {"name", "description", "disable-model-invocation", "allowed-tools"}
# Skill 이 만들어 내는 출력 경로 (아직 없을 수 있다). 입력으로 참조하는 파일(scripts/*, 다른 docs)은 계속 존재해야 한다.
OUTPUT_PREFIXES = ("docs/evaluation", "docs/releases")


def load(name):
    path = os.path.join(SKILLS_DIR, name, "SKILL.md")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    assert m, f"{name}: frontmatter(--- 두 줄)가 없다"
    meta = {}
    for line in m.group(1).split("\n"):
        assert "\t" not in line, f"{name}: YAML 들여쓰기에 탭이 있다"
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    return meta, m.group(2), text


class SkillStructure(unittest.TestCase):
    def test_all_expected_skills_exist_with_exact_filename(self):
        found = {
            d
            for d in os.listdir(SKILLS_DIR)
            if os.path.isfile(os.path.join(SKILLS_DIR, d, "SKILL.md"))
        }
        self.assertEqual(found, EXPECTED)

    def test_frontmatter_fields_and_names(self):
        for name in EXPECTED:
            with self.subTest(skill=name):
                meta, _, _ = load(name)
                self.assertTrue(
                    set(meta) <= ALLOWED_KEYS, f"알 수 없는 필드: {set(meta) - ALLOWED_KEYS}"
                )
                self.assertEqual(meta["name"], name)
                self.assertGreaterEqual(len(meta["description"]), 60)
                self.assertLessEqual(len(meta["description"]), 500)  # 너무 길면 목록에서 잘린다

    def test_description_says_what_and_when(self):
        for name in EXPECTED:
            with self.subTest(skill=name):
                desc = load(name)[0]["description"]
                self.assertTrue(
                    "호출" in desc or "라고 하" in desc,
                    "언제 쓰는지(호출 조건)가 description 에 있어야 한다",
                )

    def test_side_effect_skills_are_manual_only(self):
        for name in EXPECTED:
            with self.subTest(skill=name):
                flag = load(name)[0].get("disable-model-invocation", "false").lower()
                self.assertEqual(flag == "true", name in SIDE_EFFECT)

    def test_allowed_tools_never_grant_dangerous_commands(self):
        danger = re.compile(
            r"deploy|delete|\brb\b|\brm\b|terminate|create-|put-|\baws\b|--force|reset|push", re.I
        )
        for name in EXPECTED:
            with self.subTest(skill=name):
                tools = load(name)[0].get("allowed-tools", "")
                self.assertIsNone(danger.search(tools), f"허용 도구에 위험 명령: {tools}")

    def test_no_secrets_in_skills(self):
        for name in EXPECTED:
            with self.subTest(skill=name):
                self.assertIsNone(find_secret(load(name)[2]))


class SkillContent(unittest.TestCase):
    def test_aws_skills_enforce_account_safety(self):
        for name in AWS_SKILLS:
            with self.subTest(skill=name):
                body = load(name)[1]
                for needle in (
                    "--profile",
                    "joblens-lab",
                    "joblens-personal",
                    "AskUserQuestion",
                    "## 하지 말 것",
                    "우회",
                ):
                    self.assertIn(needle, body)
                self.assertIn("$ARGUMENTS", body)
                self.assertRegex(body, r"삭제")  # 삭제 금지를 명시

    def test_every_account_command_in_aws_skills_carries_a_profile(self):
        """문구 존재가 아니라 '명령 단위'로 검사한다: 계정에 접근하는 모든 명령(코드 블록·인라인)에 --profile 이 있어야 한다."""
        account_cmd = re.compile(
            r"^(sam deploy|aws (sts|cloudformation|s3|lambda|logs|ssm|bedrock)\b)"
        )
        for name in AWS_SKILLS:
            body = load(name)[1]
            body = re.sub(r"\\\n\s*", " ", body)  # 줄이음(\) 으로 이어진 명령을 한 줄로
            candidates = re.findall(r"`([^`\n]+)`", body)  # 인라인 코드
            candidates += [
                m.strip() for m in re.findall(r"(?m)^\s{0,8}(sam deploy .*|aws .*)$", body)
            ]  # 코드 블록·목록 속 명령
            checked = [c for c in candidates if account_cmd.match(c.strip())]
            self.assertTrue(checked, f"{name}: 검사할 계정 명령이 없다 (테스트가 무의미해짐)")
            for c in checked:
                with self.subTest(skill=name, cmd=c[:60]):
                    self.assertIn("--profile", c)

    def test_deploy_aws_never_instructs_destructive_flags(self):
        body = load("deploy-aws")[1]
        self.assertNotRegex(
            body, r"--delete\s+s3|s3 sync .*--delete(?!\s*[`'\"])"
        )  # 사용 지시가 없어야 한다 (금지 문구만 허용)
        self.assertIn("--delete", body)  # 금지한다는 문구는 있어야 한다

    def test_pages_skills_gate_on_approval_and_forbid_destructive_git(self):
        for name in PAGES_SKILLS:
            with self.subTest(skill=name):
                body = load(name)[1]
                for needle in (
                    "AskUserQuestion",
                    "## 하지 말 것",
                    "우회",
                    "강제 push",
                    "data",
                    "$ARGUMENTS",
                ):
                    self.assertIn(needle, body)
                # 절차(사용 지시)에 위험 명령이 없어야 한다. 금지 문구는 '하지 말 것' 절에만 허용
                procedure = body.split("## 하지 말 것")[0]
                for cmd in re.findall(r"`([^`\n]+)`", procedure):
                    with self.subTest(cmd=cmd):
                        self.assertNotRegex(cmd, r"push\s+(-f|--force|origin\s+\+)")
                        self.assertNotRegex(cmd, r"reset\s+--hard|clean\s+-f|repo\s+delete|--body")

    def test_pages_skills_never_mention_aws_commands_or_profiles(self):
        for name in PAGES_SKILLS:
            with self.subTest(skill=name):
                self.assertNotRegex(load(name)[1], r"sam (deploy|build)|aws (s3|cloudformation)")

    def test_deploy_pages_checks_mock_and_body_and_secret_name_only(self):
        body = load("deploy")[1]
        for needle in ("mock", "content", "GEMINI_API_KEY", "공개"):
            self.assertIn(needle, body)
        self.assertIn("값은 묻지도", body)

    def test_rollback_pages_warns_state_is_not_reverted(self):
        body = load("rollback")[1]
        self.assertIn("되돌려지지 않는다", body)
        self.assertIn("git revert", body)

    def test_every_skill_has_a_prohibitions_or_principles_section(self):
        for name in EXPECTED:
            with self.subTest(skill=name):
                body = load(name)[1]
                self.assertTrue(
                    "## 하지 말 것" in body or "## 규칙" in body or "## 지켜야 할 원칙" in body
                )

    def test_eval_skill_forbids_self_grading_and_mock(self):
        body = load("eval-summaries")[1]
        self.assertIn("mock", body)
        self.assertIn("사람이 한다", body)
        self.assertIn("5건 미만", body)

    def test_referenced_repo_paths_exist(self):
        for name in EXPECTED:
            body = load(name)[1]
            for ref in set(re.findall(r"(?:scripts|docs)/[\w\-./]+", body)):
                ref = ref.rstrip(".")
                if "<" in ref or "*" in ref or ref.startswith(OUTPUT_PREFIXES):
                    continue
                with self.subTest(skill=name, ref=ref):
                    self.assertTrue(
                        os.path.exists(os.path.join(ROOT, ref)),
                        f"{name}: 없는 경로를 가리킨다 {ref}",
                    )


class SkillCommandDrift(unittest.TestCase):
    """Skill 이 안내하는 명령 옵션이 실제 CLI 에 있는지 (코드가 바뀌었는데 Skill 이 낡는 것을 막는다)."""

    def help_text(self, script, *args):
        p = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", script), *args, "--help"],
            capture_output=True,
            timeout=60,
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        )
        return p.stdout.decode("utf-8", "replace")

    def flags_used(self, body, script):
        flags = set()
        for line in body.split("\n"):
            if f"scripts/{script}" in line:
                flags |= set(re.findall(r"--[a-z][a-z\-]*", line))
        return flags

    def test_eval_summaries_flags_exist(self):
        body = load("eval-summaries")[1]
        used = self.flags_used(body, "eval_summaries.py")
        self.assertTrue(used)
        helps = self.help_text("eval_summaries.py", "sample") + self.help_text(
            "eval_summaries.py", "report"
        )
        for flag in used:
            self.assertIn(flag, helps, f"eval-summaries Skill 이 없는 옵션을 안내한다: {flag}")

    def test_local_collect_flags_exist(self):
        body = load("eval-summaries")[1]
        used = self.flags_used(body, "local.py")
        helps = self.help_text("local.py", "collect")
        for flag in used:
            self.assertIn(flag, helps, f"local.py 에 없는 옵션: {flag}")


if __name__ == "__main__":
    unittest.main()
