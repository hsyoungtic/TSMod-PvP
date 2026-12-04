"""Exercise field object receipts with the room, file bridge and Lua adapter contract."""

from io import StringIO
import json
from pathlib import Path
import subprocess
import sys

MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path.insert(0, str(MOD))
from steam_game import read_order, state_line
from field_objects import encode_objects, read_objects
from buff_schema import BUFF_IDS
from match_rules import MAX_TEAM_UNITS
from sync_match import Match


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((ROOT / "docs/test-fixtures/demo-host-actions.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, field_objects=True)

    def command(seat, action, target=None):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    def reject(seat, action, target):
        before = room.revision, room.field_objects, room.units.copy()
        try:
            command(seat, action, target)
        except ValueError:
            assert before == (room.revision, room.field_objects, room.units)
        else:
            raise AssertionError(f"Accepted invalid {action}: {target}")

    command(1, "ready")
    command(2, "ready")
    occupied = {unit["cell"] for unit in room.units.values()}
    cell = next(cell for cell in ("9:8", "9:9", "10:7") if cell in room.board and cell not in occupied)
    trap_cell = next(cell for cell in ("10:8", "10:9", "11:8") if cell in room.board and cell not in occupied)
    wall = f"W1:wall:UNIT_MASTER_OBJ_ICE_ROCK:1-1:{cell}:0:50:2"
    trap = f"T1:trap:BATTLE_TRAP_SPRING:2-1:{trap_cell}:7:0:0"
    reject(1, "engine_next", "2-1")
    reject(1, "engine_next", "2-1@OBJ:")
    reject(2, "engine_next", f"2-1@OBJ:{wall};{trap}")
    reject(1, "engine_next", f"2-1@OBJ:{wall};{wall}")
    reject(1, "engine_next", f"2-1@OBJ:{wall};{trap.replace(trap_cell, cell)}")
    reject(1, "engine_next", f"2-1@OBJ:{wall.replace('1-1', '1-3')}")
    reject(1, "engine_next", f"2-1@OBJ:{wall.replace(cell, room.units['2-1']['cell'])}")
    command(1, "engine_next", f"2-1@OBJ:{wall};{trap}")
    view = room.view(2)
    assert cell not in room.reachable() and trap_cell in room.reachable()
    assert view["field_objects"]["T1"][4:7] == (7, 0, 0)
    assert "W1" not in room.units and len(view["turn_preview"]) > 0
    frame = state_line("0123456789ab", view, 0, 0)
    assert frame.endswith(f"|_|_|{trap};{wall}\n")
    file_order = f"0123456789ab 1 {room.revision} engine_next 2-1@OBJ:{wall};{trap}\n"
    assert read_order(StringIO(file_order))[5].endswith(trap)

    room.units["1-1"]["cell"] = "9:11"
    room.units["2-1"]["cell"] = "10:11"
    command(2, "native_begin", "BATTLE_ABILITY_TWO_STAGE_THRUST@9:11")
    units = ";".join(f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
                     for key, u in room.units.items())
    receipt = "west@" + units
    reject(2, "native_result", f"{receipt}@OBJ:-")
    reject(1, "native_result", receipt)
    command(1, "native_result", f"{receipt}@OBJ:{wall.replace(':50:2', ':25:1')}")
    assert room.field_objects["W1"][5:7] == (25, 1) and "T1" not in room.field_objects
    command(2, "wait")
    units = ";".join(f"{key}:{u['hp']}:{int(u['tp'])}:{u['cell']}:{u['facing']}" for key, u in room.units.items())
    assert cell not in room.reachable()
    command(1, "engine_next", "2-1@" + units + "@OBJ:-")
    assert not room.field_walls() and not room.field_objects
    assert cell in room.reachable()
    assert state_line("0123456789ab", room.view(2), 0, 0).endswith("|_|_|-\n")
    print("Room and file bridge verified field object admission, updates and explicit removal.")
    return frame, cell, trap_cell


def verify_ice_wall(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((ROOT / "docs/test-fixtures/demo-ice-wall.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, terrain_bridge=True, field_objects=True)

    def command(seat, action, target=None):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    command(1, "ready")
    command(2, "ready")
    command(1, "engine_next", "1-1@OBJ:-")
    room.units["1-1"].update(cell="9:14", tp=3)
    command(1, "native_begin", "BATTLE_ABILITY_ICE_WALL@9:12")
    cells = ["8:12", "9:12", "10:12"]
    walls = ";".join(f"W{i}:wall:UNIT_MASTER_OBJ_ICE_ROCK:1-1:{cell}:0:50:0"
                     for i, cell in enumerate(cells, 1))
    units = ";".join(f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp']) - (2 if key == '1-1' else 0)}"
                     f":{u['cell']}:{u['facing']}" for key, u in room.units.items())
    receipt = f"north@{units}@{';'.join(cells)}@OBJ:"
    for invalid in ("-", walls.replace("1-1:8:12", "2-1:8:12")):
        try:
            command(1, "native_result", receipt + invalid)
        except ValueError:
            assert not room.field_objects
        else:
            raise AssertionError("Accepted invalid ice wall creation")
    command(1, "native_result", receipt + walls)
    assert room.field_walls() == room.frozen == set(cells) and room.units["1-1"]["tp"] == 1
    assert state_line("0123456789ab", room.view(2), 0, 0).endswith(f"|_|_|{walls}\n")
    print("Ice Wall native skill settled three blocking wall segments and matching ice into the guest snapshot.")


def verify_extended_objects(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((ROOT / "docs/test-fixtures/demo-host-actions.json").read_bytes())
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, field_objects=True)
    room.active = "1-1"
    origin = room.units[room.active]["cell"]
    occupied = {unit["cell"] for unit in room.units.values()}
    cells = [cell for cell in room.simulation_board if cell not in occupied][:3]
    landing, turret, decoy = cells
    report = (f"D1:decoy:UNIT_MASTER_CH_P100:1-1:{decoy}:0:309:0;"
              f"L1:ladder:BATTLE_LADDER:1-1:{origin}:0:0:0:{landing};"
              f"U1:turret:UNIT_MASTER_OBJ_TURRET:2-1:{turret}:0:511:0")
    room.field_objects = read_objects(report, room.units, room.board)
    assert encode_objects(room.field_objects) == report
    assert room.blocking_field_cells() == {turret, decoy}
    room.stats[room.active]["move"] = 2
    room.simulation_board = {origin: 0, landing: 100, turret: 0, decoy: 0}
    assert room.reachable() == {landing}
    room.stats[room.active]["move"] = 1
    assert not room.reachable()
    for invalid in (report.replace(f":0:{landing};", f":0:{origin};"),
                    report.replace(":511:0", ":0:0"),
                    report.replace(f":{decoy}:", f":{origin}:"),
                    report.replace("BATTLE_LADDER:", "BATTLE_LADDER_3:")):
        try:
            read_objects(invalid, room.units, room.board)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Accepted invalid field object snapshot: {invalid}")
    print("Extended field objects preserve ladder endpoints and block movement through turret and decoy cells.")


def verify_decoy_commands(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    fixture = ROOT / "docs/test-fixtures/demo-host-actions.json"
    for seat in (1, 2):
        setup = json.loads(fixture.read_bytes())
        setup["teams"][seat - 1][0]["unit"] = "p027"
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, field_objects=True)
        actor, enemy = f"{seat}-1", f"{3 - seat}-1"
        origin, first, second = "9:12", "8:12", "10:12"
        room.units[actor].update(cell=origin, tp=5)
        room.units[enemy].update(cell="9:11", tp=5)

        def command(sender, action, target=None):
            room.command(sender, dict(action=action, target=target, revision=room.revision))

        def reject(sender, action, target):
            before = room.revision, room.units.copy(), room.field_objects
            try:
                command(sender, action, target)
            except ValueError:
                assert before == (room.revision, room.units, room.field_objects)
            else:
                raise AssertionError(f"Accepted invalid {action}: {target}")

        def row(key, cell, hp=309):
            return f"{key}:decoy:UNIT_MASTER_CH_P100:{actor}:{cell}:0:{hp}:0"

        def receipt(caster, cost, objects, destination=None):
            units = ";".join(
                f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp']) - (cost if key == caster else 0)}"
                f":{destination if key == caster and destination else u['cell']}:{u['facing']}"
                for key, u in room.units.items()
            )
            return f"north@{units}@OBJ:{objects}"

        command(1, "ready")
        command(2, "ready")
        command(1, "engine_next", f"{actor}@OBJ:-")
        for order in ("BATTLE_ABILITY_DECOY@9:11", f"BATTLE_ABILITY_SWAP_DECOY@{first}"):
            command(seat, "native_begin", order)
            command(1, "native_reject")
            assert not room.field_objects and room.actions_left == 1
        command(seat, "native_begin", f"BATTLE_ABILITY_DECOY@{first}")
        reject(1, "native_result", receipt(actor, 3, row("D1", second)))
        reject(1, "native_result", receipt(actor, 2, row("D1", first)))
        command(1, "native_result", receipt(actor, 3, row("D1", first)))
        assert room.field_objects["D1"].cell == first and first not in room.reachable()

        room.begin_turn(actor, native_tp=True)
        room.units[actor]["tp"] = 5
        command(seat, "native_begin", f"BATTLE_ABILITY_DECOY@{second}")
        reject(1, "native_result", receipt(actor, 3, row("D1", second)))
        command(1, "native_result", receipt(actor, 3, row("D2", second)))
        room.begin_turn(actor, native_tp=True)
        command(seat, "native_begin", f"BATTLE_ABILITY_SWAP_DECOY@{second}")
        reject(1, "native_result", receipt(actor, 2, row("D2", origin)))
        command(1, "native_result", receipt(actor, 2, row("D2", origin), second))
        assert room.units[actor]["cell"] == second and room.field_objects["D2"].cell == origin

        room.begin_turn(enemy, native_tp=True)
        command(3 - seat, "native_begin", f"basic@{origin}")
        command(1, "native_result", receipt(enemy, 0, "-"))
        assert not room.field_objects
    print("Both seats verified decoy spawn, replacement, position exchange, and enemy target admission.")


def verify_field_moves(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((ROOT / "docs/test-fixtures/demo-host-actions.json").read_bytes())
    trap = "T1:trap:BATTLE_TRAP_DAMAGE:1-1:9:10:0:0:0"
    order = read_order(StringIO("123456789abc 1 4 move_cast 9:9@basic@8:9\n"))
    assert order and order.group(4, 5) == ("move_cast", "9:9@basic@8:9")
    for seat in (1, 2):
        for outcome in ("arrived", "wait", "trap", "cast", "cast_below_tp", "cast_trap", "cast_interrupt", "cast_invalid"):
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, field_objects=True)
            actor = f"{seat}-1"
            foe = f"{3 - seat}-1"
            room.units[actor].update(cell="9:11")
            room.units[foe].update(cell="8:9")

            def command(sender, action, target=None):
                room.command(sender, dict(action=action, target=target, revision=room.revision))

            def reject(sender, action, target=None):
                before = room.revision, room.native_pending, room.units.copy(), room.field_objects
                try:
                    command(sender, action, target)
                except ValueError:
                    assert before == (room.revision, room.native_pending, room.units, room.field_objects)
                else:
                    raise AssertionError(f"Accepted invalid native move {action}: {target}")

            command(1, "ready")
            command(2, "ready")
            command(1, "engine_next", f"{actor}@OBJ:{trap}")
            compound = outcome.startswith("cast")
            skill = "unsupported" if outcome == "cast_invalid" else "basic"
            if outcome == "cast_below_tp":
                skill = "BATTLE_ABILITY_ASSAULT" if seat == 1 else "BATTLE_ABILITY_TWO_STAGE_THRUST"
                room.units[actor]["tp"] = 0
                assert room.stats[actor]["native_moves"][skill]["tp"] > 0
            action = "move_cast" if compound else "move_wait" if outcome == "wait" else "move"
            target = f"9:9@{skill}@8:9" if compound else "9:9@west" if outcome == "wait" else "9:9"
            reject(seat, "move_cast", "9:9@basic")
            command(seat, action, target)
            assert room.units[actor]["cell"] == "9:11" and not room.moved
            reject(2, "native_reject")
            command(1, "native_reject")
            assert room.native_pending is None and room.remote_order is None and not room.moved
            command(seat, action, target)

            def receipt(cell, facing, result):
                rows = ";".join(
                    f"{key}:{unit['hp']}:{unit['hp'] - (15 if key == actor and result == 'trap' else 0)}"
                    f":{int(unit['tp'])}:{int(unit['tp'])}:{cell if key == actor else unit['cell']}"
                    f":{facing if key == actor else unit['facing']}"
                    for key, unit in room.units.items()
                )
                objects = "-" if result == "trap" else trap
                return f"none@{rows}@OBJ:{objects}@MV:{result}"

            reject(2, "native_result", receipt("9:9", "west", "arrived"))
            reject(1, "native_result", receipt("9:10", "west", "arrived"))
            if outcome == "wait":
                reject(1, "native_result", receipt("9:9", "east", "arrived"))
            hp = room.units[actor]["hp"]
            if outcome in {"trap", "cast_trap"}:
                command(1, "native_result", receipt("9:10", "east", "trap"))
                assert room.units[actor]["cell"] == "9:10" and room.units[actor]["hp"] == hp - 15
                assert room.schedule == 3 and not room.field_objects and room.actions_left == 0
            elif outcome == "cast_interrupt":
                command(1, "native_result", receipt("9:10", "east", "interrupt"))
                assert room.units[actor]["cell"] == "9:10" and room.schedule is not None
            else:
                actions = room.actions_left
                command(1, "native_result", receipt("9:9", "west", "arrived"))
                assert room.units[actor]["cell"] == "9:9" and room.units[actor]["hp"] == hp
                assert room.moved and room.actions_left == actions
                assert room.schedule == (1 if outcome == "wait" else None)
            if outcome in {"cast", "cast_below_tp"}:
                assert room.native_pending[:2] == (seat, actor)
                assert room.remote_order == {"skill": skill, "cell": "8:9"}
                assert room.move_origin is None
                reject(seat, "undo_move")
                command(1, "native_reject")
                assert room.moved and room.units[actor]["cell"] == "9:9"
            assert room.remote_order is None and room.native_pending is None
    print("Both seats verified native move leases, retries, standby, and move-and-cast cutoffs.")


def verify_managed_casts(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    for seat in (1, 2):
        for fighter, skill, kind, template, direction in (
            ("p020", "LADDER", "ladder", "BATTLE_LADDER", None),
            ("p020", "LADDER_2", "ladder", "BATTLE_LADDER_2", None),
            ("p009", "BOOBY_TRAP", "trap", "BATTLE_TRAP_DAMAGE", None),
            ("p020", "SPRINGBOARD", "trap", "BATTLE_TRAP_SPRING", 7),
            ("p020", "TURRET", "turret", "UNIT_MASTER_OBJ_TURRET", None),
        ):
            setup = json.loads((ROOT / "docs/test-fixtures/demo-field-interfaces-hall.json").read_bytes())
            setup["teams"][2 - seat][0]["unit"] = "sword"
            setup["teams"][seat - 1][0]["unit"] = fighter
            actor, origin, cell = f"{seat}-1", "9:11", "9:12"
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                         field_objects=True, field_bridges=True)

            def command(sender, action, target=None):
                room.command(sender, dict(action=action, target=target, revision=room.revision))

            def reject(sender, action, target):
                revision = room.revision
                try:
                    command(sender, action, target)
                except ValueError:
                    assert room.revision == revision and not room.field_objects
                else:
                    raise AssertionError(f"Accepted invalid {action}: {target}")

            command(1, "ready")
            command(2, "ready")
            command(1, "engine_next", f"{actor}@OBJ:-")
            room.units[actor].update(cell=origin, tp=5)
            key = "BATTLE_ABILITY_" + skill
            order = f"{key}@{cell}"
            if direction is not None:
                reject(seat, "native_begin", order)
                reject(seat, "native_begin", order + "@d8")
                order += f"@d{direction}"
            room.field_bridges = False
            reject(seat, "native_begin", order)
            room.field_bridges = True
            command(seat, "native_begin", order)
            if seat == 2 and direction is not None:
                assert room.remote_order["destination"] == f"d{direction}"
            cost = int(room.stats[actor]["native_moves"][key]["tp"])
            rows = ";".join(
                f"{key}:{unit['hp']}:{unit['hp']}:{int(unit['tp'])}:{int(unit['tp']) - (cost if key == actor else 0)}"
                f":{unit['cell']}:{unit['facing']}"
                for key, unit in room.units.items()
            )
            object_cell = origin if kind == "ladder" else cell
            endpoint = f":{cell}" if kind == "ladder" else ""
            hp = 511 if kind == "turret" else 0
            suffix = ":y22500" if kind == "turret" else endpoint
            receipt = f"north@{rows}@OBJ:F1:{kind}:{template}:{actor}:{object_cell}:{direction or 0}:{hp}:0{suffix}"
            reject(2, "native_result", receipt)
            reject(1, "native_result", receipt.split("@OBJ:")[0] + "@OBJ:-")
            reject(1, "native_result", receipt.replace(f":{actor}:{object_cell}:", f":{3-seat}-1:{object_cell}:"))
            if direction is not None:
                reject(1, "native_result", receipt.replace(":7:0:0", ":6:0:0"))
            if kind == "turret":
                reject(1, "native_result", receipt.replace(":y22500", ":y36001"))
            command(1, "native_result", receipt)
            assert room.field_objects["F1"].template == template and room.units[actor]["tp"] == 5 - cost
            assert encode_objects(room.field_objects) == receipt.split("@OBJ:")[1]
    print("Both seats verified placement, TP and native receipts for ladders, traps and turrets.")


def verify_capacity(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = dict(version=rules["version"], map="hall", teams=[
        [dict(unit="sword", cell=cell, facing="north") for cell in zone[:MAX_TEAM_UNITS]]
        for zone in rules["maps"]["hall"]
    ])
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, status_bridge=True, buff_read=True, field_objects=True)
    assert len(room.units) == 2 * MAX_TEAM_UNITS
    room.units["1-1"]["cell"] = "9:11"
    room.units["2-1"]["cell"] = "9:10"
    free = sorted(room.board.keys() - {unit["cell"] for unit in room.units.values()})
    objects = [f"T{index}:trap:BATTLE_TRAP_SPRING:1-1:{cell}:7:0:0"
               for index, cell in enumerate(free[:33], start=1)]
    assert len(objects) == 33
    overflow = ";".join(objects)
    full = ";".join(objects[:32])
    effects = "@S:X;" + ";".join(f"{key}:P3P011-I2I011" for key in room.units)
    effects += "@V:" + ";".join(f"{key}:" + "0" * len(BUFF_IDS) for key in room.units)
    ct = ";".join(["42c800004120000000000000"] * len(room.units))

    def command(seat, action, target=None):
        room.command(seat, dict(action=action, target=target, revision=room.revision))

    def receipt(action, target):
        wire = f"0123456789ab 1 {room.revision} {action} {target}\n"
        assert read_order(StringIO(wire))[5] == target
        command(1, action, target)

    def handoff():
        return "1-1@" + ";".join(f"{key}:{u['hp']}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
                                 for key, u in room.units.items()) + effects + "@OBJ:"

    command(1, "ready")
    command(2, "ready")
    prefix = handoff()
    revision = room.revision
    try:
        receipt("engine_next", prefix + overflow)
    except ValueError as error:
        assert str(error) == "原版场地单位数量超限"
    else:
        raise AssertionError("Accepted a 33-object handoff")
    assert room.revision == revision and not room.field_objects
    receipt("engine_next", prefix + full + "@CT:" + ct)
    assert len(room.field_objects) == 32

    command(1, "native_begin", "basic@9:10")
    rows = ";".join(f"{key}:{u['hp']}:{u['hp']}:{int(u['tp'])}:{int(u['tp'])}:{u['cell']}:{u['facing']}"
                    for key, u in room.units.items())
    receipt("native_result", "north@" + rows + effects + "@OBJ:" + full + "@PC:" + ct)
    assert len(room.field_objects) == 32 and "T32" in room.field_objects
    command(1, "wait")
    receipt("engine_next", handoff() + full + "@CT:" + ct)
    return state_line("0123456789ab", room.view(2), 0, 0), room.units, free[:33], overflow


def verify_lua(frame, cell, trap_cell, capacity):
    bridge = (MOD / "src/field_objects.lua").read_text(encoding="utf-8")
    steam = (MOD / "src/steam_match.lua").read_text(encoding="utf-8")
    setup = f"""
local setup = {{steam="0123456789ab", seat=2, map={{battlefield={{["{cell}"]=true, ["{trap_cell}"]=true}}}}}}
TSModTitlePvPActive = true
local nativeBuffIds = {{}}
local steamActors = {{["1-1"]={{}}, ["2-1"]={{}}}}
"""
    checks = r"""
local snapshot
for index=1, 90 do
  local name, value = debug.getupvalue(OnActiveUnitPlayer, index)
  if name == "snapshot" then snapshot = value; break end
end
assert(snapshot)
io.open = function()
  return {read=function() return frame end, close=function() end}
end
local desired = assert(snapshot()).fieldObjects
assert(desired.W1.hp == 50 and desired.T1.facing == 7)
assert(not fieldObjects.decode("", setup.map.battlefield))
assert(not fieldObjects.decode("-;", setup.map.battlefield))
local smallActors, smallBoard = steamActors, setup.map.battlefield
steamActors, setup.map.battlefield = fullActors, fullBoard
for index = 1, fullBuffCount do nativeBuffIds[index] = index end
io.open = function()
  return {read=function(_, size) return fullFrame:sub(1, size) end, close=function() end}
end
local full = assert(snapshot())
assert(full.fieldObjects.T32 and full.units["1-9"] and full.units["2-9"] and full.chargeWords)
local count = 0
for _ in pairs(full.fieldObjects) do count = count + 1 end
assert(count == 32 and not fieldObjects.decode(overflow, fullBoard))
steamActors, setup.map.battlefield = smallActors, smallBoard
io.open = function()
  return {read=function() return frame end, close=function() end}
end
print("Room and Lua accept 32 objects with both teams full and reject a 33rd object.")
local current, operation = {}, nil
local adapter = {
  read=function() return current end,
  create=function(id, object) current[id] = object; operation = "create" end,
  update=function(id, object) current[id] = object; operation = "update" end,
  remove=function(id) current[id] = nil; operation = "remove" end,
}
assert(not fieldObjects.align(nil, desired))
assert(fieldObjects.align(adapter, desired, true) and operation == nil)
assert(not fieldObjects.align(adapter, desired) and operation == "create")
assert(fieldObjects.align(adapter, desired))
local receipt = assert(fieldObjects.receipt(adapter, setup.map.battlefield))
assert(receipt == "@OBJ:" .. frame:match("([^|]+)\n$"))
local updated = assert(fieldObjects.decode(receipt:sub(6):gsub(":50:2$", ":25:1"), setup.map.battlefield))
assert(fieldObjects.align(adapter, updated, true) and operation == "create" and current.W1.hp == 50)
assert(not fieldObjects.align(adapter, updated) and operation == "update")
assert(fieldObjects.align(adapter, updated))
assert(not fieldObjects.align(adapter, {}) and operation == "remove")
assert(fieldObjects.align(adapter, {}))
assert(fieldObjects.receipt(adapter, setup.map.battlefield) == "@OBJ:-")
current = nil
assert(not fieldObjects.align(adapter, {}))
assert(not fieldObjects.receipt(adapter, setup.map.battlefield))
GetMapGimmickNameListAll = function() return {"IceWall", "GHOST_TRAP"} end
GetUnitGopId = function(name) assert(name == "IceWall"); return "UNIT_MASTER_OBJ_ICE_ROCK" end
GetUnitStatus = function() return {Hp=50} end
GetActorMapGridLocation = function() return {X=8, Y=9} end
GetActorDirectionOnMap = function() return 0 end
local observed = assert(fieldObjects.observeGimmicks())
assert(observed.IceWall == "UNIT_MASTER_OBJ_ICE_ROCK 8:9 facing=0 hp=50" and not observed.GHOST_TRAP)
print("Lua parsed the production snapshot, required readback and excluded trap previews.")

local native, gridName, registered, spawnCount = nil, nil, false, 0
local function name() return "TSMOD_WALL_W1" end
function GetMapGimmickNameListAll() return registered and {name()} or {} end
function IsValidActor(id) return id == name() and native ~= nil end
function GetActorNameOnMapGrid(x, y) return gridName end
function GetActorMapGridLocation(id)
  assert(id == name())
  return {X=native.x, Y=native.y}
end
function GetActorDirectionOnMap(id) return native.facing end
function GetUnitStatus(id) return native and {Hp=native.hp} end
function SpawnUnit(id, template, param, x, y, facing)
  assert(id == name() and template == "UNIT_MASTER_OBJ_ICE_ROCK" and param == "BATTLE_UNITPARAM_OBJECT_ICE_ROCK")
  spawnCount = spawnCount + 1
  native = {x=x, y=y, facing=facing, hp=50}
end
function AddHP(id, delta) assert(id == name()); native.hp = native.hp + delta end
function DestroyActor(id) assert(id == name()); native = nil end

local mirror = fieldObjects.wallMirror()
local wall = desired.W1
wall.turns = 0
local mirrorState = {W1=wall}
gridName = "OTHER_UNIT"
assert(not fieldObjects.align(mirror, mirrorState) and spawnCount == 0)
gridName = nil
assert(not fieldObjects.align(mirror, mirrorState) and spawnCount == 1)
assert(not fieldObjects.align(mirror, mirrorState) and spawnCount == 1)
registered = true
assert(not fieldObjects.align(mirror, mirrorState))
gridName = name()
assert(fieldObjects.align(mirror, mirrorState))
local damaged = {W1=updated.W1}
damaged.W1.turns = 0
assert(not fieldObjects.align(mirror, damaged) and native.hp == 25)
assert(fieldObjects.align(mirror, damaged))
assert(not fieldObjects.align(mirror, {}, true) and not native)
assert(not fieldObjects.align(mirror, {}, true))
registered = false
assert(not fieldObjects.align(mirror, {}, true))
gridName = nil
assert(fieldObjects.align(mirror, {}, true))
assert(fieldObjects.align(mirror, {}))
print("Ice wall mirror requires actor, gimmick index and grid occupancy to agree.")

local names = {"UNIT_MASTER_OBJ_ICE_ROCK", "GHOST_TRAP"}
local hp, position = 50, {X=8, Y=9}
function GetMapGimmickNameListAll() return names end
function GetUnitStatus() return {Hp=hp} end
function GetActorMapGridLocation() return position end
function GetActorDirectionOnMap() return 0 end
function GetActorNameOnMapGrid() return names[1] end
local authority = fieldObjects.wallAuthority()
assert(not authority.read())
assert(authority.read("1-1").W1.hp == 50)
hp = 25
assert(authority.read().W1.hp == 25)
hp = 0
assert(next(authority.read()) == nil)
hp, position = 50, {X=10, Y=9}
assert(authority.read("2-1").W2.source == "2-1")
print("Authority reports damage, skips defeated walls, and allocates a new ID when a native name is reused.")

local board = {["7:8"]=true, ["8:8"]=true, ["9:8"]=true, ["10:8"]=true}
local decoyRow = "D1:decoy:UNIT_MASTER_CH_P100:1-1:7:8:0:309:0"
local ladderRow = "L1:ladder:BATTLE_LADDER:2-1:9:8:0:0:0:10:8"
local turretRow = "U1:turret:UNIT_MASTER_OBJ_TURRET:2-1:8:8:2:511:0"
local extended = decoyRow .. ";" .. ladderRow .. ";" .. turretRow
local objects = assert(fieldObjects.decode(extended, board))
assert(objects.L1.endpoint == "10:8" and objects.U1.hp == 511)
assert(fieldObjects.receipt({read=function() return objects end}, board) == "@OBJ:" .. extended)
assert(not fieldObjects.decode(decoyRow .. ";" .. decoyRow:gsub("D1", "D2"):gsub("7:8", "8:8"), board))
assert(not fieldObjects.decode(ladderRow:gsub("10:8", "9:8"), board))
assert(not fieldObjects.alignByKind({wall=adapter}, objects, true))

local decoyName, decoyActor, queued, indexed = "UNIT_MASTER_CH_P100", nil, nil, false
local levelCalls, spawnCalls = 0, 0
ETeamIdTEAM_A, ETeamIdTEAM_B = 0, 1
function GetUnitNameListAll() return {} end
function GetUnitNameListAllIncludeDecoyAndTurret() return indexed and {decoyName} or {} end
function IsValidActor(name) return name == decoyName and decoyActor ~= nil end
function IsBattleUnitDead() return false end
function GetUnitGopId(name) return name end
function GetActorNameOnMapGrid(x, y)
  if decoyActor and x == decoyActor.X and y == decoyActor.Y then return decoyName end
end
function GetActorMapGridLocation() return {X=decoyActor.X, Y=decoyActor.Y} end
function GetActorDirectionOnMap() return decoyActor.facing end
function GetUnitStatus() return {Hp=decoyActor.hp} end
function GetTeamId() return decoyActor.team end
function LevelUpToTargetLevel(name, level)
  assert(name == decoyName and level == 50)
  decoyActor.hp = 309
  levelCalls = levelCalls + 1
end
function ChangeUnitFriendlyType(name, friendly)
  assert(name == decoyName and not friendly)
  decoyActor.team = ETeamIdTEAM_B
end
function SpawnUnit(name, template, param, x, y, facing)
  assert(name == decoyName and template == decoyName and param == "BATTLE_UNITPARAM_CH_P100")
  queued = {X=x, Y=y, facing=facing, hp=1, team=ETeamIdTEAM_A}
  spawnCalls = spawnCalls + 1
end
function SetActorMapGridLocation(name, pos, facing)
  assert(name == decoyName)
  decoyActor.X, decoyActor.Y, decoyActor.facing = pos.X, pos.Y, facing
end
function AddHP(name, delta) assert(name == decoyName); decoyActor.hp = decoyActor.hp + delta end
function DestroyActor(name) assert(name == decoyName); decoyActor = nil end
local mirrors = {decoy = fieldObjects.decoyMirror(function(source)
  assert(source == "1-1")
  return 50, ETeamIdTEAM_B
end)}
local decoyOnly = assert(fieldObjects.decode(decoyRow, board))
local reader = fieldObjects.combine(mirrors)
assert(fieldObjects.alignByKind(mirrors, decoyOnly, true))
assert(not fieldObjects.alignByKind(mirrors, decoyOnly) and spawnCalls == 1)
assert(not fieldObjects.alignByKind(mirrors, decoyOnly) and spawnCalls == 1 and not reader.read())
decoyActor, queued = queued, nil
assert(not fieldObjects.alignByKind(mirrors, decoyOnly) and levelCalls == 0)
indexed = true
assert(fieldObjects.alignByKind(mirrors, decoyOnly) and levelCalls == 1)
assert(fieldObjects.receipt(reader, board) == "@OBJ:" .. decoyRow)
local moved = assert(fieldObjects.decode(decoyRow:gsub("7:8:0:309", "8:8:2:222"), board))
assert(fieldObjects.alignByKind(mirrors, moved, true) and decoyActor.X == 7)
assert(not fieldObjects.alignByKind(mirrors, moved) and decoyActor.X == 8)
assert(not fieldObjects.alignByKind(mirrors, moved) and decoyActor.hp == 222)
assert(fieldObjects.alignByKind(mirrors, moved) and levelCalls == 1)
assert(not fieldObjects.alignByKind(mirrors, {}, true) and not decoyActor)
assert(not fieldObjects.alignByKind(mirrors, {}, true))
indexed = false
assert(fieldObjects.alignByKind(mirrors, {}, true) and fieldObjects.receipt(reader, board) == "@OBJ:-")
print("Lua split adapters by kind and verified decoy create, team, relocation, damage and removal.")

"""
    full_frame, full_units, full_cells, overflow = capacity
    frame_lua = (
        f"local frame = {json.dumps(frame)}\n"
        f"local fullFrame = {json.dumps(full_frame)}\n"
        f"local overflow = {json.dumps(overflow)}\n"
        f"local fullBuffCount = {len(BUFF_IDS)}\n"
        + "local fullActors = {" + ", ".join(f'["{key}"]={{}}' for key in full_units) + "}\n"
        + "local fullBoard = {" + ", ".join(f'["{cell}"]=true' for cell in full_cells) + "}\n"
    )
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"], check=True,
                   input=(frame_lua + setup + bridge + steam + checks).encode("utf-8"))


if __name__ == "__main__":
    build = Path(sys.argv[1])
    verify_lua(*verify(build), verify_capacity(build))
    verify_ice_wall(build)
    verify_extended_objects(build)
    verify_decoy_commands(build)
    verify_field_moves(build)
    verify_managed_casts(build)
