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

local useFunds = upvalue(OnActiveUnitPlayer, "withBattleFunds")
local closeFunds = upvalue(useFunds, "restoreBattleFunds")
local money = 200
function GetGameMoney() return money end
function AddGameMoney(delta) money = money + delta end
local applied, receipt = useFunds(function(_, _, scope)
  assert(GetGameMoney() == 10000)
  AddGameMoney(-7500)
  local remaining = GetGameMoney()
  assert(closeFunds(scope) and GetGameMoney() == 200)
  return "result", remaining
end, {}, "Roland", 10000)
assert(applied == "result" and receipt == 2500 and money == 200)
useFunds(function() assert(GetGameMoney() == 0) end, {}, "Roland", 0)
assert(money == 200)
print("Scoped battle funds provide the casting seat's balance and restore native money after previews or settlement.")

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

local readPreview = upvalue(report, "nativeTurnPreviewReceipt")
steamActors["1-1"] = {name = "Serenoa"}
local masks = {Roland = 5, Serenoa = 10}
function GetStatusEffectCount(query)
  if query == "@AT:" then return -1 end
  return masks[query:sub(5)]
end
local alive = {["2-1"] = {hp = 124}, ["1-1"] = {hp = 124}}
assert(readPreview(alive, "2-1") == "1-1;2-1;1-1")
assert(readPreview(alive, "1-1") == "-")
alive["1-1"].hp = 0
assert(readPreview(alive, "2-1") == "2-1")
masks.Roland = -2
assert(readPreview(alive, "2-1") == "-")
print("Host preview preserves repeated units and drops a sample with an invalid active slot or unavailable cache.")

local refreshBar = upvalue(OnActiveUnitPlayer, "refreshGuestNativeBar")
local statusTurns = upvalue(report, "statusTurns")
local originalReadStatus = upvalue(statusTurns, "readStatusDuration")
function GetStatusEffectCount(query) return query == "@Q:" and -1 or 0 end
upvalue(statusTurns, "readStatusDuration", function(_, kind)
  if kind == "I" then return 2, "IMMOVABLE", "unmapped", 2, "0" end
  return 0, "-", "-", 0, "-"
end)
local previous = {I = {source = "1-1", row = "I", origin = "0"}}
local sourcePresent = true
function GetUnitStatus(name)
  if name ~= "Serenoa" or sourcePresent then return {Hp = 124, Tp = 3} end
end
function IsBattleUnitDead() return false end
function IsValidActor(name) return name ~= "Serenoa" or sourcePresent end
assert(statusTurns("Roland", true, previous) == nil, "an unexplained source mismatch must still be rejected")
sourcePresent = false
assert(statusTurns("Roland", true, previous) == "I2I000")
assert(report({units = {["1-1"] = {hp = 97, cell = "8:11"}, ["2-1"] = {hp = 124, cell = "9:11"}},
    statusBridge = true, statuses = {["2-1"] = previous}}, "0-0")
    == "0-0@1-1:0:0:8:11:none;2-1:124:3:9:11:east@S:X;2-1:I2I000")
previous.I.source = "-"
assert(statusTurns("Roland", true, previous) == "I2I000")
upvalue(statusTurns, "readStatusDuration", originalReadStatus)
sourcePresent = true
print("A defeated source leaves Immovable active and keeps an unrecognized live source strict.")
local revival = {["@Q:"] = -1, ["@L]0:Roland"] = 1, ["@L]1:Roland"] = 707,
  ["@F1:BATTLE_STATUSEFFECT_AUTO_REVIVE"] = 707, ["@Q]:Roland:Roland"] = 1,
  ["@A]1:Roland"] = 11783478}
function GetStatusEffectCount(query) return revival[query] or 0 end
assert(statusTurns("Roland", true) == "O1O021")
revival["@Q]:Roland:Roland"], revival["@Q]:Roland:Serenoa"] = 0, 1
assert(statusTurns("Roland", true) == "O1O011")
revival["@Q]:Roland:Serenoa"] = 0
assert(statusTurns("Roland", true) == nil)
print("The host reports a self-owned Miraculous Light charge with the live engine tag.")
local selectors = upvalue(originalReadStatus, "statusSlotSelectors")
local statusRowName = upvalue(originalReadStatus, "statusRowName")
local rows = upvalue(statusRowName, "statusRows")
local knownRows = upvalue(statusRowName, "knownStatusRows")
local rowCodes = upvalue(upvalue(originalReadStatus, "statusAttack"), "statusRowCodes")
local rowIndex = 32000
for kind, variants in pairs(rows) do
  for _, row in ipairs(variants) do
    rowIndex = rowIndex + 1
    local index = knownRows[row] and knownRows[row][1] or rowIndex
    local selector = selectors[kind]
    local native = {["@Q:"] = -1, ["@L" .. selector .. "0:Roland"] = 1,
      ["@L" .. selector .. "1:Roland"] = index,
      ["@F1:BATTLE_STATUSEFFECT_" .. row] = index,
      ["@A" .. selector .. "1:Roland"] = 11783478,
      ["@Q" .. selector .. ":Roland:Serenoa"] = 1, ["@" .. kind .. ":Roland"] = 1}
    function GetStatusEffectCount(query) return native[query] or 0 end
    if kind == "c" or kind == "d" then
      assert(statusTurns("Roland", true) == nil, "linked status needs its native origin")
    else
      assert(statusTurns("Roland", true) == kind .. "1" .. rowCodes[row] .. "011", row)
      native["@L" .. selector .. "1:Roland"] = -1
      assert(statusTurns("Roland", true) == nil, "unknown row must fail")
      native["@L" .. selector .. "1:Roland"] = index
      native["@A" .. selector .. "1:Roland"] = -1
      assert(statusTurns("Roland", true) == nil, "failed attack read must fail")
    end
  end
end
print("Every standalone native status row tolerates a new attack tag; missing reads and linked Cover stay strict.")
local beforeCharge, targetCharge = "42c400000000000000000000", "42c800004120000041000000"
local charge = {Roland = beforeCharge, Serenoa = targetCharge}
local writes, refreshes, open = 0, 0, false
BATTLE_STATUS_AT_BAR = "action-bar"
function GetStatusEffectCount(query)
  if query == "@CT:" then return -1 end
  if query == "@CT!" then return 0 end
  local start = ({T = 1, R = 9, D = 17})[query:sub(3, 3)]
  if query:sub(1, 2) == "@C" and start then
    return tonumber(charge[query:sub(5)]:sub(start, start + 7), 16)
  end
  local value, name = query:match("^@CW:(%x+):(%a+)$")
  if value then
    assert(value == targetCharge or value == beforeCharge)
    charge[name], writes = value, writes + 1
    return 0
  end
  return masks[query:sub(5)]
end
function IsOpen() return open end
local updating = true
function IsUpdating() return updating end
function OpenMenu() open = true end
function CloseMenu() open = false end
function ResetAtBar() refreshes = refreshes + 1 end
setup.seat = 2
alive["1-1"].hp = 124
masks.Roland, masks.Serenoa = 5, 10
local barState = {active = "2-1", ctRevision = 31, chargeWords = targetCharge .. ";" .. targetCharge, units = alive,
  turns = {"2-1", "1-1", "2-1", "1-1"}}
refreshBar(barState, "Serenoa", true)
assert(writes == 0 and refreshes == 0 and not open)
refreshBar(barState, "Roland", true)
assert(writes == 0 and refreshes == 0 and not open)
updating = false
refreshBar(barState, "Roland", true)
refreshBar(barState, "Roland", true)
assert(writes == 1 and refreshes == 1 and open and charge.Roland == targetCharge)
refreshBar(barState, "Roland", false)
assert(not open)
refreshBar(barState, "Roland", true)
assert(writes == 1 and refreshes == 2 and open)
barState.ctRevision, barState.turns = 35, {"2-1", "2-1", "1-1"}
charge.Roland = beforeCharge
refreshBar(barState, "Roland", true)
assert(writes == 3 and refreshes == 3 and not open and charge.Roland == beforeCharge)
barState.ctRevision, barState.chargeWords = 37, "x;" .. targetCharge
barState.turns = {"2-1", "1-1", "2-1", "1-1"}
local oldGetCount = GetStatusEffectCount
function GetStatusEffectCount(query)
  assert(not query:match("^@C[TRD]:Serenoa$"), "a registered charge uses its own CT")
  return oldGetCount(query)
end
masks.Serenoa = 2
function WaitFrame() masks.Serenoa = 10 end
refreshBar(barState, "Roland", true)
assert(open and writes == 4 and refreshes == 5)
barState.ctRevision, barState.chargeWords = 39, "y;" .. targetCharge
refreshBar(barState, "Roland", true)
assert(open and writes == 4 and refreshes == 6)
barState.ctRevision = 41
local failures = 0
function GetStatusEffectCount(query)
  if query == "@CT:Roland" and failures == 0 then
    failures = failures + 1
    return -2
  end
  return oldGetCount(query)
end
charge.Roland = beforeCharge
refreshBar(barState, "Roland", true)
assert(not open and writes == 4 and refreshes == 6)
refreshBar(barState, "Roland", true)
refreshBar(barState, "Roland", true)
assert(open and writes == 5 and refreshes == 7 and charge.Roland == targetCharge)
local syncPreTurn = upvalue(OnActiveUnitPlayer, "syncGuestPreTurnCharge")
barState.winner, barState.schedule = 0, nil
syncPreTurn(barState, "Roland", true)
local preTurn = {active = "2-1", winner = 0, schedule = 3, units = alive,
  preCTTurn = 40, preCTRevision = 42, preCTWords = targetCharge .. ";" .. targetCharge}
charge.Roland = beforeCharge
assert(not syncPreTurn(preTurn, "Roland", true) and writes == 5)
preTurn.preCTTurn = 41
assert(not syncPreTurn(preTurn, "Roland", false) and writes == 5)
assert(not syncPreTurn(preTurn, "Serenoa", true) and writes == 5)
preTurn.charges = {["1-1"] = {}}
assert(not syncPreTurn(preTurn, "Roland", true) and writes == 5)
preTurn.charges = {}
assert(syncPreTurn(preTurn, "Roland", true) and charge.Roland == targetCharge and writes == 6)
assert(syncPreTurn(preTurn, "Roland", true) and writes == 6)
setup.seat = 1
print("Guest CT skips special clocks, retries transient readback, and rolls back persistent queue mismatches.")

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
