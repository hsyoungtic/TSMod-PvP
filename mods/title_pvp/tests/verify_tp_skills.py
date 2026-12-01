"""Exercise TP skill results against an exported game catalog."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steam_game import state_line
from sync_match import Match


BANNER = "BATTLE_ABILITY_SEL_FLAG"
INHERITOR = "BATTLE_ABILITY_SUCCESSOR"


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-tp-skills.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True)
    banner = room.stats["1-1"]["native_moves"][BANNER]
    transfer = room.stats["1-2"]["native_moves"][INHERITOR]
    assert banner["tp"] == 4 and not banner["all_tp"]
    assert transfer["tp"] == 1 and transfer["all_tp"]
    motivation = "BATTLE_ABILITY_MOTIVATION"
    assert room.stats["1-2"]["native_moves"][motivation]["buff_sync"]
    assert room.stats["2-1"]["native_moves"]["BATTLE_ABILITY_TWO_STAGE_THRUST"]["tp"] == 1

    def order(action, target=None, seat=1):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    def report(tp):
        entries = [
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(tp.get(key, unit['tp']))}:"
            f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items()
        ]
        return "south@" + ";".join(entries)

    def reject(action, payload):
        before = json.dumps(room.view(1)["units"])
        try:
            order(action, payload)
        except ValueError:
            assert json.dumps(room.view(1)["units"]) == before
        else:
            raise AssertionError(f"{action}: invalid TP command accepted")

    order("ready")
    order("ready", seat=2)
    room.begin_turn("1-1")
    room.units["1-1"].update(cell="9:11", tp=4)
    room.units["1-2"].update(cell="9:12", tp=2)
    room.units["1-3"].update(cell="8:11", tp=3)
    order("native_begin", f"{BANNER}@9:11")
    order("native_result", report({"1-1": 0, "1-2": 3, "1-3": 4}))
    assert room.replays[-1]["tp_units"] == {"1-2": 1, "1-3": 1}
    assert all(unit["hp"] == unit["max_hp"] for unit in room.units.values())
    assert "1-2:0:1" in state_line("abcdefabcdef", room.view(2), 0, 0)
    assert "1-2:0:1" not in state_line("abcdefabcdef", room.view(1), 0, 0)

    room.begin_turn("1-2")
    room.units["1-2"]["tp"] = 0
    reject("native_begin", f"{INHERITOR}@9:11")
    room.units["1-2"]["tp"] = 5
    room.units["1-1"]["tp"] = 3
    reject("native_begin", f"{motivation}@9:11")
    order("native_begin", f"{INHERITOR}@9:11")
    reject("native_result", report({"1-1": 5, "1-2": 1}))
    order("native_result", report({"1-1": 5, "1-2": 0}))
    assert room.units["1-1"]["tp"] == 5 and room.units["1-2"]["tp"] == 0
    assert room.replays[-1]["tp_units"] == {"1-1": 2}
    assert room.actions_left == 0 and not room.moved
    reject("native_begin", f"{INHERITOR}@9:11")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
    print("TP donation, gain caps, replay delivery and invalid results verified")
