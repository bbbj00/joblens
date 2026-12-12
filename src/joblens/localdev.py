"""로컬 개발 환경: AWS 없이 API + 웹을 한 포트로 띄우고, 메일은 파일로 저장한다.

배포 환경과의 대응:
    FileStore  <->  DynamoStore        (같은 인터페이스)
    FileOutbox <->  boto3 SES client   (send_email 시그니처 동일)
    LocalHandler <-> API Gateway + S3/CloudFront
핵심 로직(collector, summarizer, api.handle, notifier.run)은 배포 코드와 동일하다.
"""

import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from joblens import api

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".ico": "image/x-icon",
}


class FileOutbox:
    """SES 대용: 보낼 메일을 outbox 폴더에 텍스트 파일로 저장한다."""

    def __init__(self, directory: str):
        self.directory = directory

    def send_email(self, **kw):
        os.makedirs(self.directory, exist_ok=True)
        name = time.strftime("%Y%m%d-%H%M%S") + ".txt"
        msg = kw["Message"]
        text = (
            f"From: {kw['Source']}\nTo: {', '.join(kw['Destination']['ToAddresses'])}\n"
            f"Subject: {msg['Subject']['Data']}\n\n{msg['Body']['Text']['Data']}\n"
        )
        path = os.path.join(self.directory, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return {"path": path}


def to_event(path: str, query: dict) -> dict:
    """HTTP 요청을 API Gateway HTTP API v2 이벤트 형태로 바꾼다."""
    q = {k: v[0] for k, v in query.items()}
    m = re.fullmatch(r"/jobs/([A-Za-z0-9_\-]+)", path)
    if m:
        return {
            "routeKey": "GET /jobs/{id}",
            "pathParameters": {"id": m.group(1)},
            "queryStringParameters": q,
        }
    return {"routeKey": f"GET {path}", "queryStringParameters": q}


def make_handler(store, web_dir: str):
    web_root = os.path.realpath(web_dir)

    class LocalHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # 조용히
            pass

        def _send(self, status, body: bytes, ctype: str, extra=None):
            self.send_response(status)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(body)))
            self.send_header("cache-control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            path = u.path
            if path in ("/jobs", "/tags", "/health") or path.startswith("/jobs/"):
                r = api.handle(to_event(path, parse_qs(u.query)), store)
                self._send(r["statusCode"], r["body"].encode("utf-8"), r["headers"]["content-type"])
                return
            if path == "/config.json":  # 같은 출처이므로 apiBase 는 빈 문자열
                self._send(200, b'{"apiBase": ""}', CONTENT_TYPES[".json"])
                return
            rel = "index.html" if path in ("", "/") else path.lstrip("/")
            full = os.path.realpath(os.path.join(web_root, rel))
            ext = os.path.splitext(full)[1].lower()
            inside = full == web_root or full.startswith(web_root + os.sep)  # 경로 이탈(../) 차단
            if not inside or ext not in CONTENT_TYPES or not os.path.isfile(full):
                self._send(404, b'{"error": "not_found"}', CONTENT_TYPES[".json"])
                return
            with open(full, "rb") as f:
                self._send(200, f.read(), CONTENT_TYPES[ext])

    return LocalHandler


def make_server(store, web_dir: str, port: int = 8000) -> ThreadingHTTPServer:
    """127.0.0.1 에만 바인딩한다 (외부 접근 차단)."""
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(store, web_dir))
