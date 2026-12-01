"""Steam lobby and reliable Steam messages for the authoritative PvP prototype."""
import argparse
from concurrent.futures import Future
import json
from hashlib import sha256
from pathlib import Path
from queue import Empty, Full, Queue
import secrets
from threading import Event, Lock, Thread
import time

from steam_native import Steam, find_dll
from steam_game import EXE, GameBridge
from sync_match import Match, serve

HERE = Path(__file__).resolve().parent
PROTOCOL = 16


def packet(lobby, request, kind, **fields):
    return json.dumps(dict(protocol=PROTOCOL, lobby=str(lobby), request=request, kind=kind, **fields),
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def decode(lobby, raw):
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if (isinstance(data, dict) and data.get("protocol") == PROTOCOL and data.get("lobby") == str(lobby)
            and isinstance(data.get("request"), str) and 0 < len(data["request"]) <= 32):
        return data
    return None


class Host:
    def __init__(self, match, lobby, setup_data=None):
        self.match, self.lobby = match, lobby
        self.peer = None
        self.setup_data = setup_data
        self.lock = Lock()

    def handle(self, sender, raw):
        data = decode(self.lobby, raw)
        if data is None or (self.peer is not None and self.peer != sender):
            return None
        kind, request = data.get("kind"), data["request"]
        if kind == "ping":
            if self.peer is None:
                self.peer = sender
                print("Guest Steam identity verified by PING.", flush=True)
            return packet(self.lobby, request, "pong")
        if self.peer == sender and kind == "setup" and self.setup_data is not None:
            return packet(self.lobby, request, "response", state=self.setup_data)
        if self.peer != sender or kind not in ("view", "command"):
            return None
        with self.lock:
            try:
                if kind == "command":
                    self.match.command(2, data.get("action"))
                return packet(self.lobby, request, "response", state=self.match.view(2))
            except ValueError as error:
                return packet(self.lobby, request, "response", error=str(error))


class LocalSeat:
    def __init__(self, seat, match=None, rpc=None):
        self.number, self.match, self.rpc = seat, match, rpc
        self.invites = {seat: secrets.token_hex(12).upper()}
        self.token = None

    def join(self, code, allow_shared=False):
        if not secrets.compare_digest(code.upper().encode("utf-8"), self.invites[self.number].encode()):
            raise ValueError("邀请码错误")
        self.token = secrets.token_hex(24)
        return self.token, self.number

    def seat(self, token):
        if self.token and secrets.compare_digest(token.encode("utf-8"), self.token.encode()):
            return self.number
        raise PermissionError("请先加入房间")

    def command(self, seat, data):
        if self.match:
            self.match.command(seat, data)
        else:
            self.rpc("command", data)

    def view(self, seat):
        return self.match.view(seat) if self.match else self.rpc("view")

    def tick(self):
        if self.match:
            self.match.tick()


class Guest:
    def __init__(self, steam, owner):
        self.steam, self.owner = steam, owner
        self.queue = Queue(maxsize=16)
        self.pending = {}

    def request(self, kind, action=None):
        future = Future()
        try:
            self.queue.put_nowait((kind, action, future))
        except Full as error:
            raise OSError("Steam 请求队列已满") from error
        try:
            return future.result(timeout=4)
        except TimeoutError as error:
            future.cancel()
            raise OSError("Steam 主机暂时未响应") from error

    def handshake(self):
        request = secrets.token_hex(8)
        next_send = 0
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            self.steam.peers()
            now = time.monotonic()
            if now >= next_send:
                try:
                    self.steam.send(self.owner, packet(self.steam.lobby, request, "ping"))
                except RuntimeError:
                    pass
                next_send = now + 1
            for sender, raw in self.steam.receive():
                data = decode(self.steam.lobby, raw)
                if sender == self.owner and data and data["request"] == request and data.get("kind") == "pong":
                    print("Steam PING/PONG succeeded.", flush=True)
                    return
            time.sleep(0.025)
        raise RuntimeError("Steam PING/PONG timed out")

    def pump(self):
        for request, future in tuple(self.pending.items()):
            if future.done():
                del self.pending[request]
        for sender, raw in self.steam.receive():
            if sender != self.owner:
                continue
            data = decode(self.steam.lobby, raw)
            if not data or data.get("kind") != "response":
                continue
            future = self.pending.pop(data["request"], None)
            if future and future.set_running_or_notify_cancel():
                if isinstance(data.get("error"), str):
                    future.set_exception(ValueError(data["error"]))
                elif isinstance(data.get("state"), dict):
                    future.set_result(data["state"])
                else:
                    future.set_exception(OSError("Steam returned an invalid match state"))
        try:
            kind, action, future = self.queue.get_nowait()
        except Empty:
            return
        if future.done():
            return
        request = secrets.token_hex(8)
        try:
            self.steam.send(self.owner, packet(self.steam.lobby, request, kind, action=action))
        except RuntimeError as error:
            if future.set_running_or_notify_cancel():
                future.set_exception(OSError(str(error)))
        else:
            self.pending[request] = future


def run_ui(seat, port, pump, lock=None):
    stop = Event()
    failures = Queue()

    def web():
        try:
            serve(seat, port, private=True, state_lock=lock, stop=stop)
        except Exception as error:
            failures.put(error)
            stop.set()

    browser = Thread(target=web)
    browser.start()
    try:
        while not stop.is_set():
            pump()
            time.sleep(0.025)
        if not failures.empty():
            raise failures.get()
    finally:
        stop.set()
        browser.join()


def has_native_turn_bar(game_dir, *, peer=False, optional_targeting=False, status_bridge=False):
    try:
        from turn_preview_lab import verify_turn_preview_bridge
        verify_turn_preview_bridge(game_dir / EXE, peer=peer, optional_targeting=optional_targeting,
                                   status_bridge=status_bridge)
    except (ImportError, OSError, ValueError):
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode in ("host", "join"):
        command = commands.add_parser(mode)
        command.add_argument("--dll", type=Path)
        command.add_argument("--port", type=int, default=8766)
        command.add_argument("--game-dir", type=Path, help="use the game UI in this isolated Win64 directory")
        command.add_argument("--probe", action="store_true", help="test Steam only, without opening the match UI")
        command.add_argument("match" if mode == "host" else "lobby", type=Path if mode == "host" else int,
                             nargs="?" if mode == "host" else None)
    commands.choices["host"].add_argument("--native-attack", action="store_true")
    commands.choices["host"].add_argument("--engine-order", action="store_true")
    commands.choices["host"].add_argument("--host-actions", action="store_true")
    commands.choices["host"].add_argument("--optional-targets", action="store_true")
    commands.choices["host"].add_argument("--status-bridge", action="store_true",
                                         help="enable exact native statuses in compatible isolated runtimes")
    commands.choices["host"].add_argument("--effects-test", "--ice-test", dest="ice_test", action="store_true")
    args = parser.parse_args()
    rules_path = HERE / "deployment.json"
    if getattr(args, "native_attack", False) and (args.probe or not args.game_dir):
        parser.error("--native-attack requires a game runtime")
    if args.mode == "host" and (args.engine_order or args.ice_test or args.host_actions) and not args.native_attack:
        parser.error("experimental options require --native-attack")
    if args.mode == "host" and args.status_bridge and (not args.host_actions or not args.game_dir):
        parser.error("--status-bridge requires --host-actions and --game-dir")
    native_turn_bar = (args.mode == "host" and args.host_actions
                       and has_native_turn_bar(args.game_dir, optional_targeting=args.optional_targets,
                                               status_bridge=args.status_bridge))
    if args.mode == "host" and args.status_bridge and not native_turn_bar:
        from status_duration_lab import verify_status_duration_bridge
        try:
            verify_status_duration_bridge(args.game_dir / EXE, optional_host=args.optional_targets)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    if args.mode == "host" and args.optional_targets:
        if not args.host_actions:
            parser.error("--optional-targets requires --host-actions")
        from optional_host import verify_host_bridge
        if not (native_turn_bar or args.status_bridge):
            try:
                verify_host_bridge(args.game_dir / EXE)
            except (OSError, ValueError) as error:
                parser.error(str(error))
    if args.game_dir and args.probe:
        parser.error("--game-dir is for battle mode, not --probe")
    if args.mode == "host" and not args.probe and args.match is None:
        parser.error("host requires an exported match JSON unless --probe is specified")
    if args.mode == "join" and not 0 < args.lobby < 2**64:
        parser.error("invalid Steam lobby ID")
    try:
        with Steam(args.dll or find_dll()) as steam:
            if args.mode == "host":
                setup_data = None
                if args.probe:
                    match = None
                else:
                    rules = json.loads(rules_path.read_bytes())
                    setup = json.loads(args.match.read_text(encoding="utf-8"))
                    match = Match(rules, setup, 60, original=bool(args.game_dir), native=args.native_attack,
                                  engine_order=args.engine_order, ice_test=args.ice_test, host_actions=args.host_actions,
                                  optional_targets=args.optional_targets, status_bridge=args.status_bridge)
                    if args.game_dir:
                        setup_data = {"match": setup, "catalog": sha256(rules_path.read_bytes()).hexdigest(),
                                      "native_attack": args.native_attack, "native_turn_bar": native_turn_bar,
                                      "status_bridge": args.status_bridge}
                print(f"Steam lobby ID: {steam.create()}", flush=True)
                host = Host(match, steam.lobby, setup_data)

                def pump():
                    steam.peers()
                    for sender, raw in steam.receive():
                        if args.probe and (decode(steam.lobby, raw) or {}).get("kind") != "ping":
                            continue
                        response = host.handle(sender, raw)
                        if response is not None:
                            try:
                                steam.send(sender, response)
                            except RuntimeError as error:
                                print(error, flush=True)

                if args.probe:
                    deadline = time.monotonic() + 120
                    while time.monotonic() < deadline:
                        pump()
                        time.sleep(0.025)
                elif args.game_dir:
                    bridge = GameBridge(args.game_dir, rules, setup, steam.lobby, 1, match,
                                        native=args.native_attack, native_turn_bar=False)
                    print("Game profile ready. Choose Play PvP in the game.", flush=True)
                    while True:
                        pump()
                        match.tick()
                        bridge.pump()
                        time.sleep(0.025)
                else:
                    run_ui(LocalSeat(1, match=match), args.port, pump, host.lock)
            else:
                remote = Guest(steam, steam.join(args.lobby))
                remote.handshake()
                if not args.probe:
                    def pump():
                        steam.peers()
                        remote.pump()
                    if args.game_dir:
                        def make_bridge():
                            setup_data = remote.request("setup")
                            if setup_data["catalog"] != sha256(rules_path.read_bytes()).hexdigest():
                                raise ValueError("The Steam host has a different deployment catalog")
                            rules = json.loads(rules_path.read_bytes())
                            status_bridge = setup_data.get("status_bridge") is True
                            guest_turn_bar = (setup_data.get("native_turn_bar") is True and
                                              has_native_turn_bar(args.game_dir, peer=True, status_bridge=status_bridge))
                            if status_bridge and not guest_turn_bar:
                                from status_write_lab import verify_status_write_bridge
                                verify_status_write_bridge(args.game_dir / EXE)
                            target = GameBridge(args.game_dir, rules, setup_data["match"], steam.lobby,
                                                2, LocalSeat(2, rpc=remote.request),
                                                native=bool(setup_data.get("native_attack")),
                                                native_turn_bar=guest_turn_bar)
                            print("Game profile ready. Choose Play PvP in the game.", flush=True)
                            while not stop.is_set():
                                target.pump()
                                stop.wait(0.05)

                        stop, failures = Event(), Queue()

                        def work():
                            try:
                                make_bridge()
                            except Exception as error:
                                failures.put(error)
                                stop.set()

                        worker = Thread(target=work)
                        worker.start()
                        try:
                            while not stop.is_set():
                                pump()
                                time.sleep(0.025)
                            if not failures.empty():
                                raise failures.get()
                        finally:
                            stop.set()
                            worker.join()
                    else:
                        run_ui(LocalSeat(2, rpc=remote.request), args.port, pump)
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
