#!/usr/bin/env python3
"""PostToolUse(Edit|Write) H4: 변경 감사 로그 + .py 파일 자동 포맷(black이 있을 때)."""
import json
import os
import subprocess
import sys

from _common import read_payload, write_log

payload = read_payload()
ti = payload.get("tool_input") or {}
path = ti.get("file_path") or ti.get("path") or ""
tool = payload.get("tool_name", "?")

if not path:
    sys.exit(0)

write_log("audit.log", json.dumps({"tool": tool, "file": path}, ensure_ascii=False))

if path.endswith(".py") and os.path.isfile(path):
    try:
        r = subprocess.run(
            [sys.executable, "-m", "black", "-q", "--line-length", "100", path],
            capture_output=True,
            text=True,
            timeout=25,
        )
        if r.returncode == 0:
            write_log("format.log", f"black OK {path}")
            print(f"[hook] black 적용: {path}", file=sys.stderr)
        else:
            write_log("format.log", f"black 건너뜀/실패 {path}: {r.stderr.strip()[:200]}")
    except (OSError, subprocess.SubprocessError):
        pass

sys.exit(0)
