"""Serve the browser deployment planner and write the match into matches."""
import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from match_rules import validate_match

HERE = Path(__file__).resolve().parent
MAX_BODY = 2_000_000


def serve(matches, port, open_page=True):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, content_type="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                             "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
                             "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def route_ok(self):
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self):
            if not self.route_ok():
                return self.reply(403, {"error": "forbidden"})
            if self.path in ("/", "/index.html"):
                return self.reply(200, (HERE / "planner.html").read_bytes(), "text/html; charset=utf-8")
            if self.path == "/rules":
                return self.reply(200, (HERE / "deployment.json").read_bytes(), "application/json; charset=utf-8")
            if self.path == "/favicon.ico":
                return self.reply(204, b"", "image/x-icon")
            self.reply(404, {"error": "not found"})

        def do_POST(self):
            if not self.route_ok() or self.path != "/save":
                return self.reply(403, {"error": "forbidden"})
            try:
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    raise ValueError("请求格式无效")
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= MAX_BODY:
                    raise ValueError("请求大小无效")
                match = json.loads(self.rfile.read(length))
                validate_match(json.loads((HERE / "deployment.json").read_bytes()), match)
                matches.mkdir(parents=True, exist_ok=True)
                target = matches / "TSMod_TitlePvP.match.json"
                target.write_text(json.dumps(match, ensure_ascii=False, indent=2), encoding="utf-8")
                self.reply(200, {"path": str(target)})
            except (ValueError, json.JSONDecodeError) as error:
                self.reply(400, {"error": str(error)})
            except OSError as error:
                self.reply(503, {"error": str(error)})

        def log_message(self, *_):
            pass

    url = f"http://127.0.0.1:{port}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        print(f"布局器已在运行: {url}", flush=True)
        if open_page:
            webbrowser.open(url)
        return
    print(f"布局器: {url}", flush=True)
    print(f"导出目录: {matches}", flush=True)
    if open_page:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description="三角战略 · 浏览器布阵器")
    parser.add_argument("--matches", type=Path, default=HERE / "matches", help="写入对局 JSON 的目录")
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    serve(args.matches, args.port, not args.no_open)


if __name__ == "__main__":
    main()
