"""Compare priority casts with a reference stream of scheduled turns."""
from itertools import permutations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steam_game import state_line
from sync_match import Match


URGENT = "BATTLE_ABILITY_URGENT"
TWOFOLD = "BATTLE_ABILITY_MULTI_ACTION"
POSITIONS = {
    "1-1": "9:11", "1-2": "8:11", "1-3": "10:11",
    "2-1": "9:10", "2-2": "8:10", "2-3": "10:10",
}


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-turn-priority.json").read_bytes())
    caster = "1-1"
    count = 0
    for cycle in permutations(POSITIONS):
        for target in ("1-2", "1-3"):
            room = Match(rules, setup, 60, original=True, native=True)
            assert room.stats[caster]["native_moves"][URGENT]["impact"] == "TURN_ORDER"
            room.order = list(cycle)
            room.begin_turn(caster)
            for key, cell in POSITIONS.items():
                room.units[key]["cell"] = cell

            def order(action, value=None, seat=1):
                room.command(seat, dict(action=action, target=value, revision=room.revision))

            def reject(action, value):
                try:
                    order(action, value)
                except ValueError:
                    return
                raise AssertionError(f"invalid command accepted: {action} {value}")

            reject("native_begin", f"{URGENT}@{POSITIONS['2-1']}")
            order("native_begin", f"{URGENT}@{POSITIONS[target]}")
            rows = []
            for key, unit in room.units.items():
                hp, tp = unit["hp"], int(unit["tp"])
                rows.append(f"{key}:{hp}:{hp}:{tp}:{0 if key == caster else tp}:"
                            f"{unit['cell']}:{unit['facing']}")
            report = "north@" + ";".join(rows)
            order("native_result", report)
            reject("native_result", report)
            assert room.active == caster and room.actions_left == 0
            cue = f"{target}:{POSITIONS[target]}:1:-"
            assert cue in state_line("abcdefabcdef", room.view(2), 0, 0).split("|")[9]
            assert cue not in state_line("abcdefabcdef", room.view(1), 0, 0).split("|")[9]

            expected = list(cycle[cycle.index(caster) + 1:] + cycle * 2)
            expected.remove(target)
            expected.insert(0, target)
            for key in expected:
                order("wait", seat=room.units[room.active]["seat"])
                assert room.active == key, (cycle, target, key, room.active)
            count += 1
    print(f"{count} priority cases matched the reference schedule, including across round boundaries")

    room = Match(rules, setup, 60, original=True, native=True)
    room.order = list(POSITIONS)
    room.begin_turn(caster)
    for key, cell in POSITIONS.items():
        room.units[key]["cell"] = cell
    recipient = "1-2"
    assert room.stats[caster]["native_moves"][TWOFOLD]["impact"] == "EXTRA_SERIES"

    def order(action, value=None):
        room.command(1, dict(action=action, target=value, revision=room.revision))

    order("native_begin", f"{TWOFOLD}@{POSITIONS[recipient]}")
    report = "north@" + ";".join(
        f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{0 if key == caster else int(u['tp'])}:"
        f"{u['cell']}:{u['facing']}" for key, u in room.units.items())
    order("native_result", report)
    assert room.turn_preview()[:4] == [caster, recipient, recipient, "1-3"]
    assert room.view(1)["turn_preview"] == room.view(2)["turn_preview"]
    assert f"|{caster},{recipient},{recipient},1-3," in state_line("abcdefabcdef", room.view(2), 0, 0)
    order("wait")
    assert room.active == recipient and recipient not in room.extra_series
    tp = room.units[recipient]["tp"]
    destination = next(iter(room.reachable()))
    order("move", destination)
    order("wait")
    assert room.active == recipient and not room.moved and room.move_origin is None
    assert room.units[recipient]["cell"] == destination and room.units[recipient]["tp"] == tp
    assert room.actions_left == room.stats[recipient]["actions_per_turn"]
    assert room.turn_preview()[:2] == [recipient, "1-3"]
    order("wait")
    assert room.active == "1-3"
    print("Twofold Turn preview, separate movement, one extra series, and unchanged TP verified.")

    setup["teams"][1][0]["unit"] = "p020"
    skill = "BATTLE_ABILITY_NET_LAUNCHER"
    room = Match(rules, setup, 60, original=True, native=True)
    room.begin_turn("2-1")
    room.units["2-1"]["tp"] = 3
    try:
        room.command(2, dict(action="native_begin", target=skill + "@9:15", revision=room.revision))
    except ValueError as error:
        assert "主机原版行动顺序" in str(error)
    else:
        raise AssertionError("Net Launcher requires host-owned CT")

    for native_next, sequence in (("1-1", "147"), ("1-2", "bad")):
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True)

        def submit(seat, action, target=None):
            room.command(seat, dict(action=action, target=target, revision=room.revision))

        submit(1, "ready")
        submit(2, "ready")
        submit(1, "engine_next", "2-1")
        room.units["2-1"]["tp"] = 3
        room.units["1-1"]["cell"] = "9:9"
        submit(2, "native_begin", skill + "@9:9")
        assert room.view(1)["remote_order"] == {"skill": skill, "cell": "9:9"}
        report = "south@" + ";".join(
            f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp']) - (key == '2-1')}:"
            f"{u['cell']}:{u['facing']}" for key, u in room.units.items())
        submit(1, "native_result", report + "@PJ:" + sequence)
        guest_cues = state_line("abcdefabcdef", room.view(2), 0, 0).split("|")[9]
        expected = sequence == "147" and 147 in room.projectile_sequences
        assert ("147/9:7/" in guest_cues) == expected
        assert room.units["2-1"]["tp"] == 2
        submit(2, "wait")
        handoff = native_next + "@" + ";".join(
            f"{key}:{u['hp']}:{int(u['tp'])}:{u['cell']}:{u['facing']}" for key, u in room.units.items())
        submit(1, "engine_next", handoff)
        assert room.view(1)["active"] == room.view(2)["active"] == native_next
    print("Net Launcher spends TP and leaves the following actor to native host CT.")

    for unit, skill in (("p001", "BATTLE_ABILITY_INTIMIDATION_SWORD"), ("p014", "BATTLE_ABILITY_P013_4")):
        setup["teams"][0][1]["unit"] = "sword"
        setup["teams"][1][0]["unit"] = unit
        for host_actions in (False, True):
            room = Match(rules, setup, 60, original=True, native=True, host_actions=host_actions)
            room.begin_turn("2-1")
            room.units["2-1"].update(cell="9:10", tp=5)
            room.units["1-1"]["cell"] = "9:11"
            attack = room.stats["2-1"]["native_moves"][skill]
            assert attack["delays_turn"] and attack["impact"] == "DAMAGE"
            assert skill not in room.stats["2-1"]["moves"]
            try:
                room.begin_native(2, skill + "@9:11")
            except ValueError as error:
                assert not host_actions and "主机原版行动顺序" in str(error)
            else:
                assert host_actions and room.view(1)["remote_order"]["skill"] == skill
    print("Damaging delay skills preserve their damage class and require the native host scheduler.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
