"""Exhaustively compare a single native turn with a finite reference model."""
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sync_match import Match


@dataclass(frozen=True)
class Turn:
    actions: int
    cell: str = "0:0"
    moved: bool = False
    undo_from: str | None = None
    free_used: bool = False
    pending: str | None = None
    ended: bool = False
    aborted: bool = False


def transition(turn, event, target):
    if turn.ended or event in {"wrong_seat", "wrong_result", "stale", "malformed"}:
        return None
    if turn.pending:
        if event == "abort":
            return replace(turn, pending=None, ended=True, aborted=True)
        if event != "result":
            return None
        paid = turn.pending == "paid"
        remaining = turn.actions - int(paid)
        return replace(turn, pending=None, undo_from=None, actions=remaining,
                       free_used=turn.free_used or not paid,
                       ended=turn.moved and remaining == 0)
    if event == "wait":
        return replace(turn, ended=True)
    if event in {"move", "move_wait"} and not turn.moved and target != turn.cell:
        return replace(turn, moved=True, cell=target, undo_from=turn.cell, ended=event == "move_wait")
    if event == "undo" and turn.undo_from:
        return replace(turn, cell=turn.undo_from, moved=False, undo_from=None)
    if event == "paid" and turn.actions:
        return replace(turn, pending=event)
    if event == "free" and turn.actions and not turn.free_used:
        return replace(turn, pending=event)
    return None


def fixture(actions):
    cells = {"0:0": 0, "1:0": 0, "2:0": 0, "3:0": 0}
    skill = dict(target="FOR_FRIEND", shape="POINT", radius=0, tp=0, minimum=0,
                 maximum=0, rise=0, drop=0, weapon_range=False, effect="-")
    combat = dict(hp=100, max_tp=5, gain_tp=1, speed=10, move=3, jump_up=2, jump_down=2,
                  actions_per_turn=actions,
                  native_moves={"paid": skill, "free": dict(skill, continues=True)})
    rules = dict(version=1, max_units=1, budget=500, arenas={"test": {"name": "test"}},
                 battlefield={"test": cells}, maps={"test": [["0:0"], ["3:0"]]},
                 units={"soldier": dict(kind="soldier", name="Test", price=500, combat=combat)})
    setup = dict(version=1, map="test", teams=[
        [dict(unit="soldier", cell="0:0", facing="east")],
        [dict(unit="soldier", cell="3:0", facing="west")],
    ])
    room = Match(rules, setup, 60, clock=lambda: 0, original=True, native=True)
    for seat in (1, 2):
        room.command(seat, dict(action="ready", revision=room.revision))
    return room


def deliver(room, event, target):
    seat, revision = 1, room.revision
    unit = room.units["1-1"]
    if event in {"paid", "free"}:
        action, target = "native_begin", f"{event}@{unit['cell']}"
    elif event in {"result", "wrong_result", "malformed"}:
        action = "native_result"
        target = (f"east@1-1:100:100:3:3:{unit['cell']}:east;2-1:100:100:2:2:3:0:west"
                  if event != "malformed" else "east@")
        if event == "wrong_result":
            seat = 2
    elif event == "abort":
        action, target = "native_abort", None
    elif event == "undo":
        action, target = "undo_move", None
    elif event in {"wrong_seat", "stale"}:
        action, target = "move", "1:0"
        seat, revision = (2, revision) if event == "wrong_seat" else (1, revision - 1)
    else:
        action = event
    room.command(seat, dict(action=action, target=target, revision=revision))


def verify(actions):
    start = Turn(actions)
    queue, seen = deque([(start, fixture(actions), ())]), {start}
    events = [("move", "1:0"), ("move", "2:0"), ("move", "0:0"), ("move_wait", "1:0")]
    events += [(event, None) for event in ("undo", "paid", "free", "result", "wait", "abort",
                                          "wrong_seat", "wrong_result", "stale", "malformed")]
    attempts = 0
    while queue:
        model, before, trace = queue.popleft()
        for event, target in events:
            attempts += 1
            expected = transition(model, event, target)
            room = deepcopy(before)
            path = trace + ((event, target),)
            try:
                deliver(room, event, target)
            except ValueError:
                assert expected is None and vars(room) == vars(before), path
                continue
            assert expected is not None, path
            assert room.units["1-1"]["cell"] == expected.cell, path
            assert (room.winner is not None) == expected.aborted, path
            if not expected.ended:
                assert room.active == "1-1" and room.actions_left == expected.actions, path
                assert room.moved == expected.moved and room.free_action_used == expected.free_used, path
                assert (room.move_origin[0] if room.move_origin else None) == expected.undo_from, path
                assert bool(room.native_pending) == bool(expected.pending), path
            elif not expected.aborted:
                assert room.active == "2-1" and room.actions_left == actions, path
                assert not room.moved and not room.free_action_used and room.move_origin is None, path
            if not expected.ended and expected not in seen:
                seen.add(expected)
                queue.append((expected, room, path))
    return len(seen), attempts


if __name__ == "__main__":
    for budget in (1, 2):
        states, checks = verify(budget)
        print(f"Budget {budget}: {states} reachable states, {checks} transitions verified")
    room = fixture(1)
    clock = [0]
    room.clock = lambda: clock[0]
    deliver(room, "paid", None)
    clock[0] = room.deadline
    try:
        deliver(room, "result", None)
    except ValueError:
        assert room.winner == 3 and room.native_pending is None
        assert room.units["1-1"]["hp"] == 100 and room.actions_left == 1
    else:
        raise AssertionError("result was accepted after the lease expired")
    print("Expired native lease discarded the late result")
