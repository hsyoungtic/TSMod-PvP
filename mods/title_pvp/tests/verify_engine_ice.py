"""Check the experimental engine handoff and terrain receipt against exported data."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buff_schema import BUFF_IDS
import build
from steam_game import state_line
from sync_match import Match


def verify_buff_catalog():
    def export_with(change):
        rules = json.loads((build.MOD / "rules.json").read_bytes())
        original = build.data_table

        def replace_row(pak, name):
            table = original(pak, name)
            change(name, table)
            return table

        with patch.object(build, "data_table", replace_row):
            build.prepare_rules(rules)
        return rules["units"]

    def uncovered_replacement(name, table):
        if name == "GOP_Battle_BuffEffectAtk":
            table["BATTLE_BUFFEFFECTATK_B_FIGHTING_SPIRIT_II"]["BuffEffect1"]["v"] = "BATTLE_BUFFEFFECT_B_LUK_UP_I"

    units = export_with(uncovered_replacement)
    assert "unsupported_buff_upgrade" in units["p003"]["combat"]["native_blocked"][
        "BATTLE_ABILITY_FIGHTING_SPIRIT"]
    def long_extension(name, table):
        if name == "GOP_Battle_Ability":
            table["BATTLE_ABILITY_ABILITY_EXTENSION_ACCELERATION"]["iParam1"]["v"] = 7

    units = export_with(long_extension)
    assert "unsupported_buff_upgrade" in units["p005"]["combat"]["native_blocked"][
        "BATTLE_ABILITY_ACCELERATION"]
    def different_attack_id(name, table):
        if name == "GOP_Battle_AttackParam":
            table["BATTLE_ATTACKPARAM_ABILITY_ACCELERATION"]["SelfId"]["v"] = "BATTLE_ATTACKPARAM_TEST_SHARED_BUFF"

    units = export_with(different_attack_id)
    assert units["p005"]["combat"]["native_moves"]["BATTLE_ABILITY_ACCELERATION"]["buff_sync"]

    def remove_both_kinds(name, table):
        if name == "GOP_Battle_BuffEffectAtk":
            table["BATTLE_BUFFEFFECTATK_DB_UN_BUFF"]["bRemoveDebuffAll"]["v"] = True

    units = export_with(remove_both_kinds)
    assert "buff" in units["p010"]["combat"]["native_blocked"]["BATTLE_ABILITY_ICE_SPECIAL"]

    def change_ice_radius(name, table):
        if name == "GOP_Battle_AttackParam":
            table["BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL"]["fEffectiveRangeLevel"]["v"] = 1

    def change_ice_shape(name, table):
        if name == "GOP_Battle_AttackParam":
            shape = table["BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL"]["eEffectableRangeType"]
            shape["v"] = shape["v"].replace("CIRCLE", "POINT")

    for change in (change_ice_radius, change_ice_shape):
        combat = export_with(change)["p010"]["combat"]
        skill = "BATTLE_ABILITY_ICE_SPECIAL"
        assert skill not in combat["native_moves"]
        assert {"terrain", "buff"} <= set(combat["native_blocked"][skill])
    print("Glacial Moon rejects a changed radius or shape for both terrain and buff synchronization.")
    print("Shared buff admission depends on effect support and duration, independent of the attack ID.")


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-effects.json").read_bytes())
    clock = [100]
    room = Match(rules, setup, 60, clock=lambda: clock[0], original=True, native=True,
                 engine_order=True, ice_test=True)

    def order(seat, action, target=None):
        room.command(seat, dict(revision=room.revision, action=action, target=target))

    def reject(seat, action, target):
        before = room.revision
        try:
            order(seat, action, target)
        except ValueError:
            assert room.revision == before
            return
        raise AssertionError(f"{action}: invalid command accepted")

    order(1, "ready")
    order(2, "ready")
    assert room.active is None and room.view(2)["schedule"] == -1
    reject(2, "engine_next", "2-2")
    order(1, "engine_next", "2-2")
    assert room.active == "2-2" and room.turn_preview() == ["2-2"]

    order(2, "move", "21:11")
    order(2, "native_begin", "BATTLE_ABILITY_ICE_ARROW@18:11")
    report = "west@" + ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (2 if key == '2-2' else 0)}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items())
    reject(2, "native_result", report)
    assert not room.frozen
    order(2, "native_result", report + "@ice")
    assert room.frozen == {"18:11"} and room.view(1)["schedule"] == 3
    assert "|18:11|" in state_line("abcdefabcdef", room.view(1), 0, 0)
    reject(2, "wait", None)
    reject(1, "engine_next", "9-9")
    order(1, "engine_next", "1-3")
    assert room.frozen == {"18:11"} and room.turn_preview() == ["1-3"]
    order(1, "wait")
    assert room.view(1)["schedule"] == 0
    clock[0] = room.deadline
    room.tick()
    assert room.winner == 3 and room.schedule is None
    print("Engine callback authority, action bits, ice receipt, wire snapshot, and handoff timeout verified")

    room = Match(rules, setup, 60, original=True, native=True, ice_test=True)
    room.begin_turn("1-1")
    target = "1-2"
    skill = "BATTLE_ABILITY_DEFFENCE_MEASURE"
    reject(1, "native_begin", f"{skill}@2:10")
    order(1, "native_begin", f"{skill}@2:11")
    rows = []
    for key, unit in room.units.items():
        hp, tp = unit["hp"], int(unit["tp"])
        rows.append(f"{key}:{hp}:{hp}:{tp}:{tp - int(key == '1-1')}:{unit['cell']}:{unit['facing']}")
    order(1, "native_result", "east@" + ";".join(rows))
    cast = room.bulwark[target]["cast"]
    assert room.bulwark[target]["turns"] == 3
    assert f"|1-2:{cast}:3|" in state_line("abcdefabcdef", room.view(2), 0, 0)
    order(1, "wait")
    assert room.bulwark == {target: {"cast": cast, "turns": 3}}
    for turns_left in (2, 1, 0):
        room.begin_turn(target)
        order(1, "wait")
        if turns_left:
            assert room.bulwark[target] == {"cast": cast, "turns": turns_left}
    assert target not in room.bulwark
    print("Bulwark confirmed in the room for three recipient turns, then removed from both snapshots")

    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, buff_read=True)
    order(1, "ready")
    order(2, "ready")

    empty_buffs = "0" * len(BUFF_IDS)

    def buff_receipt(target_turns, recipient=target):
        return "@V:" + ";".join(f"{key}:{target_turns if key == recipient else empty_buffs}"
                               for key in sorted(room.units))

    def buff_handoff(actor, target_turns):
        rows = ";".join(f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
                        for key, unit in room.units.items())
        return f"{actor}@{rows}" + buff_receipt(target_turns)

    reject(1, "engine_next", buff_handoff("1-1", "x" + empty_buffs[1:]))
    reject(1, "engine_next", buff_handoff("1-1", "0000"))
    order(1, "engine_next", buff_handoff("1-1", empty_buffs))
    order(1, "native_begin", f"{skill}@2:11")
    report = "east@" + ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (key == '1-1')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    other_stats = empty_buffs[4:]
    reject(2, "native_result", report + buff_receipt("0033" + other_stats))
    reject(1, "native_result", report)
    order(1, "native_result", report + buff_receipt("0033" + other_stats))
    assert not room.bulwark
    for expected in ("0033", "0022", "0011", "0000"):
        assert f"{target}:{expected + other_stats}" in state_line("abcdefabcdef", room.view(2), 0, 0)
        if expected != "0000":
            order(1, "wait")
            assert room.buff_durations[target] == expected + other_stats
            remaining = str(int(expected[-1]) - 1)
            order(1, "engine_next", buff_handoff(target, "00" + remaining * 2 + other_stats))
    print("Bulwark variants and expiry come from host receipts at cast and handoff.")

    setup = json.loads((folder / "demo-buff-readback.json").read_bytes())
    for seat, skill, cost, initial_stats, settled_stats in (
        (1, "FIGHTING_SPIRIT", 2, "0022001100", "0022003300"),
        (2, "ACCELERATION", 1, "0000003301", "0000003304"),
    ):
        actor, recipient = f"{seat}-1", f"{seat}-2"
        command = f"BATTLE_ABILITY_{skill}@{setup['teams'][seat - 1][1]['cell']}"
        for bridge in (False, True):
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                         ice_test=True, buff_read=bridge)
            order(1, "ready")
            order(2, "ready")
            handoff = buff_handoff(actor, empty_buffs).partition("@V:")[0]
            if bridge:
                handoff += buff_receipt(initial_stats.ljust(len(BUFF_IDS), "0"), recipient)
            order(1, "engine_next", handoff)
            if not bridge:
                reject(seat, "native_begin", command)
                continue
            order(seat, "native_begin", command)
            assert bool(room.remote_order) == (seat == 2)
            settled_stats = settled_stats.ljust(len(BUFF_IDS), "0")
            settlement = "east@" + ";".join(
                f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
                f"{int(unit['tp']) - (cost if key == actor else 0)}:{unit['cell']}:{unit['facing']}"
                for key, unit in room.units.items()
            ) + buff_receipt(settled_stats, recipient)
            reject(2, "native_result", settlement)
            initial_tp = room.units[actor]["tp"]
            order(1, "native_result", settlement)
            assert room.units[actor]["tp"] == initial_tp - cost and not room.remote_order
            assert room.buff_durations[recipient] == settled_stats
            handoff = buff_handoff(recipient, empty_buffs).partition("@V:")[0]
            expired_stats = ("0000003300" if seat == 2 else "0022000000").ljust(len(BUFF_IDS), "0")
            order(seat, "wait")
            order(1, "engine_next", handoff + buff_receipt(expired_stats, recipient))
            assert room.active == recipient and room.buff_durations[recipient] == expired_stats
    print("Raging Beast and Haste preserve coexisting effects and settle from host receipts.")

    for actor_unit, skill, target, cost, damage, tp_gain, stats in (
        ("p011", "MOTIVATION", "1-2", 1, 0, 1, "00330000003300"),
        ("p006", "BREAKDOWN", "2-1", 4, 100, 0, "00330000000055"),
        ("p006", "BREAKDOWN", "2-1", 4, 0, 0, "00330000000000"),
        ("p007", "SUREHIT", "1-1", 1, 0, 0, "00330000000000110"),
        ("p008", "ATTACK_FORM", "1-1", 1, 0, 0, "00333000000000003"),
        ("p013", "BLINK", "1-2", 1, 0, 0, "003300000000000004"),
        ("p016", "SERIOUSLY", "1-1", 1, 0, 0, "0033300000000000033"),
        ("p025", "CLOTHES_OFF", "2-1", 1, 25, 0, "0033000000000000000033"),
        ("p029", "GREAT_ACCELERATION", "1-2", 1, 0, 0, "003300000000000000000004"),
        ("p022", "STICKY_BOMB", "2-1", 1, 0, 0, "0033" + "0" * 20 + "3"),
        ("p012", "WEAKEN_DANCE", "2-1", 1, 0, -1, "0033" + "0" * 25 + "44"),
    ):
        setup["teams"][0][0]["unit"] = actor_unit
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     ice_test=True, buff_read=True)
        order(1, "ready")
        order(2, "ready")
        if target == "2-1":
            room.units[target]["cell"] = "9:13" if skill == "STICKY_BOMB" else "9:14"
        room.units["1-1"]["tp"] = cost
        initial_buffs = "0033" + other_stats
        handoff = buff_handoff("1-1", empty_buffs).partition("@V:")[0]
        order(1, "engine_next", handoff + buff_receipt(initial_buffs, target))
        order(1, "native_begin", f"BATTLE_ABILITY_{skill}@{room.units[target]['cell']}")
        before_tp = room.units["1-1"]["tp"]
        target_before = room.units[target].copy()
        actor_gain = -tp_gain if skill == "WEAKEN_DANCE" else 0
        tp_deltas = {"1-1": actor_gain - cost}
        if target != "1-1":
            tp_deltas[target] = tp_gain
        settlement = "east@" + ";".join(
            f"{key}:{unit['hp']}:{unit['hp'] - (damage if key == target else 0)}:{int(unit['tp'])}:"
            f"{int(unit['tp']) + tp_deltas.get(key, 0)}:"
            f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items()
        )
        reject(1, "native_result", settlement)
        stats = stats.ljust(len(BUFF_IDS), "0")
        order(1, "native_result", settlement + buff_receipt(stats, target))
        assert room.units["1-1"]["tp"] == before_tp - cost + actor_gain
        assert room.units[target]["hp"] == target_before["hp"] - damage
        assert room.units[target]["tp"] == target_before["tp"] + tp_deltas.get(target, 0)
        assert room.buff_durations[target] == stats
    print("Single-target and conditional attribute skills use host TP, HP, and effect receipts.")

    setup = json.loads((folder / "demo-stat-conditions.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, buff_read=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", buff_handoff("1-2", empty_buffs))
    command = "BATTLE_ABILITY_INCREASE_LUCK@10:15"
    order(1, "native_begin", command)
    units = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (key == '1-2')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    luck_slot = BUFF_IDS.index("BATTLE_BUFFEFFECT_B_LUK_UP_II_M")
    luck = empty_buffs[:luck_slot] + "3" + empty_buffs[luck_slot + 1:]
    durations = {key: luck if unit["seat"] == 1 else empty_buffs for key, unit in room.units.items()}
    report = "west@" + units + "@V:" + ";".join(f"{key}:{turns}" for key, turns in durations.items())
    reject(2, "native_result", report)
    order(1, "native_result", report)
    assert room.buff_durations == durations
    guest = state_line("abcdefabcdef", room.view(2), 0, 0)
    assert all(f"{key}:{turns}" in guest for key, turns in durations.items())
    print("Increase Luck mirrors all three allies and no enemies from a self-cell cast.")

    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, buff_read=True)
    order(1, "ready")
    order(2, "ready")
    room.units["1-2"]["tp"] = 0
    order(1, "engine_next", buff_handoff("1-1", empty_buffs))
    assert room.units["1-2"]["tp"] == 0 and room.units["1-3"]["tp"] > 0
    order(1, "native_begin", "BATTLE_ABILITY_TP3_TIGHTEN@9:15")
    units = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (2 if key == '1-1' else 0)}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    effects = list(empty_buffs)
    for effect in ("STR_UP_II_L", "INT_UP_II_L"):
        effects[BUFF_IDS.index("BATTLE_BUFFEFFECT_B_" + effect)] = "3"
    buffs = "".join(effects)
    order(1, "native_result", "west@" + units + buff_receipt(buffs, "1-2"))
    assert room.buff_durations["1-2"] == buffs
    assert all(value == empty_buffs for key, value in room.buff_durations.items() if key != "1-2")
    print("Assist [TP0] mirrors the host's TP-zero ally result from a group cast.")

    move_effect = BUFF_IDS.index("BATTLE_BUFFEFFECT_B_MOV_UP_II")
    slow_effect = BUFF_IDS.index("BATTLE_BUFFEFFECT_DB_MOV_DOWN_II")

    def reach_with(unit_buffs):
        nonlocal room
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     ice_test=True, buff_read=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", buff_handoff("1-2", unit_buffs))
        assert room.active == "1-2"
        return room.reachable()

    base = reach_with(empty_buffs)
    effects = list(empty_buffs)
    effects[move_effect] = "3"
    boosted = reach_with("".join(effects))
    assert base < boosted
    effects = list(empty_buffs)
    effects[slow_effect] = "3"
    slowed = reach_with("".join(effects))
    assert slowed < base
    print("Movement buffs expand or shrink the room's reachable cells until expiry.")

    setup = json.loads((folder / "demo-move-effects-street.json").read_bytes())
    jump_effect = BUFF_IDS.index("BATTLE_BUFFEFFECT_B_JMP_UP_II")

    def street_reach(*slots):
        durations = list(empty_buffs)
        for slot in slots:
            durations[slot] = "1"
        return reach_with("".join(durations))

    base = street_reach()
    move_only = street_reach(move_effect)
    jump_only = street_reach(jump_effect)
    slowed = street_reach(slow_effect)
    combined = street_reach(move_effect, jump_effect)
    assert slowed < base < move_only < combined
    assert base < jump_only < combined
    assert "16:3" in jump_only - move_only
    assert "23:1" in move_only - jump_only
    assert set(room.view(1)["reachable"]) == combined
    order(1, "move", "16:3")
    rows = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp'])}:"
        f"{'16:3' if key == '1-2' else unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    order(1, "native_result", f"none@{rows}" + buff_receipt(room.buff_durations["1-2"], "1-2") + "@MV:arrived")
    assert room.units["1-2"]["cell"] == "16:3"
    order(1, "undo_move")
    assert room.units["1-2"]["cell"] == "18:0" and room.reachable() == combined
    order(1, "wait")
    order(1, "engine_next", buff_handoff("1-2", empty_buffs))
    assert room.reachable() == base
    assert room.view(2)["buff_durations"]["1-2"] == empty_buffs
    print("Street movement and jump have distinct boundary cells and restore range after undo and host expiry.")

    setup = json.loads((folder / "demo-teleport.json").read_bytes())
    for element in ("FIRE", "ICE"):
        extended = rules["units"]["p018"]["combat"]["native_moves"][f"BATTLE_ABILITY_{element}_MAGIC_P018"]
        assert extended["maximum"] == 5 and not extended.get("native_range")
    assert rules["units"]["p004"]["combat"]["native_moves"]["BATTLE_ABILITY_FIRE_MAGIC"]["maximum"] == 4
    for hero, skill in (("p010", "ICE_MAGIC"), ("p018", "ICE_MAGIC_P018")):
        setup["teams"][1][0]["unit"] = hero
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        room.units["2-1"]["tp"] = 5
        order(2, "native_begin", f"BATTLE_ABILITY_{skill}@9:9")
        rows = [
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp'])}:"
            f"{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        ]
        report = "south@" + ";".join(rows)
        reject(1, "native_result", report)
        reject(1, "native_result", report + "@9:9;9:9")
        reject(1, "native_result", report + "@8:7")
        assert not room.frozen
        order(1, "native_result", report + "@8:9;9:9;9:10")
        assert room.frozen == {"8:9", "9:9", "9:10"}
        assert "|8:9,9:10,9:9|" in state_line("abcdefabcdef", room.view(2), 0, 0)
    print("Both area-ice skills carry only the host-reported tiles to the guest snapshot.")

    setup["teams"][1][0]["unit"] = "p010"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, buff_read=True)
    order(1, "ready")
    order(2, "ready")
    room.units["2-1"]["cell"] = "9:9"
    room.units["1-1"]["cell"] = "9:11"
    buffed = list(empty_buffs)
    buffed[BUFF_IDS.index("BATTLE_BUFFEFFECT_B_MOV_UP_II")] = "3"
    buffed = "".join(buffed)
    handoff = buff_handoff("2-1", empty_buffs).partition("@V:")[0] + buff_receipt(buffed, "1-1")
    order(1, "engine_next", handoff)
    assert room.buff_durations["1-1"] == buffed
    room.units["2-1"]["tp"] = 4
    before_hp = room.units["1-1"]["hp"]
    order(2, "native_begin", "BATTLE_ABILITY_ICE_SPECIAL@9:11")
    rows = ";".join(
        f"{key}:{unit['hp']}:{unit['hp'] - (115 if key == '1-1' else 0)}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - (4 if key == '2-1' else 0)}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    report = "south@" + rows + "@9:11;9:12" + buff_receipt(empty_buffs, "1-1")
    reject(2, "native_result", report)
    order(1, "native_result", report)
    assert room.frozen == {"9:11", "9:12"}
    assert room.buff_durations["1-1"] == empty_buffs
    assert room.units["1-1"]["hp"] < before_hp and room.units["2-1"]["tp"] == 0
    print("Glacial Moon mirrors a radius-two ice patch and clears the target's host-reported buffs.")

    for hero, skill in (("p004", "FIRE_MAGIC"), ("p018", "FIRE_MAGIC_P018")):
        setup["teams"][1][0]["unit"] = hero
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True,
                     terrain_bridge=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        room.units["2-1"]["tp"] = 3
        room.frozen.add("9:9")
        command = f"BATTLE_ABILITY_{skill}@9:9"
        room.terrain_bridge = False
        reject(2, "native_begin", command)
        room.terrain_bridge = True
        room.frozen = {"9:12", "8:8"}
        order(2, "native_begin", command)
        rows = [
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:"
            f"{int(unit['tp']) - 2 * (key == '2-1')}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        ]
        report = "south@" + ";".join(rows)
        reject(2, "native_result", report + "@9:9")
        reject(1, "native_result", report)
        reject(1, "native_result", report + "@9:9;9:9")
        reject(1, "native_result", report + "@9:12")
        reject(1, "native_result", report + "@8:8")
        reject(1, "native_result", report + "@dry@8:8")
        reject(1, "native_result", report + "@dry@9:8;9:8")
        room.terrain_bridge = False
        reject(1, "native_result", report + "@dry@9:8")
        room.terrain_bridge = True
        assert not room.burning
        assert not room.snow_melt
        order(1, "native_result", report + "@8:9;9:9;9:10@9:8")
        assert room.frozen == {"9:12", "8:8"}
        assert room.burning == {"8:9", "9:9", "9:10"}
        assert room.units["2-1"]["tp"] == 1
        receipt = room.snow_melt["9:8"]
        assert f"|8:8,9:12/8:9,9:10,9:9/9:8:{receipt}|" in state_line("abcdefabcdef", room.view(2), 0, 0)
        order(2, "wait")
        handoff = "1-1@" + ";".join(
            f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items()
        )
        reject(1, "engine_next", handoff + "@F:9:8")
        reject(1, "engine_next", handoff + "@F:8:9;8:9")
        order(1, "engine_next", handoff + "@F:8:9")
        assert room.burning == {"9:9", "9:10"} and room.expired_fire == {"8:9"}
        assert f"|8:8,9:12/9:10,9:9/9:8:{receipt}/8:9|" in state_line("abcdefabcdef", room.view(2), 0, 0)
    print("Both area-fire skills confirm host authority, terrain conflicts, and separate ice/fire snapshots.")

    setup["teams"][1][0]["unit"] = "p015"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    ability = "BATTLE_ABILITY_LONG_FIRE_ARROW"
    move = room.stats["2-1"]["native_moves"][ability]
    assert move["terrain"] == "fire_point" and move["radius"] == 0
    cost = int(move["tp"])
    room.units["2-1"].update(cell="9:7", tp=cost + 1)
    room.units["1-1"]["cell"] = "9:9"
    order(2, "native_begin", ability + "@9:10")
    order(1, "native_reject")
    order(2, "native_begin", ability + "@9:9")
    rows = []
    for key, unit in room.units.items():
        hp, tp = unit["hp"], int(unit["tp"])
        rows.append(f"{key}:{hp}:{hp - 20 * (key == '1-1')}:{tp}:"
                    f"{tp - cost * (key == '2-1')}:{unit['cell']}:{unit['facing']}")
    report = "south@" + ";".join(rows)
    reject(1, "native_result", report + "@9:10")
    order(1, "native_result", report + "@9:9")
    assert room.burning == {"9:9"} and room.units["2-1"]["tp"] == 1
    print("Long Fire Arrow defers empty-target rejection to the host and mirrors the confirmed impact tile.")

    setup["teams"][1][0]["unit"] = "p004"
    for origin, center, footprint, outside in (
        ("9:13", "9:10", {"7:10", "8:10", "9:10", "10:10", "11:10"}, "9:11"),
        ("9:11", "11:11", {"11:9", "11:10", "11:11", "11:12", "11:13"}, "10:11"),
    ):
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        ability = "BATTLE_ABILITY_FIRE_CARNIVAL"
        move = room.stats["2-1"]["native_moves"][ability]
        assert move["terrain"] == "fire_front5"
        cost = int(move["tp"])
        room.units["2-1"].update(cell=origin, tp=cost + 1)
        room.units["1-1"]["cell"] = center
        assert room.terrain_footprint(move, origin, center) == footprint
        room.frozen.add(sorted(footprint)[0])
        reject(2, "native_begin", ability + "@" + center)
        room.frozen.clear()
        order(2, "native_begin", ability + "@" + center)
        assert room.native_pending[2] == ["1-1"]
        rows = []
        for key, unit in room.units.items():
            hp, tp = unit["hp"], int(unit["tp"])
            rows.append(f"{key}:{hp}:{hp - 20 * (key == '1-1')}:{tp}:"
                        f"{tp - cost * (key == '2-1')}:{unit['cell']}:{unit['facing']}")
        report = "south@" + ";".join(rows)
        reject(1, "native_result", report + "@" + outside)
        burnable = footprint - {center}
        order(1, "native_result", report + "@" + ";".join(sorted(burnable)))
        assert room.burning == burnable and room.units["2-1"]["tp"] == 1
        assert room.view(2)["burning"] == sorted(burnable)
    print("Pillars of Fire accepts native subsets of each line and rejects nearby off-axis terrain.")

    for hero, ability, existing, reaction in (
        ("p004", "FIRE_MAGIC", "frozen", "@R:I9:9;W9:9"),
        ("p010", "ICE_MAGIC", "burning", "@F:9:9@R:W9:9"),
    ):
        setup["teams"][1][0]["unit"] = hero
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                     ice_test=True, terrain_bridge=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        room.units["2-1"]["tp"] = 3
        getattr(room, existing).add("9:9")
        order(2, "native_begin", f"BATTLE_ABILITY_{ability}@9:9")
        receipt = "south@" + ";".join(
            f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp']) - 2 * (key == '2-1')}:"
            f"{unit['cell']}:{unit['facing']}" for key, unit in room.units.items())
        reject(1, "native_result", receipt + "@9:9" + reaction)
        reject(1, "native_result", receipt + "@dry@R:W99:99")
        order(1, "native_result", receipt + "@dry" + reaction)
        assert not room.frozen and not room.burning and room.puddles == {"9:9"}
        assert "W9:9" in state_line("abcdefabcdef", room.view(2), 0, 0)
        order(2, "wait")
        handoff = "1-1@" + ";".join(
            f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
            for key, unit in room.units.items())
        order(1, "engine_next", handoff + "@R:D9:9")
        assert not room.puddles and room.drained == {"9:9"}
    print("Fire and ice transition to host-reported puddles, with removal reflected on handoff.")

    setup["teams"][1][0]["unit"] = "p010"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    ability = "BATTLE_ABILITY_ICE_SPIKE"
    cost = int(room.stats["2-1"]["native_moves"][ability]["tp"])
    room.units["2-1"]["tp"] = cost + 1
    room.units["1-1"]["cell"] = "9:9"
    room.frozen = {"9:9", "9:10"}
    reject(2, "native_begin", ability + "@9:9")
    room.terrain_bridge = True
    order(2, "native_begin", ability + "@9:9")
    receipt = "south@" + ";".join(
        f"{key}:{unit['hp']}:{unit['hp'] - 30 * (key == '1-1')}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - cost * (key == '2-1')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items())
    reject(1, "native_result", receipt + "@R:I9:10")
    order(1, "native_result", receipt + "@R:I9:9")
    assert room.frozen == {"9:10"} and room.thawed == {"9:9"} and not room.puddles
    assert room.units["2-1"]["tp"] == 1
    print("Icy Tomb clears enemy ice while leaving neighboring empty ice in place.")

    setup["teams"][1][0]["unit"] = "p030"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, terrain_bridge=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    ability = "BATTLE_ABILITY_ICE_IMPALE"
    move = room.stats["2-1"]["native_moves"][ability]
    room.units["2-1"]["tp"] = int(move["tp"]) + 1
    room.units["1-1"]["cell"] = "9:12"
    room.burning.add("9:11")
    reject(2, "native_begin", ability + "@10:8")
    order(2, "native_begin", ability + "@9:8")
    assert "1-1" in room.native_pending[2]
    receipt = "south@" + ";".join(
        f"{key}:{unit['hp']}:{unit['hp'] - 30 * (key == '1-1')}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - int(move['tp']) * (key == '2-1')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items())
    reject(1, "native_result", receipt + "@10:8")
    reject(1, "native_result", receipt + "@9:8@R:N10:8")
    order(1, "native_result", receipt + "@9:8;9:12;9:13@F:9:11@R:N9:12")
    assert room.frozen == {"9:8", "9:12", "9:13"} and room.expired_fire == {"9:11"}
    assert room.units["2-1"]["tp"] == 1 and room.view(2)["frozen"] == ["9:12", "9:13", "9:8"]
    assert room.view(2)["cleared_snow"] == ["9:12"]
    print("Gelid Barrage settles the chosen direction past its cursor and mirrors ice and extinguished fire.")


def verify_native_preview(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((build.ROOT / "docs/test-fixtures/demo-effects.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, ice_test=True)

    def command(seat, action, target=None):
        room.command(seat, dict(revision=room.revision, action=action, target=target))

    def reject(seat, action, target):
        before = room.revision, room.turn_preview()
        try:
            command(seat, action, target)
        except ValueError:
            assert before == (room.revision, room.turn_preview())
        else:
            raise AssertionError(f"{action}: invalid preview accepted")

    command(1, "ready")
    command(2, "ready")
    handoff = "2-2@" + ";".join(
        f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items())
    reject(2, "engine_next", handoff + "@AT:1-1")
    ct_word = "42c800004120000000000000"
    invalid_handoffs = (
        ("@AT:9-9", ()),
        ("@AT:" + ";".join(["1-1"] * 6), ()),
        ("@CT:00000000", ()),
        ("@CT:" + ";".join(["42c800007f80000000000000"] * len(room.units)), ()),
        ("@AT:1-1;2-2;1-1@CT:" + ";".join(["x"] + [ct_word] * (len(room.units) - 1)),
         ("1-1", "2-2", "1-1")),
    )
    for suffix, expected_preview in invalid_handoffs:
        replay = deepcopy(room)
        replay.command(1, dict(revision=replay.revision, action="engine_next", target=handoff + suffix))
        assert replay.active == "2-2" and replay.schedule is None and replay.winner is None
        assert replay.native_preview == expected_preview and not replay.native_ct
    ct = ";".join(["x", "y", *([ct_word] * (len(room.units) - 2))])
    room.charges["1-1"] = (1, "BATTLE_ABILITY_FIRE_001", room.units["1-1"]["cell"])
    replay = deepcopy(room)
    replay.command(1, dict(revision=replay.revision, action="engine_next",
                           target=handoff + "@CH:C1-1:1@AT:1-1;2-2;1-1@CT:" + ct))
    assert replay.active == "2-2" and not replay.charges and not replay.native_ct
    command(1, "engine_next", handoff + "@AT:1-1;2-2;1-1@CT:" + ct)
    room.charges.clear()
    assert room.turn_preview() == ["2-2", "1-1", "2-2", "1-1"]
    snapshot = state_line("abcdefabcdef", room.view(2), 0, 0)
    assert "|2-2,1-1,2-2,1-1|" in snapshot
    assert snapshot.endswith(f"|CT:{room.revision}:{ct}\n")
    assert state_line("abcdefabcdef", room.view(2), 0, 0, native_turn_bar=False) == (
        snapshot.removesuffix(f"|CT:{room.revision}:{ct}\n") + "\n")

    command(2, "move", "21:11")
    rows = ";".join(
        f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp'])}:"
        f"{'21:11' if key == '2-2' else unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()
    )
    command(1, "native_result", f"none@{rows}@MV:arrived")
    command(2, "native_begin", "BATTLE_ABILITY_ICE_ARROW@18:11")
    report = "west@" + ";".join(
        f"{key}:{unit['hp']}:{0 if key == '1-3' else unit['hp']}:{int(unit['tp'])}:"
        f"{int(unit['tp']) - 2 * (key == '2-2')}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items()) + "@ice"
    reject(2, "native_result", report + "@AT:1-2")
    turn_revision = room.native_ct_revision
    pre_ct = ";".join([ct_word] * (len(room.units) - 1))
    for suffix, expected_preview in (("@AT:1-3", ()), ("@PC:" + ct_word, room.native_preview),
                                     ("@PC:x;" + pre_ct.split(";", 1)[1], room.native_preview)):
        replay = deepcopy(room)
        replay.command(1, dict(revision=replay.revision, action="native_result", target=report + suffix))
        assert replay.units["1-3"]["hp"] == 0 and replay.frozen == {"18:11"}
        assert replay.winner is None and not replay.native_pending and not replay.pre_turn_ct
        assert replay.native_preview == expected_preview
    command(1, "native_result", report + "@AT:1-2@PC:" + pre_ct)
    pre_revision = room.pre_turn_ct_revision
    assert f"|PC:{turn_revision}:{pre_revision}:{pre_ct}" in state_line("abcdefabcdef", room.view(2), 0, 0)
    assert not room.native_ct and room.view(2)["pre_turn_ct"] == pre_ct
    assert room.native_preview == ("1-2",)
    assert room.turn_preview() == []
    handoff = "1-2@" + ";".join(
        f"{key}:{unit['hp']}:{int(unit['tp'])}:{unit['cell']}:{unit['facing']}"
        for key, unit in room.units.items() if unit["hp"] > 0)
    command(1, "engine_next", handoff)
    assert room.turn_preview() == ["1-2"]
    assert not room.view(2)["native_ct"]
    assert not room.view(2)["pre_turn_ct"]
    print("Native preview authority, invalid samples, duplicate units and wire snapshot verified.")


def verify_elemental_dispel(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())

    def durations(*effects):
        slots = list("0" * len(BUFF_IDS))
        for effect in effects:
            slots[BUFF_IDS.index("BATTLE_BUFFEFFECT_" + effect)] = "3"
        return "".join(slots)

    penalties = ("DB_MOV_DOWN_II", "DB_DEF_DOWN_II_S")
    mixed = durations("B_DEF_UP_III_S", "B_MDF_UP_III_S", "B_SPD_UP_II_S", *penalties)

    for hero, skill, cost, terrain, radius in (
        ("p004", "BATTLE_ABILITY_FLAME_CHAIN", 2, "fire_point", 0),
        ("p010", "BATTLE_ABILITY_ICE_SPECIAL", 4, "ice_area", 2),
    ):
        move = rules["units"][hero]["combat"]["native_moves"][skill]
        assert (move["tp"], move["terrain"], move["radius"], move["buff_sync"]) == (cost, terrain, radius, True)
        for seat in (1, 2):
            setup = json.loads((folder / "demo-stat-conditions.json").read_bytes())
            setup["teams"][seat - 1][0]["unit"] = hero
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                         ice_test=True, buff_read=True, status_bridge=True)
            actor, ally, reserve = (f"{seat}-{i}" for i in (1, 2, 3))
            hit, miss, outside = (f"{3 - seat}-{i}" for i in (1, 2, 3))
            cells = {actor: "9:8", ally: "8:11", reserve: "11:8",
                     hit: "11:11" if radius else "9:11", miss: "8:12", outside: "9:14"}

            def command(player, action, target=None):
                room.command(player, dict(revision=room.revision, action=action, target=target))

            def reject(player, action, target):
                previous = (room.revision, room.units.copy(), room.frozen.copy(),
                            room.burning.copy(), room.statuses.copy(), room.buff_durations.copy(),
                            room.native_pending)
                try:
                    command(player, action, target)
                except ValueError:
                    assert previous == (room.revision, room.units, room.frozen, room.burning,
                                        room.statuses, room.buff_durations, room.native_pending)
                    return
                raise AssertionError(f"{skill}: invalid {action} accepted")

            def snapshot(marker, rows):
                return marker + ";".join(f"{key}:{value}" for key, value in rows.items())

            def unit_rows(settled=False):
                rows = []
                for key, unit in room.units.items():
                    hp, tp = unit["hp"], int(unit["tp"])
                    fields = (hp, hp - 25 * (key == hit), tp, tp - cost * (key == actor)) if settled else (hp, tp)
                    rows.append(":".join(map(str, (key, *fields, cells[key], unit["facing"]))))
                return ";".join(rows)

            command(1, "ready")
            command(2, "ready")
            before = dict.fromkeys(room.units, mixed)
            if not radius:
                before[hit] = durations("B_DEF_UP_III_S", "DB_DEF_DOWN_II_S")
            status_rows = dict.fromkeys(room.units, "-")
            status_rows[hit] = "P3P0" + actor.replace("-", "")
            status = snapshot("@S:X;", status_rows)
            command(1, "engine_next", f"{actor}@{unit_rows()}" + status + snapshot("@V:", before))
            room.units[actor]["tp"] = 5
            selection = f"{skill}@9:11"
            room.buff_read = False
            reject(seat, "native_begin", selection)
            room.buff_read = True
            command(seat, "native_begin", selection)
            assert set(room.native_pending[2]) == ({hit, miss} if radius else {hit})
            expected = before | {
                hit: durations(*penalties) if radius else durations("B_DEF_UP_III_S", *penalties)
            }
            report = "south@" + unit_rows(settled=True)
            tiles = "8:11;8:12;11:11" if radius else "9:11"
            reject(1, "native_result", report + f"@{tiles}" + status)
            reject(1, "native_result", report + f"@{tiles}" + status + snapshot("@V:", {hit: expected[hit]}))
            reject(1, "native_result", report + "@8:13" + status + snapshot("@V:", expected))
            complete = report + f"@{tiles}" + status + snapshot("@V:", expected)
            reject(2, "native_result", complete)
            old_hp = room.units[hit]["hp"]
            command(1, "native_result", complete)
            assert room.units[actor]["tp"] == 5 - cost and room.units[hit]["hp"] == old_hp - 25
            assert room.buff_durations == expected and room.statuses[hit]["P"] == (3, actor, "0", "P")
            assert room.buff_durations[ally] == room.buff_durations[outside] == room.buff_durations[miss] == mixed
            expected_tiles = sorted(tiles.split(";"))
            view = room.view(3 - seat)
            assert view["frozen"] == (expected_tiles if radius else [])
            assert view["burning"] == ([] if radius else expected_tiles)
            guest = state_line("abcdefabcdef", view, 0, 0)
            assert all(f"{key}:{value}" in guest for key, value in expected.items())
    print("Blazing Chains and Glacial Moon: both seats, compound receipts, area, selective dispel, and atomic rejection.")


if __name__ == "__main__":
    verify_buff_catalog()
    verify(Path(sys.argv[1]))
    verify_native_preview(Path(sys.argv[1]))
    verify_elemental_dispel(Path(sys.argv[1]))
