"""Offline local development server. Bind only to loopback."""

import json
import logging
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .service import Service

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


class Server(ThreadingHTTPServer):
    def __init__(self, address=("127.0.0.1", 8000)):
        super().__init__(address, Handler)
        self.service = Service()
        self.lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        logging.getLogger("microarch").info(format, *args)

    def send(self, status, body, content_type="application/json"):
        data = json.dumps(body).encode() if content_type == "application/json" else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            if self.command != "GET":
                return self.send(405, {"error": "Method not allowed."})
            relative = "index.html" if path == "/" else path.lstrip("/")
            file = (FRONTEND / relative).resolve()
            if not file.is_relative_to(FRONTEND) or not file.is_file():
                return self.send(404, {"error": "File not found."})
            content_type = "text/javascript" if file.suffix == ".js" else mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            return self.send(200, file.read_bytes(), content_type)
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}:
            return self.send(403, {"error": "Use the local application origin."})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if size < 0 or size > 150000:
                return self.send(413, {"error": "Request too large."})
            payload = json.loads(self.rfile.read(size)) if size else {}
            with self.server.lock:
                result = self.server.service.request(self.command, path, payload)
            self.send(200, result)
        except (ValueError, TypeError) as exc:
            self.send(400, {"error": str(exc)})
        except KeyError as exc:
            self.send(404, {"error": str(exc).strip("'")})

    do_GET = handle_request
    do_POST = handle_request
    do_DELETE = handle_request


def open_when_ready(port):
    import time
    import webbrowser
    from urllib.request import ProxyHandler, build_opener

    url = f"http://127.0.0.1:{port}"
    client = build_opener(ProxyHandler({}))
    last_error = "No response"
    for _ in range(5):
        try:
            with client.open(url + "/api/health", timeout=2) as response:
                if json.load(response).get("status") == "ok":
                    print("Server health check passed. Opening browser...", flush=True)
                    webbrowser.open(url)
                    return
        except (OSError, ValueError) as exc:
            last_error = str(exc)
        time.sleep(0.5)
    message = f"Local connection check FAILED: {last_error}"
    print(message, flush=True)
    print("Keep this window open and share its error text. Browser was not opened.", flush=True)
    logging.getLogger("microarch").error(message)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    log_directory = FRONTEND.parent / "logs"
    log_directory.mkdir(exist_ok=True)
    logging.basicConfig(filename=log_directory / "server.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    logging.info("Starting local server on port %s", args.port)
    with Server(("127.0.0.1", args.port)) as server:
        print(f"MicroArch Studio: http://127.0.0.1:{args.port}", flush=True)
        print("Keep this window open while using the app. Press Ctrl+C to stop.", flush=True)
        if args.open_browser:
            threading.Thread(target=open_when_ready, args=(args.port,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
