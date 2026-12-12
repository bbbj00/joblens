#!/usr/bin/env python3
"""Stop H5: 테스트가 통과하지 않으면 Claude가 응답을 끝내지 못하게 막는다.

- stop_hook_active 가 true 면(이미 한 번 되돌려 보낸 뒤) 무한 루프를 피해 종료를 허용한다.
- 긴급 우회: 환경변수 JOBLENS_SKIP_STOP_HOOK=1
"""
import os
import subprocess
import sys

from _common import project_dir, read_payload, write_log

payload = read_payload()

if os.environ.get("JOBLENS_SKIP_STOP_HOOK") == "1":
    sys.exit(0)

root = project_dir()
tests_dir = os.path.join(root, "tests")
if not os.path.isdir(tests_dir):
    sys.exit(0)

env = dict(os.environ)
env["PYTHONPATH"] = os.pathsep.join([os.path.join(root, "src"), env.get("PYTHONPATH", "")])

try:
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=50,
    )
except subprocess.TimeoutExpired:
    print("[require_green_tests] 테스트가 50초를 넘어 건너뜁니다.", file=sys.stderr)
    sys.exit(0)

if result.returncode == 0:
    sys.exit(0)

if payload.get("stop_hook_active"):
    write_log("guard.log", "Stop 훅: 테스트 실패 상태지만 루프 방지로 종료 허용")
    print(
        "[require_green_tests] 테스트가 여전히 실패하지만, 무한 루프를 피하기 위해 이번에는 종료를 허용합니다.",
        file=sys.stderr,
    )
    sys.exit(0)

write_log("guard.log", "Stop 훅: 테스트 실패로 종료 차단")
print(
    "테스트가 실패한 상태라 작업을 끝낼 수 없습니다.\n"
    "실패한 테스트를 고친 뒤에 마무리하세요.\n\n" + result.stderr[-1500:],
    file=sys.stderr,
)
sys.exit(2)
