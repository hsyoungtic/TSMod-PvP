"""Loopback-only host page for choosing a saved match and inviting a Steam friend."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import sys
from threading import Lock, Thread
import webbrowser


class MatchPicker:
    def __init__(self, draft_url=None):
        self.lock = Lock()
        self.state = {"phase": "starting"}
        if draft_url:
            self.state["draftUrl"] = draft_url
        self.action = None
        self.route = f"/{secrets.token_urlsafe(24)}/"
        self.html = Path(__file__).with_suffix(".html").read_bytes()

    def __enter__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.origin = f"http://{self.host}"
        self.url = self.origin + self.route
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def show(self):
        print(f"PvP host page: {self.url}", flush=True)
        Thread(target=webbrowser.open_new_tab, args=(self.url,), daemon=True).start()

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)

    def take_action(self):
        with self.lock:
            action, self.action = self.action, None
            return action

    def submit(self, kind, value):
        with self.lock:
            if self.action is not None:
                return False
            phase = self.state["phase"]
            if kind == "select" and phase == "choose":
                valid = any(row["id"] == value for row in self.state["rows"])
                if valid:
                    self.state.update(phase="loading", selected=value)
            elif kind == "invite" and phase == "room" and self.state["open"]:
                valid = not self.state["inviting"] and any(friend["id"] == value for friend in self.state["friends"])
                if valid:
                    self.state.update(inviting=True, invite_result="")
            elif kind == "planner" and phase in ("choose", "room"):
                valid = self.open_planner()
            else:
                valid = False
            if valid and kind != "planner":
                self.action = (kind, value)
            return valid

    def open_planner(self):
        server = Path(__file__).with_name("planner_server.py")
        if not server.is_file():
            return False
        python = Path(sys.executable)
        windowed = python.with_name("pythonw.exe")
        try:
            subprocess.Popen(
                [str(windowed if windowed.is_file() else python), str(server),
                 "--matches", str(server.with_name("matches"))],
                cwd=str(server.parent), close_fds=True,
            )
        except OSError:
            return False
        return True

    def handler(self):
        picker = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                self.request.settimeout(3)
                super().setup()

            def log_message(self, *_):
                pass

            def respond(self, status, body=b"", content_type="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                 "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):
                if self.headers.get("Host") != picker.host:
                    return self.respond(404)
                if self.path == picker.route:
                    return self.respond(200, picker.html, "text/html; charset=utf-8")
                if self.path == picker.route + "state":
                    with picker.lock:
                        body = json.dumps(picker.state, ensure_ascii=False).encode("utf-8")
                    return self.respond(200, body)
                self.respond(404)

            def do_POST(self):
                if (self.path != picker.route + "action" or self.headers.get("Host") != picker.host
                        or self.headers.get("Origin") != picker.origin):
                    return self.respond(403)
                size = self.headers.get("Content-Length", "")
                if (self.headers.get("Content-Type") != "application/json" or not size.isdecimal()
                        or len(size) > 3 or not 1 <= int(size) <= 128):
                    return self.respond(400)
                try:
                    request = json.loads(self.rfile.read(int(size)))
                    kind, value = request["kind"], request["value"]
                    if not isinstance(kind, str) or not isinstance(value, str):
                        raise ValueError
                except (KeyError, TypeError, ValueError):
                    return self.respond(400)
                self.respond(202 if picker.submit(kind, value) else 409)

        return Handler
