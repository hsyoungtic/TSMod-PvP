"""Relay the two games' independently observed turn and committed standby."""
from http.client import HTTPConnection
import re
import time

ATTACK = r"attack:[0-9]{1,2}:[A-Z0-9_]{1,64}:[A-Z0-9_]{1,64}:[0-9]{1,3}:[0-9]{1,3}"
ACTION = re.compile(r"standby|withdraw|move:[0-9]{1,3}:[0-9]{1,3}|" + ATTACK)
TURN = re.compile(r"([0-9a-f]{12}) ([1-9][0-9]{0,5}) ([12]) ([A-Z0-9_]{1,64}) (ready|standby|withdraw|move:[0-9]{1,3}:[0-9]{1,3}|" + ATTACK + ")")
OUT = "TSMod_TitlePvP.turn-out"
IN = "TSMod_TitlePvP.turn-in"


class TurnRelay:
    def __init__(self, code):
        self.code = code
        self.turns = {1: {}, 2: {}}
        self.latest = {1: 0, 2: 0}

    def submit(self, seat, line):
        event = TURN.fullmatch(line)
        if event is None or event[1] != self.code:
            raise ValueError("Invalid turn event")
        sequence, owner, actor, command = int(event[2]), int(event[3]), event[4], event[5]
        if command != "ready" and seat != owner:
            raise ValueError("This seat does not own the turn")
        if not max(1, self.latest[seat] - 1) <= sequence <= self.latest[seat] + 1:
            raise ValueError("Out-of-order turn")
        events = self.turns[seat]
        old = events.get(sequence)
        if old and (old[:2] != (owner, actor) or old[2] != "ready" and old[2] != command):
            raise ValueError("Conflicting turn event")
        events[sequence] = (owner, actor, command)
        self.latest[seat] = max(self.latest[seat], sequence)
        floor = min(self.latest.values()) - 1
        for history in self.turns.values():
            for number in tuple(history):
                if number < floor:
                    del history[number]
        other = self.turns[3 - seat].get(sequence)
        if other is None:
            return ""
        if other[:2] != (owner, actor):
            return "mismatch"
        return (command if seat == owner else other[2]).replace("ready", "")


def pump(runtime, port, code, token):
    sent = None
    while True:
        try:
            with (runtime / OUT).open("r", encoding="ascii") as file:
                line = file.read(257)
        except OSError:
            time.sleep(0.1)
            continue
        if line == sent or not line.startswith(code + " ") or TURN.fullmatch(line) is None:
            time.sleep(0.1)
            continue
        connection = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            connection.request("POST", "/turn", body=line.encode("ascii"),
                               headers={"Authorization": "Bearer " + token})
            response = connection.getresponse()
            outcome = response.read(257).decode("ascii")
            if response.status == 200 and (outcome == "mismatch" or ACTION.fullmatch(outcome)):
                result_file = runtime / IN
                temp = result_file.with_suffix(".tmp")
                temp.write_text(line.rsplit(" ", 1)[0] + " " + outcome, encoding="ascii")
                temp.replace(result_file)
                sent = line
                print(f"{outcome}: {line}", flush=True)
        except OSError:
            pass
        finally:
            connection.close()
        time.sleep(0.1)
