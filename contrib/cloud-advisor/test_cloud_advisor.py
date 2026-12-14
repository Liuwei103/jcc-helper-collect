"""Offline regression suite: python -m unittest -v test_cloud_advisor

No provider or private data is used. Optional TLS integration fixture requires the openssl CLI.
"""
import http.client
import json
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import cloud_advisor as cloud
try:
    import cv2  # noqa: F401
except ModuleNotFoundError:
    # OCR is not run by these routes; let the offline suite run on lightweight Linux CI.
    sys.modules["cv2"] = types.ModuleType("cv2")
import server

CFG = {"provider": "openai", "model": "demo-model", "api_key": "offline-fake-test-key"}
BOARD = {"summary": "3-2 等级6；金币50；已有棋子：凯南"}
TEXT = "暂时存钱，下回合看商店。"
CHAT = {"choices": [{"message": {"reasoning_content": "NEVER RETURN THIS", "content": TEXT}}]}
RESPONSES = {"status": "completed", "output": [
    {"type": "reasoning", "content": [{"type": "text", "text": "NEVER RETURN THIS"}]},
    {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": TEXT}]}]}


class LocalAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = server.Server(("127.0.0.1", 0), server.Handler)
        cls.origin = "http://127.0.0.1:%s" % cls.app.server_port
        threading.Thread(target=cls.app.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.app.server_close()

    def post(self, cfg=CFG, board=BOARD, path="/api/cloud-recommend", raw=None, headers=None):
        h = {"Origin": self.origin, "Content-Type": "application/json; charset=UTF-8"}
        h.update(headers or {})
        body = {"config": cfg}
        if board is not None:
            body["state"] = board
        payload = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode()
        conn = http.client.HTTPConnection(*self.app.server_address, timeout=5)
        try:
            conn.request("POST", path, payload, {k: v for k, v in h.items() if v is not None})
            response = conn.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            wire = response.read().decode()
            self.assertNotIn(CFG["api_key"], wire)
            self.assertNotIn("NEVER RETURN THIS", wire)
            data = json.loads(wire)
            self.assertEqual(data["ok"], response.status == 200)
            self.assertEqual(set(data), {"ok", "text"} if data["ok"] else {"ok", "error"})
            return response.status, data
        finally:
            conn.close()

    def test_compatible_routes(self):
        for cfg, expected, response in [
            (CFG, ("api.openai.com", 443, "/v1/chat/completions"), CHAT),
            (dict(CFG, provider="deepseek"), ("api.deepseek.com", 443, "/chat/completions"), CHAT),
            (dict(CFG, provider="deepseek", base_url="https://api.deepseek.com/v1/"),
             ("api.deepseek.com", 443, "/v1/chat/completions"), CHAT),
            (dict(CFG, provider="custom", base_url="https://edge.example:4433/sub/v1/chat/completions"),
             ("edge.example", 4433, "/sub/v1/chat/completions"), CHAT),
            (dict(CFG, api_style="responses"), ("api.openai.com", 443, "/v1/responses"), RESPONSES),
            (dict(CFG, provider="custom", base_url="https://edge.example/v1/responses/", api_style="responses"),
             ("edge.example", 443, "/v1/responses"), RESPONSES),
        ]:
            with self.subTest(expected=expected), patch.object(cloud, "_post", return_value=response) as upstream:
                self.assertEqual(self.post(cfg), (200, {"ok": True, "text": TEXT}))
                upstream.assert_called_once()
                target, key, body, _ = upstream.call_args.args
                self.assertEqual(target, expected)
                self.assertEqual(key, CFG["api_key"])
                self.assertEqual(body["model"], cfg["model"])
                self.assertNotIn(key, json.dumps(body))
                if cfg.get("api_style") == "responses":
                    self.assertEqual(body["input"], BOARD["summary"])
                    self.assertFalse(body["store"])
                else:
                    self.assertEqual(body["messages"][1], {"role": "user", "content": BOARD["summary"]})
                    if cfg["provider"] == "deepseek":
                        self.assertEqual(body["thinking"], {"type": "disabled"})

    def test_test_request_has_no_board(self):
        with patch.object(cloud, "_post", return_value=CHAT) as upstream:
            for board in (None, BOARD):
                status, answer = self.post(board=board, path="/api/cloud-test")
                self.assertEqual(status, 200)
                self.assertNotIn(TEXT, answer["text"])
                self.assertNotIn(BOARD["summary"], json.dumps(upstream.call_args.args[2], ensure_ascii=False))

    def test_origin_and_mime(self):
        with patch.object(cloud, "_post") as upstream:
            for headers, expect in [
                ({"Origin": "https://example.com"}, 403), ({"Origin": None}, 403),
                ({"Origin": "null"}, 403), ({"Origin": "http://127.0.0.1:1"}, 403),
                ({"Origin": "http://example.com", "Host": "example.com"}, 403),
                ({"Host": "localhost:1"}, 403), ({"Sec-Fetch-Site": "cross-site"}, 403),
                ({"Content-Type": "text/plain"}, 415), ({"Content-Type": None}, 415),
                ({"Transfer-Encoding": "chunked"}, 400), ({"Content-Length": "x"}, 400),
                ({"Content-Length": "69000"}, 413),
            ]:
                self.assertEqual(self.post(headers=headers)[0], expect)
            upstream.assert_not_called()

    def test_invalid_input(self):
        with patch.object(cloud, "_post") as upstream:
            for raw in (b"not JSON", b"\xff", b"{}", b"[]", b'{"config":false}'):
                self.assertEqual(self.post(raw=raw)[0], 400)
            for cfg in [dict(CFG, api_key=""), dict(CFG, model=""), dict(CFG, api_key="abc\r\nfoo"), dict(CFG, api_style=1),
                        dict(CFG, provider="typo"), dict(CFG, provider="deepseek", api_style="responses"),
                        dict(CFG, base_url="https://wrong.example"), dict(CFG, base_url="https://api.openai.com:9000/"),
                        dict(CFG, base_url="https://api.openai.com/v1/responses")]:
                self.assertEqual(self.post(cfg)[0], 400)
            for url in ("", "http://remote.example", "https://user:secret@example.com", "https://example.com:0",
                        "https://example.com/?key=value", "https://x.test/../v1", "https://x.test/%2Fevil"):
                self.assertEqual(self.post(dict(CFG, provider="custom", base_url=url))[0], 400)
            for board in (None, {}, dict(BOARD, rawOCR="anything"), {"summary": ["a"]}, {"summary": "https://private"},
                          {"summary": "data:image/png;base64,AAAA"}, {"summary": "人" * 8001}, {"summary": ""}):
                self.assertEqual(self.post(board=board)[0], 400)
            upstream.assert_not_called()

    def test_private_reserved_and_mixed_dns(self):
        for ip in ("0.0.0.0", "127.0.0.1", "10.0.0.2", "100.64.0.1", "169.254.169.254", "192.168.1.1",
                   "192.0.2.1", "198.18.0.4", "224.0.0.1", "255.255.255.255", "::1", "fc00::1", "fe80::1",
                   "ff02::1", "::ffff:127.0.0.1", "64:ff9b::a00:1", "2002:a00:1::1"):
            dns = [(socket.AF_INET, 1, 6, "", ("8.8.8.8", 443)), (socket.AF_INET6 if ":" in ip else socket.AF_INET, 1, 6, "", (ip, 443))]
            with self.subTest(ip=ip), patch.object(socket, "getaddrinfo", return_value=dns), self.assertRaises(cloud.AdviceError):
                cloud._addresses("demo.test", 443)

    def test_no_raw_error_or_reasoning(self):
        for data in ({"error": CFG["api_key"]}, {"choices": []}, {"choices": [{"message": {"content": CFG["api_key"]}}]},
                     {"choices": [{"message": {"reasoning_content": "NEVER RETURN THIS"}}]},
                     {"choices": [{"message": {"content": "partial"}, "finish_reason": "length"}]}, [1], None):
            with patch.object(cloud, "_post", return_value=data):
                self.assertEqual(self.post()[0], 502)
        with patch.object(cloud, "_post", side_effect=OSError(CFG["api_key"])):
            self.assertEqual(self.post()[0], 502)

    def test_hard_timeout(self):
        with patch.object(cloud, "_post", side_effect=lambda *a: time.sleep(0.25)), patch.object(cloud, "TIMEOUT", 0.05):
            self.assertEqual(self.post()[0], 504)

    @unittest.skipUnless(shutil.which("openssl"), "Optional: openssl used for ephemeral TLS fixture")
    def test_tls_protocol_with_pinned_loopback_fixture(self):
        events = []
        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                events.append((self.path, self.headers["Host"], self.headers["Authorization"], payload))
                mode = payload["model"]
                status = {"redirect": 307, "invalid": 401}.get(mode, 200)
                body = json.dumps(CHAT if self.path.endswith("completions") else RESPONSES).encode()
                if mode == "large":
                    body = b"x" * (cloud.MAX_OUTPUT + 1)
                if status != 200:
                    body = CFG["api_key"].encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                if mode == "redirect":
                    self.send_header("Location", "/must-not-fetch")
                self.end_headers()
                self.wfile.write(body)

        with tempfile.TemporaryDirectory() as temp:
            crt, key = [str(Path(temp, name)) for name in ("srv.pem", "srv-key.pem")]
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=provider.test", "-addext", "subjectAltName=DNS:provider.test",
                            "-keyout", key, "-out", crt], capture_output=True, check=True)
            listener = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(crt, key)
            listener.socket = context.wrap_socket(listener.socket, server_side=True)
            threading.Thread(target=listener.serve_forever, daemon=True).start()
            client_ctx = ssl.create_default_context(cafile=crt)
            try:
                local = [(socket.AF_INET, listener.server_address)]
                with patch.object(cloud, "_addresses", return_value=local) as resolve, patch.object(ssl, "create_default_context", return_value=client_ctx):
                    cfg = dict(CFG, provider="custom", base_url="https://provider.test/v1")
                    self.assertEqual(self.post(cfg)[0], 200)
                    self.assertEqual(self.post(dict(cfg, api_style="responses"))[0], 200)
                    self.assertEqual(events[0][:3], ("/v1/chat/completions", "provider.test", "Bearer " + CFG["api_key"]))
                    self.assertEqual(events[1][0], "/v1/responses")
                    self.assertEqual(resolve.call_count, 2)
                    for mode in ("redirect", "invalid", "large"):
                        self.assertEqual(self.post(dict(cfg, model=mode))[0], 502)
                    self.assertEqual(self.post(dict(cfg, base_url="https://wrong.test"))[0], 502)
                    self.assertEqual(len(events), 5)  # no redirect and no HTTP bytes on hostname mismatch
            finally:
                listener.shutdown()
                listener.server_close()


if __name__ == "__main__":
    unittest.main()
