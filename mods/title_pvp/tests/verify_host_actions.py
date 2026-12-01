"""Verify remote input and host-only native result ownership."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steam_game import state_line
from sync_match import Match


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-host-actions.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True)

    def handoff(actor, hp_updates=None):
        rows = [
            f"{key}:{(hp_updates or {}).get(key, unit['hp'])}:{int(unit['tp'])}:"
            f"{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items() if unit["hp"] > 0
        ]
        return actor + "@" + ";".join(rows)

    def order(seat, action, target=None, revision=None):
        room.command(seat, dict(action=action, target=target,
                                revision=room.revision if revision is None else revision))

    def reject(seat, action, target=None, revision=None):
        before = json.dumps(room.units), room.revision, room.remote_order
        try:
            order(seat, action, target, revision)
        except ValueError:
            assert before == (json.dumps(room.units), room.revision, room.remote_order)
        else:
            raise AssertionError(f"{seat} could perform {action}")

    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    room.units["1-1"].update(cell="9:11")
    room.units["2-1"].update(cell="10:11")
    command = "BATTLE_ABILITY_TWO_STAGE_THRUST@9:11"
    reject(1, "native_begin", command)
    reject(2, "native_begin", "BATTLE_ABILITY_RUN_THROUGH@9:11")
    order(2, "native_begin", command)
    lease = room.revision
    assert f"|{command}|" in state_line("0123456789ab", room.view(1), 0, 0)
    report = "west@1-1:496:445:2:2:9:11:west;2-1:448:448:3:2:10:11:east"
    reject(2, "native_result", report)
    reject(2, "native_abort")
    reject(2, "native_begin", command)
    order(1, "native_result", report)
    assert room.units["1-1"]["hp"] == 445
    assert room.remote_order is None
    assert "1-1:-51:0:0" in state_line("0123456789ab", room.view(2), 0, 0)
    assert "1-1:-51:0:0" not in state_line("0123456789ab", room.view(1), 0, 0)
    reject(1, "native_result", report, lease)
    order(2, "wait")
    assert room.schedule == 2
    assert room.view(2)["completed_turns"] == []
    reject(1, "engine_next", "1-1")
    reject(1, "engine_next", handoff("1-1").rsplit(";", 1)[0])
    reject(2, "engine_next", handoff("1-1", {"1-1": 440}))
    order(1, "engine_next", handoff("1-1", {"1-1": 440}))
    assert room.active == "1-1" and room.units["1-1"]["hp"] == 440
    assert room.view(1)["completed_turns"] == room.view(2)["completed_turns"] == ["2-1"]
    assert "|1-1|2-1|" in state_line("0123456789ab", room.view(2), 0, 0)
    print("Host-only settlement, remote targeting, duplicate rejection, and native CT handoff verified.")

    room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    room.units["1-1"]["cell"] = "9:11"
    room.units["2-1"]["cell"] = "10:11"
    assert room.stats["2-1"]["native_moves"]["basic"]["command_id"] == "BATTLE_WEAPON_RANK3_P002"
    order(2, "native_begin", "basic@9:11")
    reject(2, "native_result", report)
    order(1, "native_result", report)
    assert room.units["1-1"]["hp"] == 445

    setup = json.loads((folder / "demo-turn-priority.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "1-1")
    for key, cell in {"1-1": "9:11", "1-2": "8:11", "1-3": "10:11"}.items():
        room.units[key]["cell"] = cell

    def settle(effect):
        order(1, "native_begin", f"BATTLE_ABILITY_{effect}@8:11")
        receipt = "east@" + ";".join(
            f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{0 if key == '1-1' else int(u['tp'])}:"
            f"{u['cell']}:{u['facing']}" for key, u in room.units.items())
        order(1, "native_result", receipt)

    settle("URGENT")
    order(1, "wait")
    assert room.schedule == 2
    # The next actor must be whatever the host engine reports.
    order(1, "engine_next", handoff("1-2"))
    assert room.active == "1-2"
    order(1, "wait")
    order(1, "engine_next", handoff("1-1"))
    room.units["1-1"]["tp"] = 3
    settle("MULTI_ACTION")
    order(1, "wait")
    order(1, "engine_next", handoff("1-2"))
    order(1, "move_wait", "8:12@west")
    assert room.active == "1-2" and room.schedule is None and not room.moved
    order(1, "wait")
    assert room.schedule == 1
    print("Weapon attack, native priority and chained movement CT verified.")


def verify_added_heroes(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for hero, ability, blocked, heals, hp_cost in (
        ("p013", "CURA", None, True, 0),
        ("p021", "THREE_STAGE_THRUST", None, False, 0),
        ("p022", "LONG_DISTANCE", None, False, 0),
        ("p026", "HADOUKEN", "FOOT_SWEEP", False, 0),
        ("p027", "THROWING_STONE_P027", None, False, 0),
        ("p013", "SELF_SAC", None, True, 25),
        ("p016", "LOD_SLASH_P", None, False, 25),
        ("p030", "QUAKE", None, False, 0),
        ("p030", "REFRESH_WATER", None, True, 0),
        ("p028", "HP5_ATK", None, False, 0),
        ("p028", "HP7_ATK", None, False, 0),
    ):
        for seat in (1, 2):
            setup = json.loads((Path(__file__).with_name("teleport-match.json")).read_bytes())
            setup["teams"][seat - 1][0]["unit"] = hero
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
            actor, ally, enemy = f"{seat}-1", f"{seat}-2", f"{3-seat}-1"

            def order(player, action, target=None):
                room.command(player, dict(action=action, target=target, revision=room.revision))

            order(1, "ready")
            order(2, "ready")
            order(1, "engine_next", actor)
            room.units[actor]["cell"] = "9:11"
            room.units[ally]["cell"] = "8:11"
            room.units[enemy]["cell"] = "10:11"
            target = ally if heals or (hero == "p027" and seat == 2) else enemy
            room.units[target]["hp"] -= 50
            target_hp = room.units[target]["hp"]
            actor_hp = room.units[actor]["hp"]
            command = "BATTLE_ABILITY_" + ability
            moves = room.stats[actor]["native_moves"]
            cost = int(moves[command]["tp"])
            if hp_cost or hero in {"p027", "p028", "p030"}:
                assert command not in room.stats[actor]["moves"]
            all_tp = ability == "HP7_ATK"
            assert moves[command]["all_tp"] == all_tp
            room.units[actor]["tp"] = 4 if all_tp else cost
            if blocked:
                assert "BATTLE_ABILITY_" + blocked in room.stats[actor]["native_blocked"]
            order(seat, "native_begin", f"{command}@{room.units[target]['cell']}")
            assert (room.remote_order is not None) == (seat == 2)
            delta = 25 if heals else -25
            rows = []
            for key, unit in room.units.items():
                hp, tp = unit["hp"], int(unit["tp"])
                after_hp = hp + (delta if key == target else 0) - (hp_cost if key == actor else 0)
                rows.append(f"{key}:{hp}:{after_hp}:{tp}:"
                            f"{0 if key == actor else tp}:{unit['cell']}:{unit['facing']}")
            if all_tp:
                rejected = [row.replace(":4:0:", ":4:1:") if row.startswith(actor + ":") else row for row in rows]
                try:
                    order(1, "native_result", "east@" + ";".join(rejected))
                except ValueError:
                    assert room.units[actor]["tp"] == 4 and room.native_pending is not None
                else:
                    raise AssertionError("HP7 accepted a receipt that retained TP")
                # The authoritative host's TP can differ from the room before the action.
                rows = [row.replace(":4:0:", ":3:0:") if row.startswith(actor + ":") else row for row in rows]
            order(1, "native_result", "east@" + ";".join(rows))
            assert room.units[target]["hp"] == target_hp + delta
            assert room.units[actor]["hp"] == actor_hp - hp_cost
            assert room.units[actor]["tp"] == 0 and not room.remote_order
    print("Both seats can use the added heroes' tested commands through host settlement.")


def verify_charge_handoff(folder, hero, ability, shape, target, hit_units):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((Path(__file__).with_name("teleport-match.json")).read_bytes())
    setup["teams"][1][0]["unit"] = hero
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True)

    def order(seat, action, target=None):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    caster = room.units["2-1"]
    move = room.stats["2-1"]["native_moves"][ability]
    assert move["shape"] == shape and move["delayed"]
    if shape == "STRAIGHT":
        room.units["1-1"]["cell"] = "9:10"
        room.units["1-2"]["cell"] = "9:11"
    else:
        room.units["1-1"]["cell"] = "9:8"
    caster["tp"] = 4
    charge = f"{ability}@{target}"
    order(2, "native_begin", charge)
    assert room.remote_order and not room.replays
    rows = []
    for key, unit in room.units.items():
        hp, tp = unit["hp"], int(unit["tp"])
        rows.append(f"{key}:{hp}:{hp}:{tp}:{0 if key == '2-1' else tp}:"
                    f"{unit['cell']}:{unit['facing']}")
    order(1, "native_result", "south@" + ";".join(rows))
    assert room.schedule == 3 and not room.remote_order and not room.replays
    assert room.units["2-1"]["tp"] == 0 and not room.view(2)["reachable"]
    before_hp = {key: unit["hp"] for key, unit in room.units.items()}
    rows = [
        f"{key}:{unit['hp'] - (50 if key in hit_units else 0)}:{int(unit['tp'])}:"
        f"{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    ]
    order(1, "engine_next", "1-1@" + ";".join(rows))
    assert room.active == "1-1"
    assert all(unit["hp"] == before_hp[key] - (50 if key in hit_units else 0)
               for key, unit in room.units.items())
    print(f"{ability}: registration closes input and delayed damage arrives via host handoff.")


def verify_overheal_transport(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    combat = rules["units"]["p013"]["combat"]
    ability = "BATTLE_ABILITY_OVER_HEAL"
    move = combat["native_moves"][ability]
    assert move["overheal"] and ability not in combat["moves"]
    setup = json.loads((Path(__file__).with_name("teleport-match.json")).read_bytes())
    setup["teams"][0][0]["unit"] = "p013"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True)

    def order(action, target=None, seat=1):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    order("ready")
    order("ready", seat=2)
    order("engine_next", "1-1")
    room.units["1-1"]["cell"] = "9:11"
    room.units["1-1"]["tp"] = int(move["tp"])
    target = room.units["1-2"]
    target["cell"] = "10:11"
    excess = target["max_hp"] + 30
    try:
        order("native_begin", f"{ability}@10:11")
    except ValueError as error:
        assert "超量治疗" in str(error)
    else:
        raise AssertionError("Overheal opened without the isolated bridge")
    room.overheal_bridge = True
    order("native_begin", f"{ability}@10:11")
    rows = [
        f"{key}:{unit['hp']}:{excess if key == '1-2' else unit['hp']}:{int(unit['tp'])}:"
        f"{0 if key == '1-1' else int(unit['tp'])}:"
        f"{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    ]
    order("native_result", "east@" + ";".join(rows))
    assert room.units["1-2"]["hp"] == excess
    order("wait")
    rows = [
        f"{key}:{excess - 10 if key == '1-2' else unit['hp']}:{int(unit['tp'])}:"
        f"{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    ]
    order("engine_next", "2-1@" + ";".join(rows))
    assert room.units["1-2"]["hp"] == excess - 10
    assert f"1-2,10:11,{excess - 10},{target['max_hp']}," in state_line("0123456789ab", room.view(2), 0, 0)
    print("The room and file snapshot retain host-reported overheal through handoff.")


def verify_status_receipts(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-status.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)

    def order(seat, action, target=None):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    def handoff(actor, receipt):
        rows = [
            f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        ]
        order(1, "engine_next", actor + "@" + ";".join(rows) + "@S:" + receipt)

    order(1, "ready")
    order(2, "ready")
    empty = "1-1:0:0:0;1-2:0:0:0;2-1:0:0:0;2-2:0:0:0"
    handoff("2-1", empty)
    room.units["2-1"]["cell"] = "9:10"
    room.units["1-1"]["cell"] = "9:13"
    order(2, "native_begin", "BATTLE_ABILITY_BLIND_ARROW@9:13")
    rows = [
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp']) - (key == '2-1')}:"
        f"{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    ]
    report = "north@" + ";".join(rows) + "@S:"
    for bad in ("1-1:0:3:0", empty.replace("1-2:0:0:0", "1-2:0:3:0")):
        revision = room.revision
        try:
            order(1, "native_result", report + bad)
        except ValueError:
            assert room.revision == revision and not room.statuses["1-1"]
        else:
            raise AssertionError("Invalid status receipt was accepted")
    order(1, "native_result", report + empty.replace("1-1:0:0:0", "1-1:0:3:0"))
    assert room.statuses["1-1"] == {"B": (3, "2-1", "B")}
    assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|1-1:B:3:2-1:B\n")
    order(2, "wait")
    handoff("1-1", empty.replace("1-1:0:0:0", "1-1:0:3:0"))
    order(1, "wait")
    handoff("1-1", empty.replace("1-1:0:0:0", "1-1:0:2:0"))
    assert room.statuses["1-1"] == {"B": (2, "2-1", "B")}
    order(1, "wait")
    handoff("1-1", empty)
    assert not room.statuses["1-1"]
    room.units["1-1"].update(cell="9:11", tp=3)
    order(1, "native_begin", "BATTLE_ABILITY_SLEEPY_DAGGER@9:10")
    rows = [
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp']) - 2 * (key == '1-1')}:"
        f"{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    ]
    order(1, "native_result", "north@" + ";".join(rows) + "@S:" + empty.replace("2-1:0:0:0", "2-1:0:0:2"))
    assert room.statuses["2-1"] == {"S": (2, "1-1", "S")}
    order(1, "wait")
    handoff("1-2", empty.replace("2-1:0:0:0", "2-1:0:0:1"))
    assert room.statuses["2-1"] == {"S": (1, "1-1", "S")}
    order(1, "wait")
    handoff("2-1", empty)
    assert not room.statuses["2-1"]
    room.units["1-1"]["cell"] = "9:15"
    order(2, "native_begin", "basic@9:15")
    assert room.remote_order == {"skill": "basic", "cell": "9:15"}
    order(1, "native_reject")
    try:
        order(2, "native_begin", "BATTLE_ABILITY_BLIND_ARROW@9:15")
    except ValueError as error:
        assert "射程" in str(error)
    else:
        raise AssertionError("Unchanged skill range accepted an out-of-range target")
    print("Host status receipts validate the recipient and round-trip duration, source and removal.")


def verify_status_origins(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-status.json").read_bytes())
    for hero, ability, cell, origin, kind, turns, receipt in (
        ("p009", "TRANQUILIZER", "9:10", "T", "S", 2, "0:0:2"),
        ("p020", "BREAK_SKULL", "9:11", "K", "S", 3, "0:0:3"),
        ("p012", "POISON_DANCE", "9:11", "G", "P", 4, "4:0:0"),
    ):
        setup["teams"][1][0]["unit"] = hero
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)

        def order(seat, action, target=None):
            room.command(seat, dict(action=action, target=target, revision=room.revision))

        order(1, "ready")
        order(2, "ready")
        handoff = ";".join(f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
                           for key, unit in room.units.items())
        order(1, "engine_next", "2-1@" + handoff + "@S:1-1:0:0:0;1-2:0:0:0;2-1:0:0:0;2-2:0:0:0")
        skill = "BATTLE_ABILITY_" + ability
        move = room.stats["2-1"]["native_moves"][skill]
        assert move["status"] == origin
        room.units["2-1"].update(cell=cell, tp=int(move["tp"]))
        room.units["1-1"]["cell"] = "9:12"
        order(2, "native_begin", f"{skill}@9:12")
        rows = ";".join(f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
                        f"{0 if key == '2-1' else int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
                        for key, unit in room.units.items())
        order(1, "native_result", "north@" + rows + f"@S:1-1:{receipt};1-2:0:0:0;2-1:0:0:0;2-2:0:0:0")
        assert room.statuses["1-1"] == {kind: (turns, "2-1", origin)}
        assert state_line("0123456789ab", room.view(2), 0, 0).endswith(f"|1-1:{kind}:{turns}:2-1:{origin}\n")
    print("Three weapon commands preserve distinct original status sources in the guest snapshot.")


def verify_mixed_hp_line(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    skill = "BATTLE_ABILITY_DIV_BEAM"
    for seat in (1, 2):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p018"
        actor, ally, enemy, side_target = f"{seat}-1", f"{seat}-2", f"{3-seat}-1", f"{3-seat}-2"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
        room.begin_turn(actor)
        for key, cell in ((actor, "9:9"), (ally, "9:11"), (enemy, "9:13"), (side_target, "10:11")):
            room.units[key]["cell"] = cell
        room.units[actor]["tp"] = 5
        room.units[ally]["hp"] -= 80
        move = room.stats[actor]["native_moves"][skill]
        assert move["target"] == "FOR_ALL" and move["impact"] == "MIXED_HP_LINE" and move["tp"] == 4
        assert skill not in room.stats[actor]["moves"]
        try:
            room.begin_native(seat, f"{skill}@10:11")
        except ValueError as error:
            assert "同轴" in str(error) and room.native_pending is None
        else:
            raise AssertionError("Div Beam accepted a diagonal selection")
        room.begin_native(seat, f"{skill}@9:10")
        if seat == 2:
            assert room.view(1)["remote_order"] == {"skill": skill, "cell": "9:10"}
        changes = {ally: 70, enemy: -55}
        rows = ";".join(
            f"{key}:{unit['hp']}:{unit['hp'] + changes.get(key, 0)}:{int(unit['tp'])}:"
            f"{int(unit['tp']) - 4 * (key == actor)}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        report = "north@" + rows
        try:
            room.finish_native(2, report)
        except ValueError:
            assert room.units[actor]["tp"] == 5
        else:
            raise AssertionError("Guest submitted an authoritative Div Beam result")
        room.finish_native(1, report)
        assert room.units[actor]["tp"] == 1
        assert room.view(2)["impact"]["units"] == changes
        snapshot = state_line("0123456789ab", room.view(2), 0, 0)
        assert f"{ally}:70:0:0" in snapshot and f"{enemy}:-55:0:0" in snapshot
    print("Both seats can select Div Beam and receive the host's distinct ally healing and enemy damage.")


def verify_status_cure(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-status.json").read_bytes())
    setup["teams"][0][0]["unit"] = "p005"
    skill = "BATTLE_ABILITY_STATUS_CURE_MAGIC"
    for bridge in (False, True):
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=bridge)
        room.begin_turn("1-1")
        room.units["1-1"].update(cell="9:10", tp=3)
        room.units["1-2"]["cell"] = "9:11"
        move = room.stats["1-1"]["native_moves"][skill]
        assert move["status"] == "C" and move["tp"] == 1 and not move["heals_hp"]
        assert skill not in room.stats["1-1"]["moves"]
        try:
            room.begin_native(1, f"{skill}@9:11")
        except ValueError as error:
            assert not bridge and "异常状态" in str(error)
            continue
        assert bridge
        room.statuses = {
            "1-1": {}, "1-2": {"P": (3, "2-1", "P"), "B": (2, "2-1", "B")},
            "2-1": {}, "2-2": {"S": (1, "1-2", "S")},
        }
        rows = ";".join(
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
            f"{int(unit['tp']) - (key == '1-1')}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        report = "north@" + rows + "@S:1-1:0:0:0;1-2:0:0:0;2-1:0:0:0;2-2:0:0:1"
        room.finish_native(1, report)
        assert room.units["1-1"]["tp"] == 2 and not room.statuses["1-2"]
        assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|2-2:S:1:1-2:S\n")
    print("Heal What Ails You removes multiple tracked ailments without healing HP.")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    verify(folder)
    verify_added_heroes(folder)
    verify_overheal_transport(folder)
    verify_status_receipts(folder)
    verify_status_origins(folder)
    verify_status_cure(folder)
    verify_mixed_hp_line(folder)
    verify_charge_handoff(folder, "p014", "BATTLE_ABILITY_HEAVY_SMASH", "AROUND", "9:7", {"1-1"})
    verify_charge_handoff(folder, "p022", "BATTLE_ABILITY_PENETRATE_ARROW_II", "STRAIGHT",
                          "9:11", {"1-1", "1-2"})
