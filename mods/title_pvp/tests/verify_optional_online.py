"""Verify room, IPC, and Lua routing for Teleport."""

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
from steam_game import state_line
from sync_match import Match

SKILL = "BATTLE_ABILITY_TELEPORT"


def verify_room(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    setup = json.loads((folder / "demo-teleport.json").read_bytes())
    now = [100]
    room = Match(rules, setup, 60, clock=lambda: now[0], original=True, native=True,
                 host_actions=True, optional_targets=True)

    def order(seat, action, target=None):
        room.command(seat, dict(revision=room.revision, action=action, target=target))

    def reject(seat, action, target=None):
        before = room.revision, room.native_pending, json.dumps(room.units)
        try:
            order(seat, action, target)
        except ValueError:
            assert (room.revision, room.native_pending, json.dumps(room.units)) == before
        else:
            raise AssertionError(target or action)

    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    room.units["2-1"]["tp"] = 3
    now[0] += 10
    primary = "11:7"
    destination = "10:7"
    for invalid in ("", "@999:999", "@10:7@10:6"):
        reject(2, "native_begin", f"{SKILL}@{primary}{invalid}")
    for native_destination in ("99:99", "9:7"):
        order(2, "native_begin", f"{SKILL}@{primary}@{native_destination}")
        assert room.remote_order["destination"] == native_destination
        order(1, "native_reject")
    reject(1, "native_begin", f"{SKILL}@{primary}@{destination}")
    order(2, "native_begin", f"{SKILL}@{primary}@{destination}")
    assert room.view(1)["remote_order"] == dict(skill=SKILL, cell=primary, destination=destination)
    ipc = state_line("abcdefabcdef", room.view(1), 0, 0)
    assert f"|{SKILL}@{primary}@{destination}|" in ipc
    assert ipc.split("|")[0].endswith(" 1")
    reject(2, "native_reject")
    now[0] += 2
    order(1, "native_reject")
    assert room.deadline == now[0] + 50 and room.native_pending is None
    assert (room.units["2-1"]["tp"], room.actions_left, room.units["2-2"]["cell"]) == (3, 1, primary)

    order(2, "native_begin", f"{SKILL}@{primary}@{destination}")

    def report(cell):
        rows = []
        for key, unit in room.units.items():
            hp, tp = unit["hp"], int(unit["tp"])
            rows.append(f"{key}:{hp}:{hp}:{tp}:{tp - 2 if key == '2-1' else tp}:"
                        f"{cell if key == '2-2' else unit['cell']}:{unit['facing']}")
        return "south@" + ";".join(rows)

    reject(2, "native_result", report(destination))
    reject(1, "native_result", report(primary))
    order(1, "native_result", report(destination))
    assert room.units["2-2"]["cell"] == destination
    assert (room.units["2-1"]["tp"], room.actions_left) == (1, 0)
    assert room.remote_order is None
    print("Room forwards both selections, lets the host reject destinations, and verifies settlement.")

    setup["teams"][1][0]["unit"] = "p021"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    jump = "BATTLE_ABILITY_MINI_JUMP"
    room.optional_targets = False
    reject(2, "native_begin", f"{jump}@10:7")
    room.optional_targets = True
    order(2, "native_begin", f"{jump}@11:7")
    order(1, "native_reject")
    reject(2, "native_begin", f"{jump}@10:7@10:8")
    order(2, "native_begin", f"{jump}@10:7")
    assert room.remote_order == {"skill": jump, "cell": "10:7"}
    tp_before = room.units["2-1"]["tp"]

    def jump_report(cell, cost=1, damaged=(), pushed=None):
        landings = {"2-1": cell}
        if pushed is not None:
            landings["1-1"] = pushed
        rows = []
        for key, unit in room.units.items():
            hp, tp = unit["hp"], int(unit["tp"])
            rows.append(f"{key}:{hp}:{hp - (40 if key in damaged else 0)}:{tp}:"
                        f"{tp - cost if key == '2-1' else tp}:"
                        f"{landings.get(key, unit['cell'])}:{unit['facing']}")
        return "south@" + ";".join(rows)

    reject(1, "native_result", jump_report("9:7"))
    order(1, "native_result", jump_report("10:7"))
    assert (room.units["2-1"]["cell"], room.units["2-1"]["tp"]) == ("10:7", tp_before - 1)
    assert room.free_action_used and room.actions_left == 1 and not room.moved
    reject(2, "native_begin", f"{jump}@10:8")
    print("Mini Jump accepts one empty landing and preserves the remaining move and action.")

    setup["teams"][1][0]["unit"] = "p015"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    hook = "BATTLE_ABILITY_HOOK_MOVE"
    order(2, "native_begin", f"{hook}@11:7")
    order(1, "native_reject")
    order(2, "native_begin", f"{hook}@10:7")
    assert f"|{hook}@10:7|" in state_line("abcdefabcdef", room.view(1), 0, 0)
    before_tp = room.units["2-1"]["tp"]
    reject(1, "native_result", jump_report("9:7", cost=0))
    order(1, "native_result", jump_report("10:7", cost=0))
    assert (room.units["2-1"]["cell"], room.units["2-1"]["tp"]) == ("10:7", before_tp)
    assert not room.free_action_used and room.actions_left == 0 and not room.moved
    print("Hook Move verifies the single landing, consumes the action, and leaves TP and ordinary movement intact.")

    setup["teams"][1][0]["unit"] = "p021"
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)
    order(1, "ready")
    order(2, "ready")
    order(1, "engine_next", "2-1")
    high_jump = "BATTLE_ABILITY_HI_JUMP"
    room.units["1-1"]["cell"] = "9:8"
    room.units["1-2"]["cell"] = "11:8"
    room.units["2-1"]["tp"] = 5
    victims = ("1-1", "1-2")
    order(2, "native_begin", f"{high_jump}@9:8")
    order(1, "native_reject")
    order(2, "native_begin", f"{high_jump}@10:8")
    assert room.remote_order == {"skill": high_jump, "cell": "10:8"}
    reject(1, "native_result", jump_report("9:7", cost=5, damaged=victims))
    order(1, "native_result", jump_report("10:8", cost=5, damaged=victims))
    assert (room.units["2-1"]["cell"], room.units["2-1"]["tp"]) == ("10:8", 0)
    assert all(room.units[key]["hp"] == room.units[key]["max_hp"] - 40 for key in victims)
    assert room.actions_left == 0 and not room.moved
    print("High Jump reconciles one landing and damage to both adjacent enemies.")

    for hero, skill in (("p002", "RUN_THROUGH"), ("p021", "STAB_THRU")):
        setup["teams"][1][0]["unit"] = hero
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        room.units["1-1"]["cell"] = "9:9"
        room.units["2-1"]["tp"] = 3
        command = f"BATTLE_ABILITY_{skill}"
        reject(2, "native_begin", f"{command}@9:9@9:10")
        room.optional_targets = False
        reject(2, "native_begin", f"{command}@9:9")
        room.optional_targets = True
        order(2, "native_begin", f"{command}@9:9")
        assert room.remote_order == {"skill": command, "cell": "9:9"}
        reject(1, "native_result", jump_report("9:9", cost=3, damaged=("1-1",)))
        order(1, "native_result", jump_report("9:10", cost=3, damaged=("1-1",)))
        assert room.units["2-1"]["cell"] == "9:10" and room.units["2-1"]["tp"] == 0
        assert room.units["1-1"]["hp"] == room.units["1-1"]["max_hp"] - 40
        assert room.actions_left == 0 and not room.moved
        print(f"{skill}: the host resolves the final position beyond the selected target.")

    for hero, skill, cost, free, victims in (
        ("rogue", "SUPER_JUMP", 1, True, ()),
        ("p006", "VERTICAL_JUMP", 0, False, ()),
        ("p012", "MOON_JUMP", 1, True, ()),
        ("p023", "HAWK_SCREW", 1, False, ("1-1",)),
    ):
        setup["teams"][1][0]["unit"] = hero
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        room.board = {**room.board, "10:7": room.board["9:7"] + 4}
        if victims:
            room.units["1-1"]["cell"] = "10:8"
        tp_before = room.units["2-1"]["tp"]
        actions_before = room.actions_left
        command = f"BATTLE_ABILITY_{skill}"
        order(2, "native_begin", f"{command}@10:7")
        assert room.remote_order == {"skill": command, "cell": "10:7"}
        reject(1, "native_result", jump_report("9:7", cost=cost, damaged=victims))
        order(1, "native_result", jump_report("10:7", cost=cost, damaged=victims))
        assert (room.units["2-1"]["cell"], room.units["2-1"]["tp"]) == ("10:7", tp_before - cost)
        assert room.free_action_used == free and room.actions_left == actions_before - int(not free)
        assert not room.moved
        assert all(room.units[key]["hp"] == room.units[key]["max_hp"] - 40 for key in victims)
        print(f"{skill}: single landing, TP and action count verified.")

    for hero, skill in (("p008", "TACKLE"), ("p017", "PUSH")):
        for blocked in (False, True):
            setup["teams"][1][0]["unit"] = hero
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True, optional_targets=True)
            order(1, "ready")
            order(2, "ready")
            order(1, "engine_next", "2-1")
            room.units["1-1"]["cell"] = "9:8"
            if blocked:
                room.units["1-2"]["cell"] = "9:9"
            room.units["2-1"]["tp"] = 2
            command = f"BATTLE_ABILITY_{skill}"
            order(2, "native_begin", f"{command}@10:7")
            order(1, "native_reject")
            order(2, "native_begin", f"{command}@9:8")
            assert room.remote_order == {"skill": command, "cell": "9:8"}
            actor_cell, target_cell = ("9:7", "9:8") if blocked else ("9:8", "9:9")
            reject(1, "native_result", jump_report("9:8", cost=2, pushed="9:8"))
            order(1, "native_result", jump_report(actor_cell, cost=2, damaged=("1-1",), pushed=target_cell))
            assert room.units["2-1"]["cell"] == actor_cell and room.units["2-1"]["tp"] == 0
            assert room.units["1-1"]["cell"] == target_cell
            assert room.units["1-1"]["hp"] == room.units["1-1"]["max_hp"] - 40
        print(f"{skill}: simulated clear and obstructed knockback both reconcile.")

    setup["teams"][1][0]["unit"] = "p014"
    command = "BATTLE_ABILITY_THROW_AWAY"
    for blocked in (False, True):
        room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
        order(1, "ready")
        order(2, "ready")
        order(1, "engine_next", "2-1")
        room.units["1-1"]["cell"] = "9:8"
        if blocked:
            room.units["1-2"]["cell"] = "9:6"
        room.units["2-1"]["tp"] = 3
        move = room.stats["2-1"]["native_moves"][command]
        assert move["impact_move"] and move["optional_move"] == "NONE"
        reject(2, "native_begin", f"{command}@9:8")
        room.optional_targets = True
        order(2, "native_begin", f"{command}@9:8")
        assert room.remote_order == {"skill": command, "cell": "9:8"}
        cost = int(move["tp"])
        if blocked:
            reject(1, "native_result", jump_report("9:7", cost=cost, pushed="9:6"))
        landing = "9:8" if blocked else "9:6"
        order(1, "native_result", jump_report("9:7", cost=cost, damaged=("1-1",), pushed=landing))
        assert room.units["2-1"]["cell"] == "9:7" and room.units["2-1"]["tp"] == 3 - cost
        assert f"1-1,{landing}," in state_line("abcdefabcdef", room.view(2), 0, 0)
    print("Backward Toss mirrors an engine-reported landing or an obstructed throw without moving the caster.")

LUA = """
local setup = {steam = "abcdefabcdef", seat = 1, nativeAttack = true}
TSModTitlePvPActive = true
ATK_CAT_ABILITY = 1
local key = "BATTLE_ABILITY_TELEPORT"
local command = {Category = 1, AttackParam = "TELEPORT_PARAM", InfoGopId = key}
local steamActors = {["2-1"] = {nativeSkills = {
  [key] = {remote = true, commandId = key, parameter = command.AttackParam, secondary = "move"},
}}}
local cursor, primary, mode, event, fail
INPUT_MODE_ON_STAGE = 1
local inputMode
function SetActionInputMode(value) inputMode = value end
function OnStartUnitAction() assert(inputMode == INPUT_MODE_ON_STAGE) end
function SetBattleCursorMoveLock(value) assert(value == false) end
function SetUsedNotEndAction(_, used) assert(not used) end
function AttachBattleCursorToActiveUnit() end
function SetCurrentAttackCommand(_, _, category, info)
  assert(category == 1 and info == key)
end
function ChangeBattleUnitAttackMode() mode = "primary"; primary = nil end
function ChangeAttackTargetMoveMode() assert(mode == "primary"); mode = "secondary" end
function MoveBattleCursor(x, y) cursor = {X = x, Y = y} end
function GetBattleCursorMapCoordinate() return cursor end
function DecideAITarget()
  if mode == "primary" then
    primary = cursor
    event = "OPTIONAL_EFFECT_ATTACKTARGET_MOVE"
  elseif not fail then
    event = "UNIT_WORK_END"
  end
  return 99 -- the player confirmation path does not return the AI result code
end
function GetAttackTargetCoordinate() return primary end
function GetCurrentAttackCommand() return command end
function PeekMessage() local value = event; event = nil; return value end
function OnStartLastAction() assert(not fail and mode == "secondary") end
function OnCancelClick() mode = nil; cursor = nil end
function IsInBattleUnitSelectActionTargetMode() return false end
function ClearCellInfo() end
function Wait() end
function log() end
function SetCommonButtonGuideId() end
function OnStartControlBattleCursor() end
function PadClear() end
function BattleActionPanelReset() end
function OpenBattleCommandMenu() return "UNIT_ATTACK" end
function TSModPvpSelectedAttack() return command end
"""

CHECK = """
local function upvalue(fn, expected, replacement)
  for index = 1, 80 do
    local name, value = debug.getupvalue(fn, index)
    if name == expected then
      if replacement then debug.setupvalue(fn, index, replacement) end
      return value
    end
  end
  error("Missing upvalue " .. expected)
end
local state = {active="2-1", moved=false, actionsLeft=1, revision=8,
  hostActions=true, optionalTargets=true, remote=key .. "@11:7@10:7"}
local remote = upvalue(OnActiveUnitPlayer, "runRemoteAttack")
local calls = {}
upvalue(remote, "executeNativeAttack", function(s, _, _, sentKey, target)
  assert(s == state and sentKey == key and target == "11:7")
  assert(cursor.X == 10 and cursor.Y == 7 and primary.X == 11)
  calls[#calls + 1] = "execute"
end)
upvalue(remote, "send", function(_, verb, payload)
  calls[#calls + 1] = verb .. (payload and " " .. payload or "")
  return true
end)
remote(state, "Quahaug")
assert(#calls == 1 and calls[1] == "execute")
fail = true
remote(state, "Quahaug")
assert(#calls == 2 and calls[2] == "native_reject")

setup.seat = 2
local selectCommand = upvalue(upvalue(OnActiveUnitPlayer, "order"), "selectNativeCommand")
local awaitInput = upvalue(selectCommand, "awaitInput")
upvalue(selectCommand, "submitOrder", function(_, verb, payload)
  calls[#calls + 1] = verb .. " " .. payload
  return true
end)
upvalue(selectCommand, "openBattleMenus", function() end)
upvalue(selectCommand, "awaitInput", function()
  if mode == "primary" then
    local cell = cursor.X .. ":" .. cursor.Y
    DecideAITarget()
    return PeekMessage(), cell
  end
  MoveBattleCursor(10, 7)
  return fail and "UNIT_WORK_CANCEL" or "UNIT_WORK_END", "10:7"
end)
MoveBattleCursor(11, 7)
selectCommand(state, "Quahaug")
assert(#calls == 2)
fail = false
MoveBattleCursor(11, 7)
selectCommand(state, "Quahaug")
assert(#calls == 3 and calls[3] == "native_begin " .. state.remote)
print("Lua submits both guest coordinates only after confirm and executes only after both host confirmations.")

local jump = "BATTLE_ABILITY_MINI_JUMP"
key = jump
command = {Category=1, AttackParam="MINI_JUMP_PARAM", InfoGopId=jump}
steamActors["2-1"].nativeSkills[jump] = {
  remote=true, nativeMoveTarget=true, commandId=jump, parameter=command.AttackParam, continues=true,
}
state.remote = jump .. "@10:7"
function DecideAITarget()
  primary = cursor
  event = "NO_OPTIONAL_EFFECT"
  return 99
end
function OnStartLastAction() assert(mode == "primary") end
upvalue(remote, "executeNativeAttack", function(_, _, selected, sentKey, target, continues)
  assert(selected == command and sentKey == jump and target == "10:7" and continues)
  calls[#calls + 1] = "jump"
end)
state.optionalTargets = false
remote(state, "Maxwell")
assert(calls[4] == "native_reject")
state.optionalTargets = true
remote(state, "Maxwell")
assert(calls[5] == "jump")
MoveBattleCursor(10, 7)
selectCommand(state, "Maxwell")
assert(calls[6] == "native_begin " .. state.remote)
upvalue(selectCommand, "message", function() end)
upvalue(selectCommand, "awaitInput", awaitInput)
upvalue(awaitInput, "snapshot", function() return state end)
upvalue(awaitInput, "hideVanillaTurnBar", function() end)
g_GameEnd = 0
function PeekMessage()
  primary = {X=9,Y=7}
  cursor = primary
  return "NO_OPTIONAL_EFFECT"
end
MoveBattleCursor(10, 7)
selectCommand(state, "Maxwell")
assert(#calls == 6)
print("A reserved cell that snaps back to the actor is rejected when it differs from the sampled selection.")
print("Mini Jump sends and confirms one native target in optional targeting mode.")
"""


if __name__ == "__main__":
    verify_room(Path(sys.argv[1]))
    source = (MOD / "src/steam_match.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"],
                   input=(LUA + source + CHECK).encode("utf-8"), check=True)
