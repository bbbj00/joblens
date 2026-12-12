#!/usr/bin/env python3
"""UserPromptSubmit H6: 프롬프트마다 프로젝트 상태 메모를 컨텍스트로 주입한다.

모델이 스스로 알 수 없는 '운영 상태'(배포 여부, 예산, 현재 단계)를 매번 알려 준다.
상태는 .claude/status.md 한 파일에서 읽는다 (사람이나 Skill 이 갱신).
"""
import os
import sys

from _common import project_dir, read_payload

read_payload()  # stdin 소비

note = os.path.join(project_dir(), ".claude", "status.md")
if os.path.isfile(note):
    with open(note, encoding="utf-8") as f:
        body = " | ".join(line.strip() for line in f if line.strip() and not line.startswith("#"))
    print(f"[JobLens 상태] {body[:600]}")
else:
    print("[JobLens 상태] .claude/status.md 없음")
sys.exit(0)
