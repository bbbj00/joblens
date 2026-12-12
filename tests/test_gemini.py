"""Gemini 클라이언트, 새 비밀값 패턴, gh 위험 명령 가드 테스트."""

import json
import os
import sys
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, ".claude", "hooks"))

from test_hooks import bash, run_hook  # noqa: E402

from joblens.llm import factory  # noqa: E402
from joblens.llm.base import LLMError  # noqa: E402
from joblens.llm.gemini_client import (
    DEFAULT_MODEL,
    FATAL_HTTP,
    MIN_OUTPUT_TOKENS,
    GeminiClient,
)  # noqa: E402
from secret_patterns import find_secret, mask  # noqa: E402

# 가짜 키: 정규식을 이 파일이 직접 만족하지 않도록 조각내어 조립한다
FAKE_GOOGLE = "AI" + "za" + "SyA" + "x" * 32
FAKE_PAT = "github_" + "pat_" + "A" * 30


class Resp:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


OK = {
    "candidates": [{"content": {"parts": [{"text": '{"summary": ["가","나","다"]}'}]}}],
    "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 7},
}


class GeminiClientTests(unittest.TestCase):
    def test_parses_text_and_usage(self):
        c = GeminiClient("test-key", opener=lambda req, timeout: Resp(OK))
        r = c.complete("sys", "user")
        self.assertIn("summary", r.text)
        self.assertEqual((r.input_tokens, r.output_tokens), (11, 7))

    def test_key_is_sent_in_header_not_in_url(self):
        seen = {}

        def opener(req, timeout):
            seen["url"], seen["headers"], seen["body"] = (
                req.full_url,
                dict(req.header_items()),
                json.loads(req.data),
            )
            return Resp(OK)

        GeminiClient("secret-key-value", "my-model", opener=opener).complete(
            "SYS", "USER", max_tokens=50
        )
        self.assertNotIn("secret-key-value", seen["url"])
        self.assertEqual(seen["headers"].get("X-goog-api-key"), "secret-key-value")
        self.assertIn("my-model", seen["url"])
        gen = seen["body"]["generationConfig"]
        self.assertEqual(gen["responseMimeType"], "application/json")
        self.assertGreaterEqual(
            gen["maxOutputTokens"], MIN_OUTPUT_TOKENS
        )  # 너무 작은 값으로 JSON 이 잘리지 않게
        self.assertEqual(seen["body"]["systemInstruction"]["parts"][0]["text"], "SYS")

    def test_http_error_classification_and_no_key_leak(self):
        def make(code):
            def opener(req, timeout):
                raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)

            return GeminiClient("test-key-123", opener=opener)

        for code in (400, 401, 403, 404, 429, 500, 503):
            with self.subTest(code=code):
                with self.assertRaises(LLMError) as ctx:
                    make(code).complete("s", "u")
                self.assertEqual(ctx.exception.fatal, code in FATAL_HTTP)
                self.assertNotIn("test-key-123", str(ctx.exception))

    def test_error_reason_is_included_but_key_is_masked(self):
        import io

        body = json.dumps(
            {"error": {"status": "INVALID_ARGUMENT", "message": "API key not valid: test-key-123 retry"}}
        ).encode()

        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 400, "x", {}, io.BytesIO(body))

        with self.assertRaises(LLMError) as ctx:
            GeminiClient("test-key-123", opener=opener).complete("s", "u")
        msg = str(ctx.exception)
        self.assertIn("INVALID_ARGUMENT", msg)
        self.assertIn("API key not valid", msg)
        self.assertNotIn("test-key-123", msg)
        self.assertTrue(ctx.exception.fatal)

    def test_rate_limit_is_transient_not_fatal(self):
        self.assertNotIn(429, FATAL_HTTP)

    def test_network_errors_are_transient(self):
        def opener(req, timeout):
            raise urllib.error.URLError("down")

        with self.assertRaises(LLMError) as ctx:
            GeminiClient("k", opener=opener).complete("s", "u")
        self.assertFalse(ctx.exception.fatal)

    def test_blocked_or_empty_response_yields_empty_text_for_schema_failure(self):
        r = GeminiClient(
            "k", opener=lambda req, timeout: Resp({"promptFeedback": {"blockReason": "SAFETY"}})
        ).complete("s", "u")
        self.assertEqual(r.text, "")

    def test_missing_key_is_fatal(self):
        with self.assertRaises(LLMError) as ctx:
            GeminiClient("")
        self.assertTrue(ctx.exception.fatal)

    def test_factory_uses_env_key_and_model(self):
        c = factory.get_client(
            {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "k", "GEMINI_MODEL": "m-x"}
        )
        self.assertEqual((c.provider, c.model), ("gemini", "m-x"))
        self.assertEqual(
            factory.get_client({"GEMINI_API_KEY": "k"}).model, DEFAULT_MODEL
        )  # 빈 모델이면 기본값

    def test_factory_missing_key_is_fatal(self):
        with self.assertRaises(LLMError) as ctx:
            factory.get_client({"LLM_PROVIDER": "gemini"})
        self.assertTrue(ctx.exception.fatal)


class NewSecretPatterns(unittest.TestCase):
    def test_google_and_github_pat_detected_and_masked(self):
        for secret in (FAKE_GOOGLE, FAKE_PAT):
            with self.subTest(secret=secret[:8]):
                self.assertIsNotNone(find_secret(f"key = {secret}"))
                self.assertNotIn(secret, mask(f"echo {secret}"))


class GhGuard(unittest.TestCase):
    BLOCK = [
        "gh repo delete me/joblens --yes",
        "gh repo archive me/joblens",
        "gh release delete v1",
        "gh secret delete GEMINI_API_KEY",
        "gh auth token",
        "gh secret set GEMINI_API_KEY --body abc123",
        "gh secret set GEMINI_API_KEY -b abc123",
        "gh api -X DELETE /repos/me/joblens",
        "gh api --method DELETE /repos/me/joblens",
        "sudo gh repo delete me/x",
    ]
    ALLOW = [
        "gh run list",
        "gh run watch",
        "gh workflow run pipeline.yml",
        "gh secret set GEMINI_API_KEY < key.txt",
        "gh secret list",
        "gh issue create --title t --body-file digest.md",
        "gh api /repos/me/joblens/pages",
        'git commit -m "docs: gh repo delete 는 막힌다"',
    ]

    def test_dangerous_gh_blocked(self):
        for cmd in self.BLOCK:
            with self.subTest(cmd=cmd):
                self.assertEqual(run_hook("guard_bash.py", bash(cmd)).returncode, 2)

    def test_normal_gh_allowed(self):
        for cmd in self.ALLOW:
            with self.subTest(cmd=cmd):
                p = run_hook("guard_bash.py", bash(cmd))
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_secret_key_on_command_line_is_blocked_by_secret_guard(self):
        p = run_hook("guard_secrets.py", bash(f"echo {FAKE_GOOGLE} > notes.txt"))
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
