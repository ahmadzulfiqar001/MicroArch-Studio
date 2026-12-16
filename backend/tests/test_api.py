import io
import json
import threading
import unittest
from types import SimpleNamespace

from backend.app.server import Handler
from backend.app.service import Service


class LocalConnection:
    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = bytearray()

    def makefile(self, *args):
        return self.input

    def sendall(self, data):
        self.output.extend(data)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(service=Service(), lock=threading.Lock(), server_port=8000)

    def raw_request(self, path, body=None, method=None, origin=None):
        data = json.dumps(body).encode() if body is not None else b""
        method = method or ("POST" if body is not None else "GET")
        headers = f"{method} {path} HTTP/1.0\r\nHost: localhost:8000\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\n"
        if origin: headers += f"Origin: {origin}\r\n"
        connection = LocalConnection(headers.encode() + b"\r\n" + data)
        Handler(connection, ("127.0.0.1", 10000), self.server)
        head, content = bytes(connection.output).split(b"\r\n\r\n", 1)
        status = int(head.split(b" ")[1])
        result = json.loads(content) if b"Content-Type: application/json" in head else content
        return status, result

    def request(self, path, body=None):
        status, result = self.raw_request(path, body)
        self.assertEqual(status, 200, result)
        return result

    def test_lifecycle(self):
        self.assertEqual(self.request("/api/health")["status"], "ok")
        created = self.request("/api/sessions", {"source": "ADDI R1,R0,42\nHALT"})
        path = "/api/sessions/" + created["session"]
        self.assertEqual(self.request(path + "/step", {})["cycle"], 1)
        result = self.request(path + "/run", {})
        self.assertEqual(result["registers"][1], 42)
        self.assertEqual(result["validation"]["status"], "passed")
        self.assertEqual(self.request(path + "/export")["state"]["registers"][1], 42)

    def test_invalid_input(self):
        for body in ({"source": "invalid"}, {"source": "HALT", "config": {"width": 3}}, {"source": "HALT", "memory": {"2": 9}}, {"source": "HALT", "config": {"unknown": 1}}, []):
            with self.subTest(body=body):
                self.assertEqual(self.raw_request("/api/sessions", body)[0], 400)

    def test_compare(self):
        result = self.request("/api/compare", {"source": "ADDI R1,R0,4\nHALT"})
        self.assertEqual(len(result["results"]), 6)
        self.assertTrue(all(r["validation"] == "passed" for r in result["results"]))

    def test_unknown_session(self):
        self.assertEqual(self.raw_request("/api/sessions/unknown")[0], 404)

    def test_web_assets(self):
        for path in ("/", "/src/app.js", "/styles.css"):
            self.assertEqual(self.raw_request(path)[0], 200)
        self.assertEqual(self.raw_request("/../backend/app/server.py")[0], 404)

    def test_cross_origin_rejected(self):
        self.assertEqual(self.raw_request("/api/sessions", {"source": "HALT"}, origin="https://example.com")[0], 403)

    def test_session_capacity(self):
        ids = [self.request("/api/sessions", {"source": "HALT"})["session"] for _ in range(17)]
        self.assertEqual(len(self.server.service.sessions), 16)
        self.assertEqual(self.raw_request("/api/sessions/" + ids[0])[0], 404)

    def test_sweeps_and_source_export(self):
        for sweep, expected in [("alu", 4), ("predictor", 3)]:
            result = self.request("/api/compare", {"source": "HALT", "sweep": sweep})
            self.assertEqual(len(result["results"]), expected)
        created = self.request("/api/sessions", {"source": "start: HALT"})
        path = "/api/sessions/" + created["session"]
        self.assertEqual(self.request(path + "/export")["source"], "start: HALT")
        self.assertEqual(self.raw_request(path, method="DELETE")[0], 200)
        self.assertEqual(self.raw_request(path)[0], 404)


if __name__ == "__main__": unittest.main()
