"""Verify remote input and host-only native result ownership."""
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buff_schema import BUFF_IDS
from match_rules import MAX_NATIVE_REPORT_LENGTH, MAX_TEAM_UNITS
from steam_game import read_order, state_line
from sync_match import Match


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-host-actions.json").read_bytes())
    confirmed_parameter = "AlternateAnimationRow"
    rules["animation_attack_parameters"] = [confirmed_parameter]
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
    order(2, "ready", revision=0)
    order(1, "engine_next", "2-1")
    origin = room.units["2-1"]["cell"]
    far_tile = next(cell for cell in room.board if cell != origin and cell not in room.reachable()
                    and all(unit["cell"] != cell for unit in room.units.values()))
    order(2, "move", far_tile)
    assert room.remote_order["skill"] == "field_move" and room.units["2-1"]["cell"] == origin
    order(1, "native_reject")
    assert room.units["2-1"]["cell"] == origin and not room.moved
    order(2, "move", far_tile)
    prior_facing = room.units["2-1"]["facing"]

    def move_result(cell, *, damage=0):
        rows = ";".join(
            f"{key}:{unit['hp']}:{unit['hp'] - (damage if key == '2-1' else 0)}:"
            f"{int(unit['tp'])}:{int(unit['tp'])}:"
            f"{cell if key == '2-1' else unit['cell']}:{'west' if key == '2-1' else unit['facing']}"
            for key, unit in room.units.items()
        )
        return f"none@{rows}@MV:arrived"

    pending_move = deepcopy(room)
    order(1, "native_reject")
    outside_board = "99:99"
    assert outside_board not in room.board
    order(2, "move", outside_board)
    assert room.remote_order == {"skill": "field_move", "cell": outside_board, "destination": None}
    order(1, "native_result", move_result(outside_board))
    assert room.view(2)["units"]["2-1"]["cell"] == outside_board
    reject(2, "move", far_tile)
    order(2, "wait")
    order(1, "engine_next", handoff("1-1"))
    order(1, "native_begin", f"basic@{outside_board}")
    order(1, "native_reject")
    assert "98:99" not in room.board
    order(1, "native_begin", "basic@98:99")
    order(1, "native_reject")
    reject(1, "native_begin", "basic@999:999")
    room = pending_move

    reject(1, "native_result", "confirmed")
    reject(1, "native_result", move_result(origin))
    reject(2, "native_result", move_result(far_tile))
    order(1, "native_result", move_result(far_tile))
    assert room.units["2-1"]["cell"] == far_tile and room.moved and room.view(2)["undo_move"]
    order(2, "undo_move")
    assert room.units["2-1"]["cell"] == origin and room.units["2-1"]["facing"] == prior_facing
    assert not room.moved and not room.view(2)["undo_move"]

    before_hazard = deepcopy(room)
    order(2, "move", far_tile)
    hp_before_move = room.units["2-1"]["hp"]
    order(1, "native_result", move_result(far_tile, damage=1))
    assert room.units["2-1"]["hp"] == hp_before_move - 1 and not room.view(2)["undo_move"]
    reject(2, "undo_move")
    room = before_hazard
    room.units["1-1"].update(cell="9:11")
    room.units["2-1"].update(cell="10:11")
    command = "BATTLE_ABILITY_TWO_STAGE_THRUST@9:11"
    reject(1, "native_begin", command)
    reject(2, "native_begin", "BATTLE_ABILITY_RUN_THROUGH@9:11")
    order(2, "native_begin", command)
    lease = room.revision
    assert f"|{command}|" in state_line("0123456789ab", room.view(1), 0, 0)
    defender_hp = room.units["1-1"]["hp"]
    attacker_hp = room.units["2-1"]["hp"]
    report = (f"west@1-1:{defender_hp}:{defender_hp - 51}:2:2:9:11:west;"
              f"2-1:{attacker_hp}:{attacker_hp}:3:2:10:11:east")
    reject(2, "native_result", report)
    reject(2, "native_abort")
    reject(2, "native_begin", command)
    without_clip = deepcopy(room)
    without_clip.command(1, dict(action="native_result", target=report + "@AC:UnknownRow", revision=lease))
    assert without_clip.replays[-1]["attack_clip"] is None
    order(1, "native_result", report + "@AC:" + confirmed_parameter)
    assert room.units == without_clip.units
    assert room.units["1-1"]["hp"] == defender_hp - 51
    assert room.remote_order is None
    assert f",{command.split('@')[0]},9:11,-,0,{confirmed_parameter}/10:11!1-1:9:11:1:-" in state_line(
        "0123456789ab", room.view(2), 0, 0).split("|")[9]
    assert state_line("0123456789ab", room.view(1), 0, 0).rstrip().split("|")[9] == "-"
    reject(1, "native_result", report, lease)
    order(2, "wait")
    assert room.schedule == 2
    assert room.view(2)["completed_turns"] == []
    reject(1, "engine_next", "1-1")
    reject(1, "engine_next", handoff("1-1").rsplit(";", 1)[0])
    reject(2, "engine_next", handoff("1-1", {"1-1": 440}))
    full_hp = room.units["2-1"]["max_hp"]
    assert room.units["2-1"]["hp"] == full_hp
    reject(1, "engine_next", handoff("1-1", {"1-1": defender_hp + 1}))
    reject(1, "engine_next", handoff("1-1", {"2-1": 10000}))
    order(1, "engine_next", handoff("1-1", {"1-1": 440, "2-1": full_hp + 20}))
    assert room.active == "1-1" and room.units["1-1"]["hp"] == 440
    assert room.units["2-1"]["hp"] == room.units["2-1"]["max_hp"] == full_hp + 20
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
    assert room.units["1-1"]["hp"] == defender_hp - 51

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
    reject(1, "native_begin", "BATTLE_ABILITY_MULTI_ACTION@9:11")
    settle("MULTI_ACTION")
    order(1, "wait")
    order(1, "engine_next", handoff("1-2"))
    order(1, "move_wait", "8:12@west")
    rows = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp'])}:"
        f"{'8:12:west' if key == '1-2' else unit['cell'] + ':' + unit['facing']}"
        for key, unit in room.units.items()
    )
    order(1, "native_result", f"none@{rows}@MV:arrived")
    assert room.active == "1-2" and room.schedule is None and not room.moved
    order(1, "wait")
    assert room.schedule == 1
    print("Weapon attack, native priority and chained movement CT verified.")

    double_turn = "BATTLE_ABILITY_DOUBLE_TURN"
    for seat in (1, 2):
        setup = json.loads((Path(__file__).with_name("teleport-match.json")).read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p015"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
        actor, ally, enemy = f"{seat}-1", f"{seat}-2", f"{3-seat}-1"
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", actor)
        room.units[actor].update(cell="9:11", tp=3)
        room.units[ally]["cell"] = "8:11"
        room.units[enemy]["cell"] = "10:11"
        reject(seat, "native_begin", f"{double_turn}@8:11")
        reject(seat, "native_begin", f"{double_turn}@10:11")
        order(seat, "native_begin", f"{double_turn}@9:11")
        assert room.units[actor]["tp"] == 3
        rows = ";".join(
            f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{0 if key == actor else int(u['tp'])}:"
            f"{u['cell']}:{u['facing']}" for key, u in room.units.items()
        )
        if seat == 2:
            reject(2, "native_result", "east@" + rows)
        order(1, "native_result", "east@" + rows)
        assert room.units[actor]["tp"] == 0 and room.extra_series == {actor}
        order(seat, "wait")
        order(1, "engine_next", handoff(actor))
        assert room.active == actor and room.repeat_active and not room.moved and not room.acted
        next_tp = room.units[actor]["tp"]
        order(seat, "wait")
        assert room.active == actor and room.schedule is None and not room.repeat_active
        assert room.units[actor]["tp"] == next_tp and not room.moved and room.actions_left > 0
        order(seat, "wait")
        order(1, "engine_next", handoff(enemy))
        assert room.active == enemy and not room.repeat_active and not room.extra_series
    print("Both seats can self-cast Double Turn and receive one host-reported extra series.")


def verify_added_heroes(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for hero, ability, blocked, heals, hp_cost in (
        ("p013", "CURA", None, True, 0),
        ("p021", "THREE_STAGE_THRUST", None, False, 0),
        ("p022", "LONG_DISTANCE", None, False, 0),
        ("p026", "HADOUKEN", None, False, 0),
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
    order(1, "native_result", "south@" + ";".join(rows) + "@CH:S2-1")
    assert room.schedule == 3 and not room.remote_order and not room.replays
    revision, skill, cell = room.charges["2-1"]
    assert (skill, cell) == (ability, target)
    assert room.units["2-1"]["tp"] == 0 and not room.view(2)["reachable"]
    before_hp = {key: unit["hp"] for key, unit in room.units.items()}
    rows = [
        f"{key}:{unit['hp'] - (50 if key in hit_units else 0)}:{int(unit['tp'])}:"
        f"{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    ]
    order(1, "engine_next", "1-1@" + ";".join(rows) + f"@CH:R2-1:{revision}")
    assert room.active == "1-1"
    assert not room.charges and room.charge_events[-1][1:4] == ("R", "2-1", revision)
    assert all(unit["hp"] == before_hp[key] - (50 if key in hit_units else 0)
               for key, unit in room.units.items())
    print(f"{ability}: registration closes input and delayed damage arrives via host handoff.")


def verify_charged_fire(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((Path(__file__).with_name("teleport-match.json")).read_bytes())
    setup["teams"][0][0]["unit"] = "p004"
    setup["teams"][0][1]["unit"] = "p014"
    for interrupted in (False, True):
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     ice_test=True, terrain_bridge=True)
        actor, second, victim = "1-1", "1-2", "2-1"
        origin, target = "9:11", "9:9"
        room.begin_turn(actor)
        room.units[actor].update(cell=origin, tp=3)
        room.units[victim]["cell"] = target
        skill = "BATTLE_ABILITY_FIRE_001"
        room.begin_native(1, f"{skill}@{target}")

        def order(verb, report, *, seat=1, revision=None):
            room.command(seat, dict(action=verb, target=report,
                                    revision=room.revision if revision is None else revision))

        def reject(verb, report, **kwargs):
            before = room.revision, dict(room.charges), list(room.charge_events), room.burning.copy()
            try:
                order(verb, report, **kwargs)
            except ValueError:
                assert before == (room.revision, room.charges, room.charge_events, room.burning)
            else:
                raise AssertionError((verb, report))

        rows = ";".join(
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        reject("native_result", "north@" + rows)
        reject("native_result", "north@" + rows + "@CH:S1-1;S1-1")
        order("native_result", "north@" + rows + "@CH:S1-1")
        assert room.units[actor]["tp"] == 3 and not room.burning
        registered = room.charges[actor][0]
        assert f"|CH:1-1:{registered}:{skill}:{target}/{registered}:S:1-1:{registered}" in state_line(
            "0123456789ab", room.view(2), 0, 0)

        # A second pending caster resolves in the same handoff.
        room.charges[second] = (registered - 1, "BATTLE_ABILITY_HEAVY_SMASH", "11:15")
        hp = room.units[victim]["hp"]
        rows = ";".join(
            f"{key}:{unit['hp'] - (0 if interrupted or key != victim else 50)}:"
            f"{0 if key == actor and not interrupted else int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        handoff = f"{victim}@{rows}"
        duplicate = f"R{actor}:{registered}"
        reject("engine_next", handoff + f"@CB:{target}@CH:{duplicate};{duplicate}")
        reject("engine_next", handoff + f"@CB:{target}@CH:C{actor}:{registered}")
        reject("engine_next", handoff + f"@CB:9:15@CH:{duplicate}")
        reject("engine_next", handoff + f"@CH:{duplicate}")
        hp_and_tp = (hp, 3) if interrupted else (hp - 50, 0)
        outcome = "C" if interrupted else "R"
        terrain = "" if interrupted else f"@CB:{target}"
        report = handoff + terrain + f"@CH:C{second}:{registered - 1};{outcome}{actor}:{registered}"
        reject("engine_next", report, seat=2)
        handoff_revision = room.revision
        order("engine_next", report)
        assert (room.units[victim]["hp"], room.units[actor]["tp"]) == hp_and_tp
        assert not room.charges and [e[1:3] for e in room.charge_events[-2:]] == [("C", second), (outcome, actor)]
        assert room.burning == (set() if interrupted else {target})
        reject("engine_next", report, revision=handoff_revision)
    print("Charge handoff distinguishes interruption from release, preserves order, and atomically mirrors Sunfall fire.")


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
    order(2, "native_begin", "BATTLE_ABILITY_BLIND_ARROW@9:15")
    assert room.remote_order == {"skill": "BATTLE_ABILITY_BLIND_ARROW", "cell": "9:15"}
    order(1, "native_reject")
    assert room.native_pending is None and room.active == "2-1"
    print("Host status receipts validate the recipient and round-trip duration, source and removal.")


def verify_exact_status_receipts(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-status.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
    room.begin_turn("1-1")
    room.units["1-1"].update(cell="9:10", tp=3)
    room.units["2-1"]["cell"] = "9:11"
    room.statuses = {"2-1": {"P": (3, "1-1", "P", "P")}}
    room.begin_native(1, "BATTLE_ABILITY_POISON_THROW@9:11")
    rows = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (key == '1-1')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    prefix = f"north@{rows}@S:X;1-1:-;1-2:-;2-1:"
    for bad_slot in ("P3MP10", "P3MB11", "P3MP11-P2PP11", "P3PM00-"):
        try:
            room.finish_native(1, prefix + bad_slot + ";2-2:-")
        except ValueError:
            assert room.statuses["2-1"] == {"P": (3, "1-1", "P", "P")}
        else:
            raise AssertionError(f"Invalid exact status slot accepted: {bad_slot}")
    room.finish_native(1, prefix + "P3MP11-B2BD21;2-2:P2P000")
    assert room.statuses["2-1"] == {"P": (3, "1-1", "P", "M"), "B": (2, "2-1", "D", "B")}
    assert room.statuses["2-2"] == {"P": (2, "-", "0", "P")}
    assert state_line("0123456789ab", room.view(2), 0, 0).endswith(
        "|2-1:B:2:2-1:D:B;2-1:P:3:1-1:P:M;2-2:P:2:-:0:P\n")
    legacy = "1-1:0:0:0;1-2:0:0:0;2-1:3:2:0;2-2:2:0:0"
    for statuses, effect in ((room.statuses, None), ({}, "M")):
        room.statuses = statuses
        try:
            room.read_status_receipt(legacy, room.units, effect=effect)
        except ValueError as error:
            assert "精确回报" in str(error)
        else:
            raise AssertionError("Legacy receipt cannot identify the Medina poison variant")
    keys = [f"{seat}-{slot}" for seat in (1, 2) for slot in range(1, MAX_TEAM_UNITS + 1)]
    max_units = ";".join(f"{key}:99999:99999:999:999:9999:9999:north" for key in keys)
    max_statuses = ";".join(f"{key}:P9MM00-B9BD23-S9SK23" for key in keys)
    assert len(f"north@{max_units}@S:X;{max_statuses}@O:hit") <= MAX_NATIVE_REPORT_LENGTH
    slots = "P9MM00-B9BD23-S9SK23-I9I011-R9R011-A9A011-E9E011-V9V011-F9F011-Y9Y011"
    expanded = ";".join(f"{key}:{slots}" for key in keys)
    buffs = ";".join(f"{key}:" + "9" * len(BUFF_IDS) for key in keys)
    report = f"north@{max_units}@S:X;{expanded}@V:{buffs}@O:hit"
    assert 768 < len(report) <= MAX_NATIVE_REPORT_LENGTH
    header = "0123456789ab 99999999 99999999"
    for verb in ("native_result", "engine_next"):
        line = f"{header} {verb} {report}\n"
        assert read_order(StringIO(line))[5] == report
        assert read_order(StringIO(line + "unexpected")) is None
        assert read_order(StringIO(f"{header} {verb} " + "Z" * (MAX_NATIVE_REPORT_LENGTH + 1) + "\n")) is None
    assert read_order(StringIO(f"{header} native_begin {report}\n")) is None
    print("Exact status receipts preserve independent row, source and attack at equal duration.")


def verify_regeneration(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-status.json").read_bytes())
    setup["teams"][1][0]["unit"] = "p013"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
    room.begin_turn("2-1")
    room.units["2-1"]["tp"] = 3
    wounded = room.units["2-2"]
    wounded["hp"] -= 90
    skill = "BATTLE_ABILITY_REGEN"
    move = room.stats["2-1"]["native_moves"][skill]
    assert move["status"] == "R" and not move["heals_hp"] and move["tp"] == 1
    room.begin_native(2, f"{skill}@{wounded['cell']}")
    assert room.remote_order == {"skill": skill, "cell": wounded["cell"]}
    rows = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (key == '2-1')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    room.finish_native(1, f"south@{rows}@S:X;1-1:-;1-2:-;2-1:-;2-2:R3R021")
    assert room.units["2-1"]["tp"] == 2 and room.units["2-2"]["hp"] == wounded["hp"]
    assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|2-2:R:3:2-1:0:R\n")
    room.await_engine(0)
    handoff = ";".join(
        f"{key}:{unit['hp'] + (30 if key == '2-2' else 0)}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    room.accept_engine_turn(f"2-2@{handoff}@S:X;1-1:-;1-2:-;2-1:-;2-2:R2R021")
    assert room.units["2-2"]["hp"] == wounded["hp"] + 30
    assert room.statuses["2-2"]["R"] == (2, "2-1", "0", "R")
    print("Regeneration mirrors native duration and host-reported periodic HP recovery.")


def verify_item_cost_gate(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    costs = {
        "BATTLE_ABILITY_AUTO_POSION": {"item": "ITEM_BATTLE_HEAL_POISON", "count": 1},
        "BATTLE_ABILITY_DOPING": {"item": "ITEM_BATTLE_BUFF_SPEED", "count": 1},
        "BATTLE_ABILITY_HEAL_MIST": {"item": "ITEM_BATTLE_HEAL_HP_REGULAR", "count": 10},
    }
    expected = {
        "BATTLE_ABILITY_AUTO_POSION": ("STATUS_EFFECT", "FOR_ENEMY", "POINT", 1, "M", True),
        "BATTLE_ABILITY_DOPING": ("TURN_ORDER", "FOR_FRIEND", "POINT", 2, "", True),
        "BATTLE_ABILITY_HEAL_MIST": ("HEAL", "FOR_FRIEND", "EXISTS_UNIT", 4, "", False),
    }
    for seat in (1, 2):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p019"
        actor = f"{seat}-1"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
        room.begin_turn(actor)
        stats = room.stats[actor]
        assert stats["item_costs"] == costs
        assert {key for key, move in stats["item_moves"].items() if not move.get("stock_item")} == costs.keys()
        for skill in costs:
            assert stats["native_blocked"][skill] == ["item_cost"]
            assert skill not in stats["native_moves"] and skill not in stats["moves"]
            move = stats["item_moves"][skill]
            assert move["item_cost"] == costs[skill]
            assert tuple(move[k] for k in ("impact", "target", "shape", "tp", "status", "native_range")) == expected[skill]
            with_item = f"{skill}@{room.units[actor]['cell']}"
            before = (room.revision, room.native_pending, room.remote_order)
            try:
                room.begin_native(seat, with_item)
            except ValueError as error:
                assert "尚不支持" in str(error)
                assert before == (room.revision, room.native_pending, room.remote_order)
            else:
                raise AssertionError(f"Inventory-gated skill entered native execution: {skill}")
    print("Medina's original item command metadata is available and both seats remain inventory-gated.")


def verify_inventory_receipts(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    skill = "BATTLE_ABILITY_HEAL_MIST"
    item = "ITEM_BATTLE_HEAL_HP_REGULAR"
    for owner in (1, 2):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][owner - 1][0]["unit"] = "p019"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, inventory_bridge=True)
        actor, target = f"{owner}-1", f"{owner}-2"
        room.begin_turn(actor)
        room.units[actor]["tp"] = 5
        room.units[target]["hp"] -= 200
        command = f"{skill}@{room.units[target]['cell']}"
        assert room.inventory[owner][item] == 10 and room.inventory[3 - owner] == {}
        room.begin_native(owner, command)
        move = room.native_pending[3]
        assert move["item_cost"] == {"item": item, "count": 10}
        rows = ";".join(
            f"{key}:{unit['hp']}:{unit['hp'] + (150 if key == target else 0)}:{int(unit['tp'])}:"
            f"{int(unit['tp']) - (4 if key == actor else 0)}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        result = "north@" + rows
        revision = room.revision
        before_hp = room.units[target]["hp"]
        for bad in ("", f"@I:{item}:11:1", f"@I:{item}:10:1", "@I:ITEM_WRONG:10:0"):
            try:
                room.finish_native(1, result + bad)
            except ValueError:
                assert room.inventory[owner][item] == 10 and room.units[target]["hp"] == before_hp
                assert room.native_pending and room.revision == revision
            else:
                raise AssertionError(f"Invalid item receipt accepted: {bad}")
        result += f"@I:{item}:10:0"
        if owner == 2:
            try:
                room.finish_native(2, result)
            except ValueError:
                assert room.inventory[2][item] == 10
            else:
                raise AssertionError("Guest settled its own item cost")
        room.command(1, {"action": "native_result", "target": result, "revision": revision})
        assert room.units[target]["hp"] == before_hp + 150 and room.inventory[owner][item] == 0
        snapshot = state_line("0123456789ab", room.view(2), 0, 0)
        assert snapshot.rstrip().split("|")[-1].split(";").count(f"{owner}:{item}:0") == 1
        try:
            room.command(1, {"action": "native_result", "target": result, "revision": revision})
        except ValueError:
            assert room.inventory[owner][item] == 0 and room.units[target]["hp"] == before_hp + 150
        else:
            raise AssertionError("Duplicate item settlement accepted")
        room.actions_left = 1
        try:
            room.begin_native(owner, command)
        except ValueError as error:
            assert "库存不足" in str(error)
        else:
            raise AssertionError("Inventory underflow accepted")
    print("Both seats require a single exact host item receipt and expose the remaining count to the guest.")


def verify_double_item(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-status.json").read_bytes())
    item = "ITEM_BATTLE_BUFF_STR"
    for seat in (1, 2):
        setup["teams"][seat - 1][0]["unit"] = "p019"
        for cancel in (False, True):
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                         inventory_bridge=True, buff_read=True, ice_test=True)
            actor = f"{seat}-1"
            room.begin_turn(actor)
            unit = room.units[actor]
            unit["tp"] = 2
            order = f"{item}@{unit['cell']}"
            room.begin_native(seat, order)
            room.command(1, dict(action="native_reject", revision=room.revision))
            assert unit["tp"] == 2 and room.native_pending is None and room.actions_left == 1
            unit["tp"] = 3
            for count in (2, 1):
                room.begin_native(seat, order)
                cost = 3 if count == 2 else 0
                rows = ";".join(
                    f"{key}:{state['hp']}:{state['hp']}:{int(state['tp'])}:"
                    f"{int(state['tp']) - (cost if key == actor else 0)}:{state['cell']}:{state['facing']}"
                    for key, state in room.units.items())
                buffs = ";".join(f"{key}:{'0' * len(BUFF_IDS)}" for key in room.units)
                receipt = f"north@{rows}@V:{buffs}@I:{item}:{count}:{count - 1}"
                room.finish_native(1, receipt)
                assert room.inventory[seat][item] == count - 1 and room.units[actor]["tp"] == 0
                if count == 1:
                    break
                assert room.double_item_pending and room.actions_left == 1
                assert "|DI:1" in state_line("0123456789ab", room.view(2), 0, 0)
                try:
                    room.command(seat, {"action": "move", "target": unit["cell"], "revision": room.revision})
                except ValueError as error:
                    assert "第二件" in str(error)
                else:
                    raise AssertionError("Movement bypassed Double Item")
                if cancel:
                    room.command(seat, {"action": "end_double_item", "target": "none", "revision": room.revision})
                    assert room.inventory[seat][item] == 1
                    break
            assert not room.double_item_pending and room.active == actor and room.actions_left == 0
        setup["teams"][seat - 1][0]["unit"] = "sword"
    print("Double Item charges TP once and preserves the first item when the second is cancelled.")


def verify_mimic(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    fixture = Path(__file__).resolve().parents[3] / "docs/test-fixtures/demo-mimic.json"
    for owner, source_unit, arrow in (
        (1, "p007", "BATTLE_ABILITY_BLIND_ARROW"),
        (2, "p007", "BATTLE_ABILITY_BLIND_ARROW"),
        (2, "p015", "BATTLE_ABILITY_ALWAYS_HIT"),
    ):
        setup = json.loads(fixture.read_bytes())
        setup["teams"][owner - 1][0]["unit"] = "p027"
        setup["teams"][2 - owner][0]["unit"] = source_unit
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
        actor, source = f"{owner}-1", f"{3-owner}-1"
        room.units[actor]["cell"], room.units[source]["cell"] = "9:10", "9:12"
        copy = "BATTLE_ABILITY_COPY_ABILITY"

        def result(cost, extra=""):
            rows = ";".join(
                f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
                f"{int(unit['tp']) - (cost if key == room.active else 0)}:{unit['cell']}:{unit['facing']}"
                for key, unit in room.units.items())
            effects = ";".join(f"{key}:-" for key in room.units)
            room.finish_native(1, f"north@{rows}@S:X;{effects}{extra}")

        room.begin_turn(source)
        room.units[source]["tp"] = 2
        room.begin_native(3-owner, f"{arrow}@9:10")
        result(1)
        assert room.mimic_history[source] == arrow
        for copied in (False, True):
            room.begin_turn(actor)
            room.begin_native(owner, f"{copy}@9:12")
            assert room.view(1)["mimic_offer"] == (source, arrow)
            assert room.view(2)["mimic_offer"] is None
            assert f"|MO:{source}:{arrow}" in state_line("0123456789ab", room.view(1), 0, 0)
            result(0, f"@MC:{source}:{arrow}" if copied else "@MC:-")
            assert (actor in room.mimic_copies) == copied
        assert source not in room.mimic_history
        assert f"|MC:{actor}:{source}:{arrow}" in state_line("0123456789ab", room.view(2), 0, 0)
        room.begin_turn(actor)
        room.units[actor]["tp"] = 2
        room.begin_native(owner, f"{arrow}@9:12")
        result(1)
        assert actor not in room.mimic_copies and actor not in room.mimic_history
        assert "|MC:" not in state_line("0123456789ab", room.view(2), 0, 0)
    print("Both seats preserve failed copy rolls and consume a successful copied command once.")



def verify_mimic_special_commands(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    fixture = Path(__file__).resolve().parents[3] / "docs/test-fixtures/demo-mimic.json"
    copy = "BATTLE_ABILITY_COPY_ABILITY"
    # Original history can name a skill with no PvP execution contract.
    # The host may still offer it and report the original registration result.
    setup = json.loads(fixture.read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
    room.begin_turn("2-1")
    room.units["2-1"]["cell"], room.units["1-1"]["cell"] = "9:10", "9:12"
    registration_only = set(rules["copy_eligible"]) - rules["copy_catalog"].keys()
    assert registration_only
    for skill in (*sorted(registration_only), "BATTLE_ABILITY_ROBBERY", "BATTLE_ABILITY_FIRE_001"):
        room.native_pending = None
        room.remote_order = None
        room.mimic_history["1-1"] = skill
        room.begin_native(2, f"{copy}@9:12")
        expected = skill if skill in registration_only else None
        assert room.view(1)["mimic_offer"] == ("1-1", expected)
        assert room.view(2)["mimic_offer"] is None
    skill = min(registration_only)
    room.mimic_history["1-1"] = skill
    room.begin_native(2, f"{copy}@9:12")
    effects = ";".join(f"{key}:-" for key in room.units)
    rows = ";".join(f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp'])}:"
                    f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items())
    room.finish_native(1, f"north@{rows}@S:X;{effects}@MC:1-1:{skill}")
    assert room.mimic_copies["2-1"] == ("1-1", skill)
    assert f"|MC:2-1:1-1:{skill}" in state_line("0123456789ab", room.view(2), 0, 0)
    assert "1-1" not in room.mimic_history
    room.begin_turn("2-1")
    try:
        room.begin_native(2, f"{skill}@9:12")
    except ValueError as error:
        assert str(error) == "此原版招式或目标尚不支持"
    else:
        raise AssertionError("registration granted an unsupported execution contract")

    for unit_id, fighter in rules["units"].items():
        for skill, command in fighter["combat"]["native_moves"].items():
            if not command.get("mimic_eligible"):
                continue
            setup = json.loads(fixture.read_bytes())
            setup["teams"][0][0]["unit"] = unit_id
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
            room.begin_turn("2-1")
            room.units["2-1"]["cell"], room.units["1-1"]["cell"] = "9:10", "9:12"
            room.mimic_history["1-1"] = skill
            room.begin_native(2, f"{copy}@9:12")
            assert room.view(1)["mimic_offer"] == ("1-1", skill)

    for interrupted in (False, True):
        setup = json.loads(fixture.read_bytes())
        setup["teams"][0][0]["unit"] = "p014"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     status_bridge=True, ice_test=True)
        actor, source = "2-1", "1-1"
        skill = "BATTLE_ABILITY_HEAVY_SMASH"
        room.begin_turn(actor)
        room.units[actor].update(cell="9:10", tp=4)
        room.units[source]["cell"] = "9:11"
        room.mimic_copies[actor] = (source, skill)
        room.begin_native(2, f"{skill}@9:11")
        effects = ";".join(f"{key}:-" for key in room.units)
        rows = ";".join(f"{key}:{unit['hp']}:{unit['hp']}:{unit['tp']}:{unit['tp']}:"
                        f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items())
        room.finish_native(1, f"north@{rows}@S:X;{effects}@CH:S{actor}")
        assert actor not in room.mimic_copies and room.units[actor]["tp"] == 4
        revision, recorded_skill, cell, definition_source = room.charges[actor]
        assert (recorded_skill, cell, definition_source) == (skill, "9:11", source)
        assert f"|CH:{actor}:{revision}:{skill}:9:11:{source}/" in state_line(
            "0123456789ab", room.view(2), 0, 0)
        outcome = "C" if interrupted else "R"
        room.charged_fire_footprint(f"{outcome}{actor}:{revision}")
        handoff = ";".join(
            f"{key}:{unit['hp'] - (50 if not interrupted and key == source else 0)}:"
            f"{0 if not interrupted and key == actor else unit['tp']}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items())
        before_hp = room.units[source]["hp"]
        room.command(1, dict(action="engine_next", target=f"{source}@{handoff}@S:X;{effects}"
                             f"@CH:{outcome}{actor}:{revision}", revision=room.revision))
        assert not room.charges and room.charge_events[-1][1:4] == (outcome, actor, revision)
        assert room.units[source]["hp"] == before_hp - (0 if interrupted else 50)
        assert room.units[actor]["tp"] == (4 if interrupted else 0)

    setup = json.loads(fixture.read_bytes())
    setup["teams"][0][0]["unit"] = "p015"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 status_bridge=True, optional_targets=True)
    room.begin_turn("2-1")
    room.units["2-1"].update(cell="9:10", tp=0)
    skill = "BATTLE_ABILITY_HOOK_MOVE"
    room.mimic_copies["2-1"] = ("1-1", skill)
    room.begin_native(2, f"{skill}@9:11")
    assert room.native_pending[3]["tp"] > room.units["2-1"]["tp"]
    room.command(1, dict(action="native_reject", revision=room.revision))
    assert room.mimic_copies["2-1"] == ("1-1", skill)
    print("Original registration flags, charge lifecycle and source-only upgrades verified.")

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
        visual = snapshot.split("|")[9]
        assert all(f"{key}:{room.units[key]['cell']}:1:-" in visual for key in changes)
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


def verify_immovable(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for unit_id, skill, owner, damage, turns in (
        ("p007", "BATTLE_ABILITY_STITCH_SHADOW", 2, 0, 3),
        ("p026", "BATTLE_ABILITY_FOOT_SWEEP", 1, 25, 2),
        ("p030", "BATTLE_ABILITY_IVY_BEAM", 2, 25, 2),
    ):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][owner - 1][0]["unit"] = unit_id
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
        actor, target = f"{owner}-1", f"{3 - owner}-2"
        room.begin_turn(actor)
        room.units[actor].update(cell="9:9" if owner == 2 else "9:10", tp=3)
        room.units[target]["cell"] = "9:11"
        move = room.stats[actor]["native_moves"][skill]
        assert move["status"] == "I" and move["tp"] == 2

        def order(seat, verb, value=None):
            room.command(seat, dict(action=verb, target=value, revision=room.revision))

        order(owner, "native_begin", f"{skill}@9:11")
        hp = room.units[target]["hp"]
        rows = ";".join(
            f"{key}:{u['hp']}:{u['hp'] - (damage if key == target else 0)}:{int(u['tp'])}:"
            f"{int(u['tp']) - (2 if key == actor else 0)}:{u['cell']}:{u['facing']}"
            for key, u in room.units.items()
        )
        legacy = ";".join(f"{key}:0:0:0" for key in room.units)
        try:
            order(1, "native_result", f"south@{rows}@S:{legacy}")
        except ValueError as error:
            assert "精确回报" in str(error) and room.units[actor]["tp"] == 3
        else:
            raise AssertionError("Immovable was allowed to settle without an exact status snapshot")

        def effects(turns):
            return "@S:X;" + ";".join(
                f"{key}:I{turns}I0{actor.replace('-', '')}" if key == target and turns else f"{key}:-"
                for key in room.units
            )

        order(1, "native_result", f"south@{rows}" + effects(turns))
        assert room.units[actor]["tp"] == 1 and room.units[target]["hp"] == hp - damage
        assert room.statuses[target]["I"] == (turns, actor, "0", "I")
        assert f"{target}:I:{turns}:{actor}:0:I" in state_line("0123456789ab", room.view(2), 0, 0)

        def handoff(seat, active, following, turns):
            order(seat, "wait")
            assert room.active == active
            rows = ";".join(
                f"{key}:{u['hp']}:{int(u['tp'])}:{u['cell']}:{u['facing']}" for key, u in room.units.items()
            )
            order(1, "engine_next", following + "@" + rows + effects(turns))

        handoff(owner, actor, target, 1)
        assert not room.view(3 - owner)["reachable"]
        order(3 - owner, "move", "8:11")
        assert room.units[target]["cell"] == "9:11" and room.remote_order["skill"] == "field_move"
        order(1, "native_reject")
        assert room.units[target]["cell"] == "9:11" and not room.moved
        handoff(3 - owner, target, actor, 0)
        handoff(owner, actor, target, 0)
        assert "I" not in room.statuses[target] and "8:11" in room.view(3 - owner)["reachable"]
    print("Immovable mirrors the native status and leaves a rejected move unapplied.")


def verify_protective_statuses(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for unit_id, ability, kind, turns in (
        ("p006", "STEALTH", "V", 2),
        ("p004", "ABSORB_FIRE", "F", 3),
        ("p007", "AUTO_ATTACK_BOW", "Y", 1),
    ):
        skill = "BATTLE_ABILITY_" + ability
        for seat in (1, 2):
            setup = json.loads((folder / "demo-status.json").read_bytes())
            setup["teams"][seat - 1][0]["unit"] = unit_id
            setup["teams"][2 - seat][0]["unit"] = "p004" if unit_id == "p007" else "p007"
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
            actor = f"{seat}-1"
            target = f"{seat}-2" if kind == "F" else actor
            room.begin_turn(actor)
            room.units[actor]["tp"] = 3
            move = room.stats[actor]["native_moves"][skill]
            assert (move["status"], move["tp"], move["impact"]) == (kind, 2, "STATUS_EFFECT")
            room.begin_native(seat, f"{skill}@{room.units[target]['cell']}")
            source = actor.replace("-", "")
            rows = ";".join(
                f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:"
                f"{int(u['tp']) - (2 if key == actor else 0)}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            slots = ";".join(
                f"{key}:{kind}{turns}{kind}0{source}" if key == target else f"{key}:-" for key in room.units
            )
            room.command(1, dict(action="native_result", target=f"north@{rows}@S:X;{slots}", revision=room.revision))
            assert room.units[actor]["tp"] == 1 and room.statuses[target] == {kind: (turns, actor, "0", kind)}
            assert f"{target}:{kind}:{turns}:{actor}:0:{kind}" in state_line("0123456789ab", room.view(2), 0, 0)
            room.command(seat, dict(action="wait", revision=room.revision))
            opponent = f"{3 - seat}-1"
            shot = 35 if kind == "Y" else 0
            old_hp = room.units[opponent]["hp"]
            after = ";".join(
                f"{key}:{u['hp'] - (shot if key == opponent else 0)}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            clear = ";".join(f"{key}:-" for key in room.units)
            room.command(1, dict(action="engine_next", target=f"{target}@{after}@S:X;{clear}", revision=room.revision))
            assert room.active == target and not room.statuses[target]
            assert room.units[opponent]["hp"] == old_hp - shot
    print("Both seats preserve Stealth, Absorb Fire, and Sights Set snapshots and clear them on host handoff.")


def verify_puddle_paralysis(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for unit, ability, origin in (("p018", "SPARK", "X"), ("p024", "LIGHTNING", "Z")):
        for seat in (1, 2):
            setup = json.loads((folder / "demo-status.json").read_bytes())
            setup["teams"][seat - 1][0]["unit"] = unit
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
            actor, propagated, target = f"{seat}-1", f"{seat}-2", f"{3 - seat}-1"
            room.begin_turn(actor)
            room.units[actor].update(cell="9:10", tp=3)
            room.units[target]["cell"] = "9:11"
            room.units[propagated]["cell"] = "10:11"
            room.begin_native(seat, f"BATTLE_ABILITY_{ability}@9:11")
            assert room.native_pending[2] == [target]
            victims = {target, propagated}
            previous = {key: u["hp"] for key, u in room.units.items()}
            rows = ";".join(
                f"{key}:{u['hp']}:{u['hp'] - (20 if key in victims else 0)}:{int(u['tp'])}:"
                f"{int(u['tp']) - (2 if key == actor else 0)}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            source = actor.replace("-", "")
            slots = ";".join(f"{key}:A2A{origin}{source}" if key in victims else f"{key}:-" for key in room.units)
            room.command(1, dict(action="native_result", target=f"north@{rows}@S:X;{slots}", revision=room.revision))
            assert room.units[actor]["tp"] == 1
            for key, u in room.units.items():
                assert u["hp"] == previous[key] - (20 if key in victims else 0)
                assert room.statuses[key] == ({"A": (2, actor, origin, "A")} if key in victims else {})
    print("Spark and Lightning preserve native damage and paralysis on off-target propagated units in either seat.")


def verify_counted_shield(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for seat in (1, 2):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p003"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
        actor, target, attacker = f"{seat}-1", f"{seat}-2", f"{3 - seat}-2"
        room.begin_turn(actor)
        room.units[actor].update(cell="9:10", tp=5)
        room.units[target]["cell"] = "9:11"
        room.units[attacker]["cell"] = "10:11"

        def receipt(shield, cost=0, damage=0):
            rows = ";".join(
                f"{key}:{u['hp']}:{u['hp'] - (damage if key == target else 0)}:{int(u['tp'])}:"
                f"{int(u['tp']) - (cost if key == actor else 0)}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            return f"north@{rows}@S:X;{slots(shield)}"

        def slots(shield):
            record = "H1H0" + actor.replace("-", "")
            return ";".join(f"{key}:{record if shield and key in (actor, target) else '-'}" for key in room.units)

        room.begin_native(seat, "BATTLE_ABILITY_GLASS_SHIELD@9:11")
        assert set(room.native_pending[2]) == {actor, target}
        room.command(1, dict(action="native_result", target=receipt(True, cost=4), revision=room.revision))
        assert room.units[actor]["tp"] == 1
        assert room.statuses[target] == {"H": (1, actor, "0", "H")}
        room.command(seat, dict(action="wait", revision=room.revision))
        handoff = ";".join(f"{key}:{u['hp']}:{int(u['tp'])}:{u['cell']}:{u['facing']}" for key, u in room.units.items())
        room.command(1, dict(action="engine_next", target=f"{attacker}@{handoff}@S:X;{slots(True)}", revision=room.revision))
        assert room.statuses[target] == {"H": (1, actor, "0", "H")}
        old_hp = room.units[target]["hp"]
        room.begin_native(3 - seat, "basic@9:11")
        # The original engine reports the consumed shield and unchanged HP.
        first_hit = receipt(False).replace(f"{actor}:-", f"{actor}:H1H0{actor.replace('-', '')}")
        room.command(1, dict(action="native_result", target=first_hit, revision=room.revision))
        assert room.units[target]["hp"] == old_hp and not room.statuses[target]
        assert room.statuses[actor] == {"H": (1, actor, "0", "H")}
    print("Dragon Shield preserves the one-use slot through handoff and clears only the unit hit.")


def verify_ice_shield_and_revive(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for unit, ability, cost, codes in (
        ("p010", "REFLECT_ICE", 3, ("N", "U")),
        ("p005", "AUTO_REVIVE", 4, ("O",)),
    ):
        for seat in (1, 2):
            setup = json.loads((folder / "demo-status.json").read_bytes())
            setup["teams"][seat - 1][0]["unit"] = unit
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
            actor, target, attacker = f"{seat}-1", f"{seat}-2", f"{3 - seat}-2"
            room.begin_turn(actor)
            room.units[actor].update(cell="9:10", tp=5)
            room.units[target].update(cell="9:11", hp=20)
            room.units[attacker]["cell"] = "10:11"
            owner = target if ability == "AUTO_REVIVE" else actor
            source = owner.replace("-", "")
            slots = "-".join(f"{code}1{code}0{source}" for code in codes)
            armed = ";".join(f"{key}:{slots if key == target else '-'}" for key in room.units)
            clear = ";".join(f"{key}:-" for key in room.units)

            def result(cost=0, changes=None):
                changes = changes or {}
                return ";".join(
                    f"{key}:{u['hp']}:{changes.get(key, u['hp'])}:{int(u['tp'])}:"
                    f"{int(u['tp']) - (cost if key == actor else 0)}:{u['cell']}:{u['facing']}"
                    for key, u in room.units.items()
                )

            room.begin_native(seat, f"BATTLE_ABILITY_{ability}@9:11")
            room.command(1, dict(action="native_result", target=f"north@{result(cost)}@S:X;{armed}", revision=room.revision))
            assert room.units[actor]["tp"] == 5 - cost
            assert room.statuses[target] == {code: (1, owner, "0", code) for code in codes}
            room.command(seat, dict(action="wait", revision=room.revision))
            handoff = ";".join(f"{key}:{u['hp']}:{int(u['tp'])}:{u['cell']}:{u['facing']}" for key, u in room.units.items())
            room.command(1, dict(action="engine_next", target=f"{attacker}@{handoff}@S:X;{armed}", revision=room.revision))
            room.begin_native(3 - seat, "basic@9:11")
            changes = {attacker: room.units[attacker]["hp"] - 80} if len(codes) == 2 else {target: 200}
            room.command(1, dict(action="native_result", target=f"north@{result(changes=changes)}@S:X;{clear}",
                                 revision=room.revision))
            assert not room.statuses[target] and room.winner is None
            assert room.units[target]["hp"] == changes.get(target, 20)
            for key, hp in changes.items():
                assert room.units[key]["hp"] == hp
    print("Both seats synchronize both Ice Shield slots, reflected HP changes, and completed native revival.")


def verify_angry_sky(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for seat in (1, 2):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p024"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     status_bridge=True, ice_test=True)
        actor = f"{seat}-1"
        enemies = [f"{3 - seat}-{index}" for index in (1, 2)]
        room.begin_turn(actor)
        room.units[actor]["tp"] = 5
        room.begin_native(seat, f"BATTLE_ABILITY_ANGRY_SKY@{room.units[enemies[0]]['cell']}")
        assert room.native_pending[3]["delayed"]
        report = ";".join(
            f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
            for key, u in room.units.items()
        )
        clear = ";".join(f"{key}:-" for key in room.units)
        room.command(1, dict(action="native_result", target=f"north@{report}@S:X;{clear}@CH:S{actor}", revision=room.revision))
        assert room.units[actor]["tp"] == 5 and room.schedule == 3
        registered = room.charges[actor][0]
        before = {key: u["hp"] for key, u in room.units.items()}
        report = ";".join(
            f"{key}:{u['hp'] - (50 if key in enemies else 0)}:{0 if key == actor else int(u['tp'])}:"
            f"{u['cell']}:{u['facing']}" for key, u in room.units.items()
        )
        slots = ";".join(f"{key}:A1Wa{actor.replace('-', '')}" if key in enemies else f"{key}:-" for key in room.units)
        next_actor = f"{seat}-2"
        room.command(1, dict(action="engine_next", target=f"{next_actor}@{report}@S:X;{slots}@CH:R{actor}:{registered}",
                             revision=room.revision))
        assert room.active == next_actor
        assert room.units[actor]["tp"] == 0
        for key in enemies:
            assert room.units[key]["hp"] == before[key] - 50
            assert room.statuses[key] == {"A": (1, actor, "a", "W")}
    print("Angry Sky registers without cost and preserves both enemies' native outcomes and the one-turn row on release.")


def verify_forced_status_handoff(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup_file = folder / "demo-forced-status.json"
    if not setup_file.is_file():
        setup_file = Path(__file__).resolve().parents[3] / "docs/test-fixtures/demo-forced-status.json"
    fixture = json.loads(setup_file.read_bytes())
    for command, kind, row, duration, caster in (
        ("PROVOCATION", "Q", "Q", 2, "p008"),
        ("KOT", "g", "c", 1, "p012"),
        ("WHISPER", "g", "g", 2, "p025"),
    ):
        for seat in (1, 2):
            setup = {**fixture, "teams": [[slot.copy() for slot in team] for team in fixture["teams"]]}
            setup["teams"][seat - 1][0]["unit"] = caster
            setup["teams"][2 - seat][0]["unit"] = "p012" if caster != "p012" else "p008"
            room = Match(rules, setup, 60, original=True, native=True,
                         host_actions=True, status_bridge=True)
            actor, forced, ally = f"{seat}-1", f"{3 - seat}-2", f"{3 - seat}-3"
            room.begin_turn(actor)
            room.units[actor].update(cell="9:10", tp=5)
            room.units[forced]["cell"] = "9:11"
            room.units[ally]["cell"] = "10:11"
            start = room.units
            skill = "BATTLE_ABILITY_" + command
            move = room.stats[actor]["native_moves"][skill]
            assert move["status"] == kind
            target = start[forced]["cell"]
            room.begin_native(seat, f"{skill}@{target}")
            rows = ";".join(
                f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp']) - (move['tp'] if key == actor else 0):g}:"
                f"{u['cell']}:{u['facing']}" for key, u in start.items()
            )
            if command == "WHISPER":
                # A failed charm roll still consumes the action and TP.
                move_revision = room.revision
                empty = ";".join(f"{key}:-" for key in start)
                if seat == 2:
                    assert room.view(1)["remote_order"] == {"skill": skill, "cell": target}
                    try:
                        room.command(2, dict(action="native_result", target=f"north@{rows}@S:X;{empty}",
                                             revision=move_revision))
                    except ValueError:
                        assert room.revision == move_revision
                    else:
                        raise AssertionError("Guest settled its own Whisper")
                room.command(1, dict(action="native_result", target=f"north@{rows}@S:X;{empty}",
                                     revision=move_revision))
                assert room.units[actor]["tp"] == 4 and room.actions_left == 0
                assert not room.statuses.get(forced)
                room.begin_turn(actor)
                room.units[actor]["tp"] = 5
                room.begin_native(seat, f"{skill}@{target}")
            record = f"{kind}{duration}{row}0{actor.replace('-', '')}"
            armed = ";".join(f"{key}:{record if key == forced else '-'}" for key in start)
            room.command(1, dict(action="native_result", target=f"north@{rows}@S:X;{armed}", revision=room.revision))
            assert room.statuses[forced][kind] == (duration, actor, "0", row)
            assert f"{forced}:{kind}:{duration}:{actor}:0:{row}" in state_line("0123456789ab", room.view(2), 0, 0)
            room.command(seat, dict(action="wait", revision=room.revision))
            assert room.schedule is not None
            victim = actor if kind == "Q" else ally
            handoff = ";".join(
                f"{key}:{u['hp'] - 50 * (key == victim)}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            record = f"{kind}1{row}0{actor.replace('-', '')}" if duration == 2 else "-"
            after = ";".join(f"{key}:{record if key == forced else '-'}" for key in room.units)
            hp = room.units[victim]["hp"]
            room.command(1, dict(action="engine_next", target=f"{ally}@{handoff}@S:X;{after}", revision=room.revision))
            assert room.units[victim]["hp"] == hp - 50
            assert room.view(1)["active"] == room.view(2)["active"] == ally
            assert room.units[forced]["seat"] == 3 - seat
            assert room.statuses[forced] == ({kind: (1, actor, "0", row)} if duration == 2 else {})
    print("Forced status handoff preserves the native outcome and does not transfer control or allegiance.")


def verify_battle_funds(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    skill = "BATTLE_ABILITY_GOLD_RUSH"
    for seat in (1, 2):
        setup = json.loads((folder / "demo-forced-status.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p025"
        balances = [10000, 9000] if seat == 1 else [9000, 10000]
        setup["battle_funds"] = balances
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
        actor, enemy, second = f"{seat}-1", f"{3-seat}-2", f"{3-seat}-3"
        order = f"{skill}@9:11"

        def command(player, action, target=None, revision=None):
            room.command(player, dict(action=action, target=target,
                                      revision=room.revision if revision is None else revision))

        def reject(player, action, target=None, revision=None):
            before = room.revision, room.battle_funds.copy(), room.native_pending, room.remote_order
            try:
                command(player, action, target, revision)
            except ValueError:
                assert before == (room.revision, room.battle_funds, room.native_pending, room.remote_order)
            else:
                raise AssertionError(f"Unexpected acceptance: {action} {target}")

        def handoff(next_actor, tp):
            rows = ";".join(
                f"{key}:{unit['hp']}:{tp if key == next_actor else int(unit['tp'])}:"
                f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items())
            statuses = ";".join(f"{key}:-" for key in room.units)
            command(1, "engine_next", f"{next_actor}@{rows}@S:X;{statuses}")
            assert room.active == next_actor and room.units[next_actor]["tp"] == tp

        command(1, "ready")
        command(2, "ready")
        handoff(actor, 2)
        room.units[actor]["cell"] = "9:10"
        room.units[enemy]["cell"], room.units[second]["cell"] = "9:11", "10:11"
        for tp in (3, 4, 5):
            command(seat, "wait")
            handoff(enemy, 2)
            command(3 - seat, "wait")
            handoff(actor, tp)

        command(seat, "native_begin", order)
        if seat == 2:
            command(1, "native_reject")
            assert room.battle_funds[seat] == 10000
            command(seat, "native_begin", order)
        lease = room.revision
        row = f"g1c0{actor.replace('-', '')}"
        rows = ";".join(
            f"{key}:{u['hp']}:{u['hp'] - (362 if key in (enemy, second) else 0)}:"
            f"{int(u['tp'])}:{int(u['tp']) - (4 if key == actor else 0)}:{u['cell']}:{u['facing']}"
            for key, u in room.units.items()
        )
        statuses = ";".join(f"{key}:{row if key in (enemy, second) else '-'}" for key in room.units)
        receipt = f"north@{rows}@S:X;{statuses}"
        reject(1, "native_result", receipt)
        reject(1, "native_result", f"{receipt}@G:{3-seat}:10000:2500")
        reject(1, "native_result", f"{receipt}@G:{seat}:10000:2501")
        reject(2, "native_result", f"{receipt}@G:{seat}:10000:2500")
        command(1, "native_result", f"{receipt}@G:{seat}:10000:2500")
        assert room.battle_funds == {seat: 2500, 3-seat: 9000}
        assert room.units[actor]["tp"] == 1
        assert all(room.statuses[key]["g"] == (1, actor, "0", "c") for key in (enemy, second))
        for player in (1, 2):
            state = room.view(player)
            assert state["battle_funds"] == [room.battle_funds[1], room.battle_funds[2]]
            assert state_line("0123456789ab", state, 0, 0).endswith(
                f"|G:{room.battle_funds[1]}:{room.battle_funds[2]}\n")
        reject(1, "native_result", f"{receipt}@G:{seat}:10000:2500", lease)
        for tp in (2, 3, 4, 5):
            command(seat, "wait")
            handoff(enemy, 5)
            assert room.units[actor]["tp"] == tp - 1
            command(3 - seat, "wait")
            handoff(actor, tp)
        reject(seat, "native_begin", order)
    print("Both seats preserve native opening TP, debit Gold Rush once, and recover one TP per native handoff.")


def verify_kings_shield(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    fixture = Path(__file__).resolve().parents[3] / "docs/test-fixtures/demo-forced-status.json"
    for seat in (1, 2):
        for has_enemy in (False, True):
            setup = json.loads(fixture.read_bytes())
            if seat == 2:
                setup["teams"][0][0]["unit"] = "p012"
                setup["teams"][1][0]["unit"] = "p008"
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)
            actor, enemy = f"{seat}-1", f"{3 - seat}-1"
            room.begin_turn(actor)
            room.units[actor].update(tp=5)
            if has_enemy:
                room.units[actor]["cell"], room.units[enemy]["cell"] = "9:10", "9:11"
            move = room.stats[actor]["native_moves"]["BATTLE_ABILITY_LEAVE_IT"]
            assert (move["status"], move["shape"], move["tp"]) == ("Q", "AROUND", 4)
            room.begin_native(seat, f"BATTLE_ABILITY_LEAVE_IT@{room.units[actor]['cell']}")
            source = actor.replace("-", "")
            report = ";".join(
                f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp']) - 4 * (key == actor)}:"
                f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items()
            )
            slots = {actor: f"i1i0{source}"}
            if has_enemy:
                slots[enemy] = f"Q1q0{source}"
            receipt = ";".join(f"{key}:{slots.get(key, '-')}" for key in room.units)
            for invalid in (receipt.replace("i1i0", "i2i0"), receipt.replace("Q1q0", "Q2q0")):
                if invalid != receipt:
                    try:
                        room.read_exact_status_receipt(invalid, room.units.keys())
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("King's Shield accepted a two-turn status variant")
            room.command(1, dict(action="native_result", target=f"north@{report}@S:X;{receipt}", revision=room.revision))
            assert room.units[actor]["tp"] == 1
            assert room.statuses[actor] == {"i": (1, actor, "0", "i")}
            assert room.statuses[enemy] == ({"Q": (1, actor, "0", "q")} if has_enemy else {})
            for viewer in (1, 2):
                line = state_line("0123456789ab", room.view(viewer), 0, 0)
                assert f"{actor}:i:1:{actor}:0:i" in line
                assert (f"{enemy}:Q:1:{actor}:0:q" in line) == has_enemy
    print("King's Shield accepts an enemy-free cast and reports turn invincibility separately from provocation.")


def verify_disabling_statuses(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for unit_id, ability, kind, cost, terrain in (
        ("p012", "STARDUST", "A", 3, ""),
        ("p010", "ICY", "E", 2, "ice"),
    ):
        skill = "BATTLE_ABILITY_" + ability
        for seat in (1, 2):
            setup = json.loads((folder / "demo-status.json").read_bytes())
            setup["teams"][seat - 1][0]["unit"] = unit_id
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                         status_bridge=True, ice_test=bool(terrain))
            actor, target = f"{seat}-1", f"{3 - seat}-1"
            room.begin_turn(actor)
            room.units[actor].update(cell="9:10", tp=3)
            room.units[target]["cell"] = "9:11"
            move = room.stats[actor]["native_moves"][skill]
            assert (move["status"], move["tp"], move["terrain"]) == (kind, cost, terrain)
            room.begin_native(seat, f"{skill}@9:11")
            source = actor.replace("-", "")
            rows = ";".join(
                f"{key}:{u['hp']}:{u['hp'] - (25 if terrain and key == target else 0)}:{int(u['tp'])}:"
                f"{int(u['tp']) - (cost if key == actor else 0)}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            slots = ";".join(f"{key}:{kind}2{kind}0{source}" if key == target else f"{key}:-" for key in room.units)
            frozen = "@ice" if terrain else ""
            room.command(1, dict(action="native_result", target=f"north@{rows}{frozen}@S:X;{slots}",
                                 revision=room.revision))
            assert room.units[actor]["tp"] == 3 - cost
            assert room.statuses[target] == {kind: (2, actor, "0", kind)}
            assert room.frozen == ({"9:11"} if terrain else set())
            if kind == "E":
                room.begin_turn(target)
                actions = room.actions_left
                candidate = "HAWK_SHOT" if target == "2-1" else "VERTICAL_JUMP"
                room.begin_native(3 - seat, f"BATTLE_ABILITY_{candidate}@9:10")
                room.command(1, dict(action="native_reject", revision=room.revision))
                assert "E" in room.statuses[target] and room.actions_left == actions
                assert room.reachable()
                room.begin_native(3 - seat, "basic@9:10")
                assert room.native_pending
    print("Both seats settle Paralysis and Silence, and the room forwards skills for host confirmation.")


def verify_speech(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    skill = "BATTLE_ABILITY_SPEECH"
    debuff_index = BUFF_IDS.index("BATTLE_BUFFEFFECT_DB_SPD_DOWN_II_2T")
    for seat in (1, 2):
        setup = json.loads((folder / "demo-status.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p025"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     status_bridge=True, buff_read=True, ice_test=True)
        actor, first, second = f"{seat}-1", f"{3 - seat}-1", f"{3 - seat}-2"
        room.begin_turn(actor)
        room.units[actor].update(cell="9:10", tp=4)
        room.units[first]["cell"], room.units[second]["cell"] = "9:12", "10:12"
        move = room.stats[actor]["native_moves"][skill]
        assert move["status"] == "E" and move["buff_sync"] and move["radius"] == 1
        room.begin_native(seat, f"{skill}@9:12")
        units = ";".join(
            f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:"
            f"{int(u['tp']) - (3 if key == actor else 0)}:{u['cell']}:{u['facing']}"
            for key, u in room.units.items()
        )
        suffix = actor.replace("-", "")
        status_slots = {first: f"S2S0{suffix}-E2E0{suffix}", second: f"E2E0{suffix}"}
        status_report = ";".join(f"{key}:{status_slots.get(key, '-')}" for key in room.units)
        buffs = "0" * len(BUFF_IDS)
        debuff = buffs[:debuff_index] + "2" + buffs[debuff_index + 1:]
        buff_report = ";".join(f"{key}:{debuff if key in status_slots else buffs}" for key in room.units)
        report = f"north@{units}@S:X;{status_report}"
        rev = room.revision
        try:
            room.command(1, dict(action="native_result", target=report, revision=rev))
        except ValueError:
            assert room.revision == rev and room.units[actor]["tp"] == 4
        else:
            raise AssertionError("Compound skill accepted without the buff receipt")
        room.command(1, dict(action="native_result", target=report + "@V:" + buff_report, revision=rev))
        assert room.units[actor]["tp"] == 1
        assert room.statuses[first] == {"E": (2, actor, "0", "E"), "S": (2, actor, "0", "S")}
        assert room.statuses[second] == {"E": (2, actor, "0", "E")}
        assert room.buff_durations[first] == room.buff_durations[second] == debuff
        snapshot = state_line("0123456789ab", room.view(2), 0, 0)
        assert f"{first}:{debuff}" in snapshot and f"{first}:S:2:{actor}:0:S" in snapshot
    print("Speech settles two independently rolled status slots and the original speed debuff atomically.")


def verify_native_status_triggers(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for unit_id, ability, kind, turns, cost in (
        ("p004", "REVENGE_FLAME", "J", 2, 1),
        ("p029", "DELAY_DAMAGE", "L", 1, 1),
    ):
        for seat in (1, 2):
            setup = json.loads((folder / "demo-status.json").read_bytes())
            setup["teams"][seat - 1][0]["unit"] = unit_id
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                         status_bridge=True, buff_read=kind == "J", ice_test=kind == "J")
            actor = f"{seat}-1"
            target = f"{seat}-2" if kind == "J" else f"{3 - seat}-1"
            neighbor = f"{3 - seat}-2"
            room.begin_turn(actor)
            room.units[actor].update(cell="9:10", tp=3)
            room.units[target]["cell"], room.units[neighbor]["cell"] = "9:11", "10:11"
            skill = "BATTLE_ABILITY_" + ability
            move = room.stats[actor]["native_moves"][skill]
            assert move["status"] == kind and move["tp"] == cost
            room.begin_native(seat, f"{skill}@9:11")
            initial = {key: u["hp"] for key, u in room.units.items()}
            rows = ";".join(
                f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:"
                f"{int(u['tp']) - (cost if key == actor else 0)}:{u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            origin = actor.replace("-", "")
            statuses = ";".join(f"{key}:{kind}{turns}{kind}0{origin}" if key == target else f"{key}:-"
                                for key in room.units)
            buffs = ""
            if kind == "J":
                index = BUFF_IDS.index("BATTLE_BUFFEFFECT_B_RESIST_FIRE_100_2T")
                empty = "0" * len(BUFF_IDS)
                fire_resist = empty[:index] + "2" + empty[index + 1:]
                buffs = "@V:" + ";".join(f"{key}:{fire_resist if key == target else empty}" for key in room.units)
            room.command(1, dict(action="native_result", target=f"north@{rows}@S:X;{statuses}{buffs}",
                                 revision=room.revision))
            assert room.units[actor]["tp"] == 3 - cost and room.statuses[target][kind] == (turns, actor, "0", kind)
            if kind == "J":
                assert room.buff_durations[target][index] == "2"
            else:
                room.command(seat, dict(action="wait", revision=room.revision))
                after = ";".join(
                    f"{key}:{u['hp'] - (100 if key in {target, neighbor} else 0)}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
                    for key, u in room.units.items()
                )
                clear = ";".join(f"{key}:-" for key in room.units)
                room.command(1, dict(action="engine_next", target=f"{target}@{after}@S:X;{clear}", revision=room.revision))
                assert room.active == target and not room.statuses[target]
                assert room.units[target]["hp"] == initial[target] - 100
                assert room.units[neighbor]["hp"] == initial[neighbor] - 100
    print("Flame Shield preserves fire resistance and counter status. Delayed Damage accepts turn-start splash.")


def verify_status_class_skills(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    expected = (
        ("p023", "BATTLE_ABILITY_GUARDIAN", "k", 4),
        ("p029", "BATTLE_ABILITY_TIME_BREAK", "z", 3),
    )
    for unit, key, kind, cost in expected:
        move = rules["units"][unit]["combat"]["native_moves"][key]
        assert (move["status"], move["impact"], int(move["tp"])) == (kind, "STATUS_EFFECT", cost), key

    def room_for(unit, cost):
        setup = json.loads(Path(__file__).with_name("teleport-match.json").read_bytes())
        setup["teams"][0][0]["unit"] = unit
        setup["teams"][1][0]["unit"] = "p012" if unit != "p012" else "p008"
        room = Match(rules, setup, 60, original=True, native=True,
                     host_actions=True, status_bridge=True)

        def order(seat, action, target=None):
            room.command(seat, dict(action=action, target=target, revision=room.revision))

        order(1, "ready")
        order(2, "ready")
        handoff = ";".join(
            f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items())
        statuses = "X;" + ";".join(f"{key}:-" for key in room.units)
        order(1, "engine_next", "1-1@" + handoff + "@S:" + statuses)
        room.units["1-1"].update(cell="9:11", tp=cost)
        room.units["1-2"].update(cell="8:11")
        room.units["2-1"].update(cell="10:11")
        return room, order

    def report(room):
        rows = ";".join(
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
            f"{0 if key == '1-1' else int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items() if unit["hp"] > 0
        )
        return "east@" + rows + "@S:X;"

    for unit, ability, origin in (("p001", "COVER_P001", "e"), ("p023", "COVER", "h")):
        room, order = room_for(unit, 2)
        skill = "BATTLE_ABILITY_" + ability
        assert room.stats["1-1"]["native_moves"][skill]["status"] == "c"
        order(1, "native_begin", f"{skill}@8:11")
        receipt = report(room)
        revision = room.revision
        for invalid in (
            f"1-1:-;1-2:c99e{origin}11;2-1:-;2-2:-",
            "1-1:d2m012;1-2:c99e011;2-1:-;2-2:-",
            f"1-1:d2m012;1-2:c99e{origin}11;2-1:c99e{origin}11;2-2:-",
        ):
            try:
                order(1, "native_result", receipt + invalid)
            except ValueError:
                assert room.revision == revision and not room.statuses["1-2"]
            else:
                raise AssertionError("Invalid Cover pair was accepted")
        order(1, "native_result", receipt + f"1-1:d2m012;1-2:c99e{origin}11;2-1:-;2-2:-")
        assert room.statuses["1-1"]["d"] == (2, "1-2", "0", "m")
        assert room.statuses["1-2"]["c"] == (99, "1-1", origin, "e")
        guest = state_line("abcdefabcdef", room.view(2), 0, 0)
        assert f"1-2:c:99:1-1:{origin}:e" in guest
        order(1, "wait")
        handoff = ";".join(
            f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        order(1, "engine_next", "2-1@" + handoff + "@S:X;1-1:-;1-2:-;2-1:-;2-2:-")
        assert room.active == "2-1" and not any(room.statuses.values())

    room, order = room_for("p023", 4)
    order(1, "native_begin", "BATTLE_ABILITY_GUARDIAN@9:11")
    order(1, "native_result", report(room) + "1-1:k3oo11;1-2:-;2-1:-;2-2:-")
    assert room.statuses["1-1"]["k"] == (3, "1-1", "o", "o")

    room, order = room_for("p029", 3)
    order(1, "native_begin", "BATTLE_ABILITY_TIME_BREAK@9:11")
    assert set(room.native_pending[2]) == {key for key, unit in room.units.items()
                                         if key != room.active and unit["hp"] > 0}
    stops = ";".join(f"{key}:{'z2s011' if key != '1-1' else '-'}"
                     for key, unit in room.units.items() if unit["hp"] > 0)
    order(1, "native_result", report(room) + stops)
    assert all(room.statuses[key]["z"] == (2, "1-1", "0", "s")
               for key in room.units if key != "1-1" and room.units[key]["hp"] > 0)
    assert "z" not in room.statuses.get("1-1", {})
    assert room.active == "1-1"
    visual = room.replays[-1]
    assert visual["skill"] == "BATTLE_ABILITY_TIME_BREAK" and visual["cell"] == "9:11"
    assert visual["targets"] == {key: (unit["cell"], 0, "s") for key, unit in room.units.items() if key != "1-1"}
    assert state_line("abcdef", room.view(1), 0, False).rstrip().split("|")[9] == "-"
    guest_visual = state_line("abcdef", room.view(2), 0, False).split("|")[9]
    for key, (cell, _, _) in visual["targets"].items():
        assert f"{key}:{cell}:0:s" in guest_visual
    print("Guardian, Time Break and both Cover variants reuse the exact status bridge.")


def verify_special_skill_receipts(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    fixture = Path(__file__).resolve().parents[3] / "docs" / "test-fixtures"

    def result_rows(room, updates):
        rows = []
        for key, unit in room.units.items():
            target = dict(unit, **updates.get(key, {}))
            rows.append(f"{key}:{unit['hp']}:{target['hp']}:{int(unit['tp'])}:{int(target['tp'])}:"
                        f"{target['cell']}:{target['facing']}")
        return ";".join(rows)

    def reject(room, operation, reason):
        def snapshot():
            return (room.revision, json.dumps(room.units), room.native_pending, room.burning.copy(),
                    room.charges.copy(), room.puddles.copy(), room.weather)
        before = snapshot()
        try:
            operation()
        except ValueError as error:
            assert reason in str(error), error
            assert before == snapshot()
        else:
            raise AssertionError(reason)

    if "BATTLE_ABILITY_PRAY_GALE" in rules["units"]["p024"]["combat"]["native_moves"]:
        setup = json.loads((fixture / "demo-special-hall.json").read_bytes())
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     ice_test=True, terrain_bridge=True, status_bridge=True, buff_read=True,
                     field_objects=True, field_bridges=True, inventory_bridge=True, overheal_bridge=True,
                     wind_sync=True)
        effects = "@S:X;" + ";".join(f"{key}:-" for key in room.units)
        effects += "@V:" + ";".join(f"{key}:{'0' * len(BUFF_IDS)}" for key in room.units)
        effects += "@OBJ:-"
        room.schedule = -1
        handoff = "2-1@" + ";".join(f"{key}:{u['hp']}:{u['tp']}:{u['cell']}:{u['facing']}"
                                     for key, u in room.units.items())
        reject(room, lambda: room.accept_engine_turn(handoff + "@WN:4" + effects), "风力回报无效")
        room.accept_engine_turn(handoff + "@WN:3" + effects)
        assert room.view(2)["wind"] == 3
        room.units["2-1"]["tp"] = 3
        cell = room.units["2-1"]["cell"]
        room.begin_native(2, f"BATTLE_ABILITY_PRAY_GALE@{cell}")
        report = "south@" + result_rows(room, {"2-1": {"tp": 2}})
        reject(room, lambda: room.finish_native(1, report + effects), "风力回报无效")
        reject(room, lambda: room.finish_native(1, report + "@WN:3" + effects), "缺少暴风回报")
        room.finish_native(1, report + "@WN:2" + effects)
        assert room.view(2)["wind"] == 2 and room.units["2-1"]["tp"] == 2
        assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|WN:2\n")
        room.finish_turn()
        handoff = "2-1@" + ";".join(f"{key}:{u['hp']}:{u['tp']}:{u['cell']}:{u['facing']}"
                                     for key, u in room.units.items())
        room.accept_engine_turn(handoff + "@WN:3" + effects)
        assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|WN:3\n")
        print("Gale mirrors cast and expiry with every skill bridge enabled.")

    rain = rules["units"]["p024"]["combat"]["native_moves"].get("BATTLE_ABILITY_PRAY_RAINY")
    if rain:
        assert rain["rain"] and rain["impact"] == "WEATHER" and rain["minimum"] == rain["maximum"] == 0
        rain_setup = json.loads((fixture / "demo-rain.json").read_bytes())
        if rain_setup["map"] not in rules["maps"]:
            rain_setup = json.loads((fixture / "demo-special-hall.json").read_bytes())
        fire_cell, wet_cell = ("12:12", "7:6") if rain_setup["map"] == "grass" else ("9:15", "10:7")
        options = dict(original=True, native=True, host_actions=True, ice_test=True, terrain_bridge=True)
        room = Match(rules, rain_setup, 60, **options)
        actor = "2-1"
        room.begin_turn(actor)
        cell = room.units[actor]["cell"]
        order = f"BATTLE_ABILITY_PRAY_RAINY@{cell}"
        reject(room, lambda: room.begin_native(2, order), "需要主机原版天气回报")
        room = Match(rules, rain_setup, 60, rain_sync=True, wind_sync=True, status_bridge=True,
                     buff_read=True, field_objects=True, field_bridges=True, inventory_bridge=True,
                     overheal_bridge=True, **options)
        effects = "@S:X;" + ";".join(f"{key}:-" for key in room.units)
        effects += "@V:" + ";".join(f"{key}:{'0' * len(BUFF_IDS)}" for key in room.units) + "@OBJ:-"
        room.schedule = -1
        handoff = actor + "@" + ";".join(f"{key}:{u['hp']}:{u['tp']}:{u['cell']}:{u['facing']}"
                                          for key, u in room.units.items())
        reject(room, lambda: room.accept_engine_turn(handoff + "@WN:0" + effects), "天气回报无效")
        reject(room, lambda: room.accept_engine_turn(handoff + "@WN:0@WX:01" + effects), "天气回报无效")
        room.accept_engine_turn(handoff + "@WN:0@WX:0" + effects)
        room.units[actor]["tp"] = 3
        room.burning.add(fire_cell)
        room.begin_native(2, order)
        report = "south@" + result_rows(room, {actor: {"tp": 3 - rain["tp"]}})
        weather = "@WN:0@WX:3" + effects
        reject(room, lambda: room.finish_native(1, report + "@WN:0@WX:2" + effects), "缺少暴雨回报")
        reject(room, lambda: room.finish_native(1, report + "@R:W999:999" + weather), "战场不一致")
        reject(room, lambda: room.finish_native(1, report + f"@R:W{wet_cell};W{wet_cell}" + weather), "地形反应回报无效")
        reject(room, lambda: room.finish_native(1, report + f"@R:W{fire_cell}" + weather), "地形反应结果重叠")
        room.finish_native(1, report + f"@F:{fire_cell}@R:W{fire_cell};W{wet_cell}" + weather)
        assert room.weather == 3 and room.puddles == {fire_cell, wet_cell} and not room.burning
        assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|WN:0|WX:3\n")
        room.finish_turn()
        handoff = actor + "@" + ";".join(f"{key}:{u['hp']}:{u['tp']}:{u['cell']}:{u['facing']}"
                                          for key, u in room.units.items())
        room.accept_engine_turn(handoff + f"@R:D{wet_cell}@WN:0@WX:0" + effects)
        assert room.weather == 0 and room.puddles == {fire_cell} and room.drained == {wet_cell}
        print("Rain receipt atomically mirrors weather, extinguished fire and full-board puddle changes.")

    setup = json.loads((fixture / "demo-special-hall.json").read_bytes())
    setup["teams"][0][1]["unit"] = "p014"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True,
                 buff_read=True, status_bridge=True, ice_test=True)
    room.begin_turn("1-1")
    room.units["1-1"].update(cell="10:12", tp=3)
    room.units["1-2"]["cell"] = "10:11"
    room.units["2-1"]["cell"] = "10:10"
    order = "BATTLE_ABILITY_HORSE_TACKLE@10:11@10:13"
    room.status_bridge = False
    reject(room, lambda: room.begin_native(1, order), "蓄力中断同步")
    room.status_bridge = True
    room.begin_native(1, order.replace("10:13", "10:10"))
    room.command(1, dict(revision=room.revision, action="native_reject"))
    assert room.units["1-2"]["cell"] == "10:11"
    room.charges["1-2"] = (1, "BATTLE_ABILITY_HEAVY_SMASH", "10:10")
    room.begin_native(1, order)
    statuses = "@S:X;1-1:-;1-2:-;2-1:-;2-2:-"
    buffs = "@V:" + ";".join(f"{key}:{'33' if key == '1-2' else '00'}{'0' * (len(BUFF_IDS) - 2)}"
                              for key in room.units)
    report = "west@" + result_rows(room, {"1-1": {"tp": 0}, "1-2": {"cell": "10:13"}}) + statuses + buffs
    reject(room, lambda: room.finish_native(1, report.replace(":10:13:", ":10:14:") + "@CH:C1-2:1"), "第二落点不一致")
    room.finish_native(1, report + "@CH:C1-2:1")
    assert room.units["1-2"]["cell"] == "10:13" and room.units["1-1"]["tp"] == 0
    assert room.buff_durations["1-2"][:2] == "33" and not room.charges

    setup = json.loads((fixture / "demo-special-hall.json").read_bytes())
    setup["teams"][0][0]["unit"] = "p030"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True, terrain_bridge=True)
    room.begin_turn("1-1")
    room.units["1-1"].update(cell="10:12", tp=3)
    room.units["2-1"]["cell"] = "10:9"
    room.burning = {"10:12"}
    room.begin_native(1, "BATTLE_ABILITY_BURN_FIELD@10:9")
    report = "west@" + result_rows(room, {"1-1": {"tp": 0}, "2-1": {"hp": 328}})
    reject(room, lambda: room.finish_native(1, report + "@10:10;11:10"), "地形回报超出选中区域")
    room.finish_native(1, report + "@10:11;10:10;10:8")
    assert room.burning == {"10:12", "10:11", "10:10", "10:8"} and room.units["2-1"]["hp"] == 328
    print("Horse Tackle guards the exact landing and can accept native charge interruption; Burn Field bounds fire to its line.")

    moves = rules["units"]["p029"]["combat"]["native_moves"]
    if "BATTLE_ABILITY_TIME_REWIND" not in moves:
        assert "BATTLE_ABILITY_DEJAVU" not in moves
        return
    setup = json.loads((fixture / "demo-rewind.json").read_bytes())
    for skill, cost, center in (("TIME_REWIND", 2, "10:10"), ("DEJAVU", 4, "9:11")):
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     ice_test=True, terrain_bridge=True, status_bridge=True, buff_read=True,
                     field_objects=True, field_bridges=True, inventory_bridge=True, overheal_bridge=True,
                     wind_sync=True)
        room.begin_turn("1-1")
        room.units["1-1"].update(cell="9:11", tp=cost)
        room.units["2-1"].update(cell="10:10", hp=328, tp=1)
        command = f"BATTLE_ABILITY_{skill}@{center}"
        room.charges["1-2"] = (1, "BATTLE_ABILITY_FIRE_MAGIC_P018", "10:10")
        reject(room, lambda: room.begin_native(1, command), "没有蓄力")
        room.charges.clear()
        room.begin_native(1, command)
        assert set(room.native_pending[2]) == (set(room.units) if skill == "DEJAVU" else {"2-1"})
        restored = {"cell": "9:7", "hp": 410, "tp": 3 if skill == "DEJAVU" else 1}
        report = "east@" + result_rows(room, {"1-1": {"tp": 0}, "2-1": restored}) + "@WN:3"
        statuses = "@S:X;1-1:-;1-2:-;2-1:P2P021;2-2:-"
        buffs = "@V:" + ";".join(f"{key}:{'2' if key == '2-1' else '0'}{'0' * (len(BUFF_IDS) - 1)}"
                                  for key in room.units)
        reject(room, lambda: room.finish_native(1, report + buffs + "@OBJ:-"), "精确状态回报")
        room.finish_native(1, report + statuses + buffs + "@OBJ:-")
        assert all(room.units["2-1"][field] == value for field, value in restored.items())
        assert room.statuses["2-1"]["P"] == (2, "2-1", "0", "P")
        assert room.buff_durations["2-1"][0] == "2"
    print("Rewinds deliver historical position, HP, TP and exact effects with every skill bridge enabled.")


def verify_nonending_action_limit(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-host-actions.json").read_bytes())
    setup["teams"][1][0]["unit"] = "p012"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)

    def command(seat, action, target=None):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    def receipt(landing, *, handoff=False):
        rows = []
        for key, unit in room.units.items():
            hp, tp = unit["hp"], int(unit["tp"])
            if handoff:
                rows.append(f"{key}:{hp}:{tp}:{unit['cell']}:{unit['facing']}")
            else:
                own = key == "2-1"
                rows.append(f"{key}:{hp}:{hp}:{tp}:{tp - int(own)}:"
                            f"{landing if own else unit['cell']}:{unit['facing']}")
        return ("2-1" if handoff else "west") + "@" + ";".join(rows)

    moon = "BATTLE_ABILITY_MOON_JUMP"
    command(1, "ready")
    command(2, "ready")
    command(1, "engine_next", "2-1")
    room.units["2-1"].update(cell="9:7", tp=3)
    command(2, "native_begin", f"{moon}@10:7")
    command(1, "native_reject")
    assert not room.free_action_used
    command(2, "native_begin", f"{moon}@10:7")
    command(1, "native_result", receipt("10:7"))
    assert room.active == "2-1" and room.free_action_used and room.actions_left == 1 and not room.moved

    for action, target in (("native_begin", f"{moon}@10:8"), ("move_cast", f"9:7@{moon}@10:8")):
        revision = room.revision
        try:
            command(2, action, target)
        except ValueError as exc:
            assert "不结束行动" in str(exc)
        else:
            raise AssertionError(f"Moon Jump repeated through {action}")
        assert room.revision == revision and room.native_pending is None and not room.moved
    command(2, "native_begin", f"basic@{room.units['1-1']['cell']}")
    command(1, "native_reject")
    command(2, "wait")
    command(1, "engine_next", receipt(None, handoff=True))
    assert not room.free_action_used
    command(2, "native_begin", f"{moon}@10:8")
    print("Non-ending skills share one turn budget; Moon Jump cannot repeat even through a queued move.")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    verify(folder)
    verify_nonending_action_limit(folder)
    verify_added_heroes(folder)
    verify_overheal_transport(folder)
    verify_status_receipts(folder)
    verify_exact_status_receipts(folder)
    verify_status_class_skills(folder)
    verify_status_origins(folder)
    verify_item_cost_gate(folder)
    verify_inventory_receipts(folder)
    verify_double_item(folder)
    verify_mimic(folder)
    verify_mimic_special_commands(folder)
    verify_regeneration(folder)
    verify_puddle_paralysis(folder)
    verify_counted_shield(folder)
    verify_ice_shield_and_revive(folder)
    verify_angry_sky(folder)
    verify_charged_fire(folder)
    verify_special_skill_receipts(folder)
    verify_forced_status_handoff(folder)
    verify_kings_shield(folder)
    verify_battle_funds(folder)
    verify_disabling_statuses(folder)
    verify_speech(folder)
    verify_native_status_triggers(folder)
    verify_protective_statuses(folder)
    verify_immovable(folder)
    verify_status_cure(folder)
    verify_mixed_hp_line(folder)
    verify_charge_handoff(folder, "p014", "BATTLE_ABILITY_HEAVY_SMASH", "AROUND", "9:7", {"1-1"})
    verify_charge_handoff(folder, "p022", "BATTLE_ABILITY_PENETRATE_ARROW_II", "STRAIGHT",
                          "9:11", {"1-1", "1-2"})
