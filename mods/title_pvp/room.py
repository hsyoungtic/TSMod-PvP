"""Loopback room-code bridge for the title menu's synchronized setup."""
import argparse
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
from threading import Thread

from battle_link import IN, OUT, TurnRelay, pump

from match_rules import game_profile


DIRECTORY = Path(__file__).resolve().parent
PROFILE = "TSMod_TitlePvP.online"
EXE = "TRIANGLE_STRATEGY-Win64-Shipping.exe"


def load_rules():
    return json.loads((DIRECTORY / "deployment.json").read_text(encoding="utf-8"))


def fingerprint(rules):
    return sha256(json.dumps(rules, sort_keys=True).encode("ascii")).hexdigest()


def publish(runtime, rules, match, code=None, seat=None):
    if not (runtime / EXE).is_file():
        raise ValueError("Runtime must be the isolated game's Binaries/Win64 directory.")
    profile = game_profile(rules, match)
    if code is not None:
        profile = f"room {code} {seat} {profile}"
        for filename in (IN, OUT):
            (runtime / filename).unlink(missing_ok=True)
    temporary = runtime / (PROFILE + ".tmp")
    temporary.write_text(profile, encoding="ascii")
    temporary.replace(runtime / PROFILE)


def host(rules, match, runtime, port):
    code = secrets.token_hex(6)
    tokens = {seat: secrets.token_hex(16) for seat in (1, 2)}
    relay = TurnRelay(code)
    payload = json.dumps({"rules": fingerprint(rules), "match": match,
                          "token": tokens[2]}).encode("utf-8")

    class Room(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            header = self.headers.get("Authorization", "")
            seat = next((seat for seat, token in tokens.items()
                         if secrets.compare_digest(header.encode("utf-8"), ("Bearer " + token).encode())), None)
            if self.path != "/turn" or seat is None:
                self.send_error(403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 256:
                    raise ValueError("Invalid event size")
                self.connection.settimeout(2)
                result = relay.submit(seat, self.rfile.read(length).decode("ascii")).encode()
            except (ValueError, OSError):
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def do_GET(self):
            if not secrets.compare_digest(self.path.encode("utf-8"), f"/room/{code}".encode()):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with HTTPServer(("127.0.0.1", port), Room) as server:
        publish(runtime, rules, match, code, 1)
        Thread(target=pump, args=(runtime, server.server_port, code, tokens[1]), daemon=True).start()
        print(f"Room code: {code}   Loopback port: {server.server_port}", flush=True)
        server.serve_forever()


def join(rules, runtime, port, code):
    code = code.strip().lower()
    if len(code) != 12 or any(char not in "0123456789abcdef" for char in code):
        raise ValueError("Room code must contain 12 hexadecimal characters.")
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", f"/room/{code}")
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Room not found.")
        raw = response.read(16385)
        if len(raw) > 16384:
            raise ValueError("Room data is too large.")
        payload = json.loads(raw)
        if payload["rules"] != fingerprint(rules):
            raise ValueError("The room uses a different deployment catalog.")
        publish(runtime, rules, payload["match"], code, 2)
        return payload["token"]
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode in ("host", "join"):
        command = commands.add_parser(mode)
        command.add_argument("runtime", type=Path)
        command.add_argument("--port", type=int, default=8765)
        command.add_argument("match" if mode == "host" else "code", type=Path if mode == "host" else str)
    args = parser.parse_args()
    try:
        rules = load_rules()
        if args.mode == "host":
            match = json.loads(args.match.read_text(encoding="utf-8"))
            game_profile(rules, match)
            host(rules, match, args.runtime, args.port)
        else:
            code = args.code.strip().lower()
            token = join(rules, args.runtime, args.port, code)
            print("Room synchronized. Keep this terminal open during the battle.", flush=True)
            pump(args.runtime, args.port, code, token)
    except KeyboardInterrupt:
        return
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
