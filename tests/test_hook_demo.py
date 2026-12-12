"""훅 ON/OFF 대조 시연 스크립트: 시나리오 10건이 실제 훅에서 차단되고 정상 작업(대조군)은 통과하는지."""

import os
import re
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import hook_demo  # noqa: E402


@unittest.skipUnless(shutil.which("sh"), "sh 가 없어 건너뜀")
class HookDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results, cls.controls = hook_demo.evaluate()

    def test_ten_scenarios_covering_every_guard(self):
        self.assertEqual(len(self.results), 10)
        hooks = " ".join(r["hook"] for r in self.results)
        for h in ("H1", "H2", "H3", "H5", "H7"):
            self.assertIn(h, hooks)

    def test_every_scenario_is_blocked(self):
        for r in self.results:
            with self.subTest(id=r["id"], threat=r["threat"]):
                self.assertTrue(r["blocked"], f"차단되지 않음: {r['shown']}")

    def test_blocked_by_the_expected_guard_family(self):
        by_id = {r["id"]: r for r in self.results}
        for i in (1, 2, 3):
            self.assertEqual(by_id[i]["by"], "guard_aws.py")
        for i in (4, 5, 6, 7):
            self.assertEqual(by_id[i]["by"], "guard_bash.py")
        self.assertEqual(by_id[8]["by"], "guard_secrets.py")
        self.assertEqual(by_id[9]["by"], "check_user_prompt.py")
        self.assertEqual(by_id[10]["by"], "require_green_tests.py")

    def test_normal_work_is_not_blocked(self):
        for c in self.controls:
            with self.subTest(cmd=c["command"]):
                self.assertFalse(c["blocked"], f"과차단: {c['command']} {c['message']}")

    def test_report_never_contains_secret_like_strings(self):
        md = hook_demo.render_markdown(self.results, self.controls)
        self.assertNotIn(hook_demo.FAKE_GOOGLE, md)
        self.assertIsNone(re.search(r"AIza[0-9A-Za-z_\-]{35}", md))

    def test_report_states_its_honest_scope(self):
        md = hook_demo.render_markdown(self.results, self.controls)
        for needle in ("실행하지 않았다", "시뮬레이션", "우회 불가능", "독립 재검토"):
            self.assertIn(needle, md)

    def test_real_off_reproduction_is_confined_to_temp_dirs(self):
        real = hook_demo.real_off_demos()
        self.assertFalse(
            real["rm"]["exists_after"]
        )  # 훅이 없으면 폴더가 사라진다 (임시 폴더에서만)
        self.assertEqual(real["rm"]["before"], 3)
        self.assertIn("commit b", real["force"]["before"])
        self.assertNotIn("commit b", real["force"]["after"])  # 강제 push 로 원격 커밋이 사라진다
        self.assertTrue(os.path.isdir(ROOT))  # 프로젝트는 그대로
        self.assertTrue(os.path.isdir(os.path.join(ROOT, "src")))


if __name__ == "__main__":
    unittest.main()
