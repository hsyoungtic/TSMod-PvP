"""Check the production Lua weapon selection before executing a remote attack."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]

SETUP = """
local setup = {steam = "abcdefabcdef", seat = 1}
TSModTitlePvPActive = true
ATK_CAT_WEAPON, ATK_CAT_ABILITY = 0, 1
local steamActors = {["2-1"] = {name = "Roland", nativeSkills = {basic = {
  remote = true, commandId = "BATTLE_WEAPON_RANK3_P002", parameter = "BATTLE_ATTACKPARAM_WEAPON_RANK3_P002",
}}}}
local selectedParameter = steamActors["2-1"].nativeSkills.basic.parameter
local selected, coord, calls, af = nil, nil, {}, nil
local started, targetingReady = false, false
function SetActionInputMode() end
function SetBattleCursorMoveLock(value) assert(value == false) end
function OnStartUnitAction() started, targetingReady = true, false end
function AttachBattleCursorToActiveUnit() assert(started) end
function SetCurrentAttackCommand(name, command, category, info)
  assert(name == "Roland" and command == "UNIT_ATTACK")
  assert(category == ATK_CAT_WEAPON and info == "BATTLE_WEAPON_RANK3_P002")
  selected = {Category = category, InfoGopId = info, AttackParam = selectedParameter}
end
function ChangeBattleUnitAttackMode(category, info)
  assert(category == selected.Category and info == selected.InfoGopId)
end
function MoveBattleCursor(x, y) coord = {X = x, Y = y} end
function GetBattleCursorMapCoordinate() return coord end
function DecideAITarget() assert(targetingReady); return 0 end
function GetAttackTargetCoordinate() return coord end
function GetCurrentAttackCommand() return selected end
function PeekMessage() return "UNIT_WORK_END" end
function OnStartLastAction() af = true end
function OnCancelClick() end
function IsInBattleUnitSelectActionTargetMode() return false end
function ClearCellInfo() end
function Wait(seconds) if seconds == 0.4 then targetingReady = true end end
function log() end
EUnitAITypeNONE, EUnitAITypeNORMAL, EUnitAITypeANGRY = 0, 1, 2
SysInfo = {BATTLE_ACTIVE_UNIT = 1}
sys_info = {"Roland"}
function TSModPvpGetOwner(name) if name == "Roland" then return 2 end end
function GetAIType() return EUnitAITypeNONE end
local nativeAITurns, nativeDecisions = 0, 0
function GetAIAction() return {Action=2, GopID="weapon", PosX=9, PosY=11} end
function CheckAttackType() return {Type="Instant"} end
function GetDamageInfo() return {Serenoa=32} end
function GetMissDamageInfo() return {} end
function OnActiveUnitAI()
  nativeAITurns = nativeAITurns + 1
  assert(GetAIAction().GopID == "weapon")
  assert(CheckAttackType().Type == "Instant")
  assert(GetDamageInfo().Serenoa == 32 and next(GetMissDamageInfo()) == nil)
  assert(DecideAITarget() == 0)
  nativeDecisions = nativeDecisions + 1
end
CHAR_DIR_EAST = 1
function GetActorDirectionOnMap() return CHAR_DIR_EAST end
function GetActorMapGridLocation() return {X = 9, Y = 11} end
local hp = 124
function GetUnitStatus() return {Hp = hp, Tp = 3} end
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
local remote = upvalue(OnActiveUnitPlayer, "runRemoteAttack")
upvalue(remote, "executeNativeAttack", function(state, name, command, key, target, _, support, lease, _, startedAction)
  assert(name == "Roland" and key == "basic" and target == "9:11" and af)
  assert(command.AttackParam == support.parameter and state == lease and startedAction)
  calls[#calls + 1] = "execute"
end)
upvalue(remote, "send", function(_, verb) calls[#calls + 1] = verb end)
local state = {active = "2-1", remote = "basic@9:11", moved = true, actionsLeft = 1, revision = 23}
remote(state, "Roland")
assert(#calls == 1 and calls[1] == "execute")
selectedParameter = "BATTLE_ATTACKPARAM_OTHER_WEAPON"
remote(state, "Roland")
assert(#calls == 2 and calls[2] == "native_reject")
print("Remote weapon resolved to the expected native command. A mismatched engine command was rejected.")

local report = upvalue(OnActiveUnitPlayer, "reportEngineHandoff")
local endState = {units = {["2-1"] = {hp = 140, cell = "8:11"}}}
assert(report(endState, "2-1") == "2-1@2-1:124:3:9:11:east")
hp = 0
assert(report(endState, "1-1") == "1-1@2-1:0:3:8:11:none")
print("Handoff report reads the live native location and HP before the room can overwrite them.")

hp = 124
endState.buffRead, endState.statusBridge, endState.terrainBridge = true, true, true
endState.burning, endState.frozen = "8:11", "7:11"
nativeBuffIds = {"BATTLE_BUFFEFFECT_B_DEF_UP_II_M"}
function GetStatusEffectCount(query)
  return query == "@P:Roland" and 2 or 0
end
function IsBurning() return false end
function IsFreezing(x, y)
  return x == 40000 and y == 2
end
local buffDuration
function GetTeamId(query)
  assert(query == "@V:Roland:BATTLE_BUFFEFFECT_B_DEF_UP_II_M")
  return buffDuration
end
assert(report(endState, "2-1") == nil, "handoff sent a receipt without its required buff row")
buffDuration = 3
assert(report(endState, "2-1") == "2-1@2-1:124:3:9:11:east@F:8:11@R:I7:11@S:2-1:2:0:0@V:2-1:3")
print("Handoff waits for readable buffs and emits fire, terrain reactions, status and buff sections in order.")

local lease = {hostActions = true, statusBridge = true, winner = 0, revision = 38}
upvalue(GetAIType, "snapshot", function() return lease end)
local angry, charmed, terminalReports = 0, 1, 0
function GetStatusEffectCount(query)
  if query == "@Q:" then return -1 end
  if query == "@LF0:Roland" then return angry end
  if query == "@L_0:Roland" then return charmed end
  error(query)
end
upvalue(OnActiveUnitAI, "reportTerminalHandoff", function(state)
  assert(state == lease)
  terminalReports = terminalReports + 1
end)
assert(GetAIType("Roland") == EUnitAITypeNONE)
lease.schedule = 3
assert(GetAIType("Other") == EUnitAITypeNONE)
local originalAction, originalDecide = GetAIAction, DecideAITarget
local originalCheck, originalDamage, originalMiss = CheckAttackType, GetDamageInfo, GetMissDamageInfo
assert(GetAIType("Roland") == EUnitAITypeNORMAL)
OnActiveUnitAI()
assert(GetAIAction == originalAction and DecideAITarget == originalDecide and CheckAttackType == originalCheck)
assert(GetDamageInfo == originalDamage and GetMissDamageInfo == originalMiss)
angry = 2
assert(GetAIType("Roland") == EUnitAITypeANGRY)
OnActiveUnitAI()
angry, charmed = 0, 0
assert(GetAIType("Roland") == EUnitAITypeNONE)
assert(nativeAITurns == 2 and nativeDecisions == 2 and terminalReports == 2)
print("Host dispatches native forced AI only for the active registered unit during handoff.")
"""

if __name__ == "__main__":
    lua = (MOD / "src" / "steam_match.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=(SETUP + lua + CHECK).encode("utf-8"), check=True)
