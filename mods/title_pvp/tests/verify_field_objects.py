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
    assert view["field_objects"]["T1"][4:] == (7, 0, 0)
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
    assert room.field_objects["W1"][5:] == (25, 1) and "T1" not in room.field_objects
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


def verify_lua(frame, cell, trap_cell):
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

"""
    frame_lua = "local frame = " + json.dumps(frame) + "\n"
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"], check=True,
                   input=(frame_lua + setup + bridge + steam + checks).encode("utf-8"))


if __name__ == "__main__":
    build = Path(sys.argv[1])
    verify_lua(*verify(build))
    verify_ice_wall(build)
