"""Runs the whole backend on this machine, without AWS: python backend/local.py

Alerts are printed here instead of being sent. Nothing is kept after you stop it.
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from khatkhat.notify import ConsoleNotifier
from khatkhat.service import Service
from khatkhat.store import MemoryStore

store = MemoryStore()
service = Service(store, ConsoleNotifier(), "local-only", os.environ.get("WEB_URL", "http://localhost:5173"),
                  start_timer=lambda sid, first: None)  # timers() below stands in for Step Functions


def timers():
    while True:
        for sid in store.open_sessions():
            try:
                service.run_timer(sid)
            except Exception as error:
                print(f"timer error: {error!r}", flush=True)
        time.sleep(0.25)


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def run(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"
        try:
            body = json.loads(raw)
        except ValueError:
            return self.respond(400, {"error": "bad_request", "message": "Invalid JSON."})
        key = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        self.respond(*service.handle(self.command, self.path.split("?")[0], key, body))

    do_GET = do_POST = do_DELETE = run

    def do_OPTIONS(self):
        self.respond(200, {})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    port = int(os.environ.get("PORT", 8787))
    threading.Thread(target=timers, daemon=True).start()
    print(f"Khat-Khat backend on http://localhost:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
