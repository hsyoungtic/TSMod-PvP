"""Exercise waiting-view input with the production spectator functions."""
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
from buff_schema import BUFF_IDS

SETUP = """
local setup = {steam = "abcdefabcdef", seat = 2}
local steamActors = {["1-1"] = {name = "Serenoa"}, ["2-1"] = {name = "Roland"}}
TSModTitlePvPActive = true
g_GameEnd = 0
INPUT_MODE_GAME_PLAY, INPUT_MODE_GAME_UI, INPUT_MODE_NO_INPUT = 1, 2, 3
local mode, cursor, event, detail, cancelCount = 3, false, nil, nil, 0
local preview = true
local attackContext, playerUI
local simulationOpen = false
function EndBattleSimulation() simulationOpen = false end
function BattleActionPanelReset() assert(not simulationOpen) end
function TSModPvpInitializePlayerCommand()
  assert(not simulationOpen and not attackContext)
end
local attackMode = false
function IsInBattleUnitSelectActionTargetMode() return attackMode end
function OnActionEndRemainingMoveAction() attackContext = nil end
SysGlobal = {BATTLE_UI_CAN_OPEN_UI_TURN_COUNT=1, BATTLE_UI_CAN_OPEN_UI_PLAYER=2}
SysInfo = {BATTLE_ACTIVE_UNIT=1, MESSAGE_COMMAND=2}
sys_info = {"Roland", ""}
function SetSysGlobal(key, value)
  if key == SysGlobal.BATTLE_UI_CAN_OPEN_UI_PLAYER then playerUI = value end
end
function ResetCurrentAttackCommand(name)
  assert(name == sys_info[SysInfo.BATTLE_ACTIVE_UNIT] and mode == INPUT_MODE_NO_INPUT and not cursor)
end
local locked = false
local opened, closed, shown, actions, detailFrames = 0, 0, nil, {}, 0
function SetActionInputMode(value) local old = mode; mode = value; return old end
function SetBattleCursorVisibility(value) cursor = value end
function SetBattleCursorMoveLock(value)
  if not value then assert(not attackMode, "cursor unlocked with the previous attack prediction active") end
  locked = value
end
function ChangeBattleUnitMoveMode() error("spectator must not open movement selection") end
function ClearActiveUnitMoveableInfo() end
function ClearCellInfo() preview = false end
function OnStartControlBattleCursor() end
function OpenMenuBattleAll() end
local statusRefreshes = 0
function RefreshBattleStatusTargetInfo() statusRefreshes = statusRefreshes + 1 end
function OnCancelClick() cancelCount = cancelCount + 1 end
function OnCloseBattleCommandMenu() attackMode = false end
function PeekMessage() local current = event; event = nil; return current end
function GetBattleCursorMapCoordinate() return {X = 9, Y = 10} end
function GetActorMapGridLocation(name) return {X = name=="Serenoa" and 9 or 8, Y = 10} end
function SetRequestUnitDetailInfo(value) detail = value end
function GetRequestUnitDetailInfo() return detail end
function GetCommonButtonGuideId() return "before" end
function SetCommonButtonGuideId() end
function SYS_CreateBattleUnitDetail(name) opened = opened + 1; shown = name end
function SYS_BattleUnitDetailInputPad() detailFrames = detailFrames + 1; return false end
function RequestBattleUnitDetailPlayCloseAnimation() end
function PadClear() end
function SYS_DestroyBattleUnitDetail() closed = closed + 1 end
function Wait() end
function _retry(fn, ...) return fn(...) end
function CheckMainMenu() return false end
function log() end
"""

CHECK = """
local function upvalue(fn, expected, replacement)
  for index = 1, 90 do
    local name, value = debug.getupvalue(fn, index)
    if name == expected then
      if replacement then debug.setupvalue(fn, index, replacement) end
      return value
    end
  end
  error("Missing upvalue " .. expected)
end
local activate = upvalue(OnActiveUnitPlayer, "setSpectator")
local step = upvalue(OnActiveUnitPlayer, "spectateStep")
local inspect = upvalue(step, "inspectUnit")
local readSnapshot = upvalue(inspect, "snapshot")
local realOpen = io.open
local function buffSnapshot(active, field)
  local raw = "abcdefabcdef 2 0 0 0 " .. active .. " 120 0 0 1 0 -1 1 1 1 " .. os.time()
    .. "|11|-|1-1,9:10,110,110,2,0,north;2-1,8:9,40,40,2,0,south|-|-|-|" .. field .. "|-|-"
  io.open = function() return {read=function() return raw end, close=function() end} end
  local result = readSnapshot()
  io.open = realOpen
  return result
end
assert(buffSnapshot("0-0", "V").buffRead)
assert(not buffSnapshot("1-1", "V"))
local emptyBuffs = string.rep("0", #nativeBuffIds)
assert(not buffSnapshot("1-1", "V1-1:0000,2-1:" .. emptyBuffs))
assert(buffSnapshot("1-1", "V1-1:" .. emptyBuffs .. ",2-1:" .. emptyBuffs).buffRead)
local state = {revision = 4, units = {["1-1"] = {hp = 110, cell = "9:10"}, ["2-1"] = {hp = 40, cell = "8:9"}}}
local reads = 0
upvalue(inspect, "snapshot", function()
  reads = reads + 1
  return {revision = reads == 1 and 4 or 5}
end)
local submit = upvalue(step, "submitOrder")
local pending = upvalue(OnActiveUnitPlayer, "waitingForGuestOrder")
local writes = 0
upvalue(submit, "writeOrder", function(_, action)
  writes = writes + 1
  actions[#actions + 1] = action
  return writes + 5
end)
attackMode = true
activate(true)
assert(mode == INPUT_MODE_GAME_PLAY and cursor and not preview)
event = "SELECT_FREE_COORDINATE"
preview = true
step(state)
assert(cancelCount == 2 and #actions == 0 and not preview)
event = "UNIT_DECIDEMOVE_AND_STANDBY"
step(state)
assert(cancelCount == 3 and #actions == 0 and not preview)
event = "SELECT_ENEMY_COORDINATE"
step(state)
assert(statusRefreshes == 2 and opened == 0 and not detail)
event = "MENU_UNIT_DETAIL"
step(state)
assert(opened == 1 and closed == 1 and detailFrames == 1 and shown == "Serenoa" and not detail)
assert(mode == INPUT_MODE_GAME_PLAY and cursor and #actions == 0)
activate(false)
assert(mode == INPUT_MODE_NO_INPUT and not cursor)
assert(submit(state, "native_begin", "skill@9:10") and locked and not cursor and mode == INPUT_MODE_NO_INPUT)
assert(pending({ack=5}))
assert(not submit(state, "move", "8:10") and writes == 1)
assert(pending({ack=6, remote="skill@9:10"}))
assert(pending({ack=6, schedule=3}))
assert(opened == 1 and closed == 1 and writes == 1)
assert(not pending({ack=6, revision=7}))
assert(submit(state, "undo_move") and not pending({ack=7, failed=true}))
assert(submit(state, "wait") and pending({ack=8, schedule=0}))
assert(not pending({ack=8}))
print("Guest can inspect while browsing and locks the cursor during outstanding orders.")

local render = upvalue(OnActiveUnitPlayer, "render")
local order = upvalue(OnActiveUnitPlayer, "order")
local resumeCamera = upvalue(order, "resumeSelectionCamera")
local cameraResumes = 0
BattleCameraControl = {Init = function() cameraResumes = cameraResumes + 1 end}
resumeCamera()
resumeCamera()
assert(cameraResumes == 1)
upvalue(resumeCamera, "restoreSelectionCamera")
for index = 1, 10 do
  local name = debug.getupvalue(resumeCamera, index)
  if name == "restoreSelectionCamera" then debug.setupvalue(resumeCamera, index, true); break end
end
resumeCamera()
assert(cameraResumes == 2)
local refreshed = false
function AttachBattleCursorToActiveUnit() end
function AttachActiveUnitPanel() end
function UpdateMoveCellInfo() refreshed = true end
function ChangeBattleUnitMoveMode()
  assert(refreshed and playerUI==1 and locked)
  attackMode, refreshed = false, false
end
local cell = "9:10"
function GetBattleCursorMapCoordinate()
  local x, y = cell:match("^(%d+):(%d+)$")
  return {X=tonumber(x), Y=tonumber(y)}
end
upvalue(order, "awaitInput", function() return "SELECT_FREE_COORDINATE" end)
state.active, state.actionsLeft, state.reach = "2-1", 1, {"9:10", "8:10"}
locked, attackMode = true, true
assert(order(state, "Roland") == nil)
cell = "8:10"
locked = true
local moveEvents = {"SELECT_ENEMY_COORDINATE", "SELECT_FREE_COORDINATE"}
upvalue(order, "awaitInput", function() return table.remove(moveEvents, 1) end)
local previousStatusRefreshes = statusRefreshes
local move, destination = order(state, "Roland")
assert(move == "move" and destination == "8:10")
assert(statusRefreshes == previousStatusRefreshes + 1 and opened == 1)
print("Movement refresh precedes selection, and an occupied tile cannot submit a move.")
local compareMoveRange = upvalue(order, "compareMoveRange")
setup.map = {battlefield={["8:9"]=true, ["8:10"]=true, ["9:10"]=true}}
local moveReport
function log(message) moveReport = message end
local rangePainted = false
function IsFreezing(x,y)
  return rangePainted and x==91008 and y==9
end
compareMoveRange(state)
assert(moveReport:find("unavailable", 1, true) and moveReport:find("origin=8:9", 1, true))
rangePainted = true
compareMoveRange(state)
assert(moveReport:find("native=0 room=2 nativeOnly= roomOnly=8:10", 1, true))
setup.map = nil
IsFreezing = nil
function log() end
local statsSynced = upvalue(render, "syncNativeStats")
setup.nativeAttack = true
local live = {Hp=80, Tp=1}
local applied
function GetUnitStatus() return live end
function AddHP(_, change) applied = change end
function AddTP() end
assert(not statsSynced(steamActors["2-1"], {hp=75, tp=2}) and applied==-5)
live = {Hp=75, Tp=2}
assert(statsSynced(steamActors["2-1"], {hp=75, tp=2}))
function AddHP(_, change)
  applied = change
  live.Hp = change > 65536 and change - 65536 or math.min(100, live.Hp + change)
end
local recipient = steamActors["2-1"]
assert(statsSynced(recipient, {hp=130, maxHp=100, tp=2}, true) and applied==65666)
assert(statsSynced(recipient, {hp=120, maxHp=100, tp=2}, true) and applied==65656)
assert(statsSynced(recipient, {hp=90, maxHp=100, tp=2}, true) and applied==-30)

local iceReady, freezes = false, 0
function IsFreezing(x,y) assert(x==9 and y==10); return iceReady end
function StartFreeze() freezes = freezes + 1 end
function SetBattleTurnCount() end
upvalue(render, "syncNativeStats", function() return true end)
upvalue(render, "syncPlacement", function() return true end)
upvalue(render, "syncExchangedCells", function() end)
upvalue(render, "syncBulwark", function() end)
upvalue(render, "replayVisuals", function() end)
state.active, state.frozen, state.iceTest, state.hostActions = "0-0", "9:10", true, true
local fireReady, fires = false, 0
function IsBurning(x,y) assert(x==10 and y==12); return fireReady end
function StartFire(x,y) assert(x==10 and y==12); fires = fires + 1 end
state.burning = "10:12"
assert(not render(state) and freezes==1 and fires==1)
assert(not render(state) and freezes==1 and fires==1)
iceReady = true
assert(not render(state) and freezes==1 and fires==1)
fireReady = true
assert(render(state) and freezes==1 and fires==1)
setup.seat, iceReady, fireReady = 1, false, false
assert(render(state) and freezes==1 and fires==1)
setup.seat = 2
iceReady, fireReady = true, true
local snowy, puddle, melts = true, false, 0
function IsFreezing(x, y)
  if x==40000 then return true end
  if x==10009 then return snowy end
  if x==20009 then return puddle end
  if x==30009 then melts = melts + 1; return false end
  assert(x==9 and y==10)
  return iceReady
end
state.snowMelt = "9:8:11"
assert(not render(state) and melts==1)
puddle = true
assert(not render(state) and melts==1)
snowy = false
assert(render(state) and melts==1)
puddle = false
assert(render(state) and melts==1)

local activeFire, extinguishes = true, 0
function IsBurning(x, y)
  if x==8 and y==8 then return activeFire end
  return fireReady
end
local readTerrain = IsFreezing
function IsFreezing(x, y)
  if x==50008 and y==8 then
    extinguishes = extinguishes + 1
    return false
  end
  return readTerrain(x, y)
end
state.expiredFire, state.terrainBridge = "8:8", true
assert(not render(state) and extinguishes==1)
activeFire = false
assert(render(state) and extinguishes==1)

state.frozen, state.burning, state.expiredFire = "", "", ""
state.reactions = "I9:10,N8:9,W9:10,D8:8"
local ice, water, oldWater, snow = true, false, true, nil
local clearSnowCalls = 0
function IsFreezing(x,y)
  if x==40000 then return y==2 or y==3 end
  if x==9 and y==10 then return ice end
  if x==60009 and y==10 then ice=false; return true end
  if x==20009 and y==10 then return water end
  if x==20008 and y==8 then return oldWater end
  if x==70008 and y==8 then oldWater=false; return true end
  if x==10008 and y==9 then return snow end
  if x==80008 and y==9 then clearSnowCalls=clearSnowCalls+1; return true end
  if x==10009 and y==8 then return false end
  error("unexpected terrain lookup")
end
function StartPuddle(x,y) assert(x==9 and y==10 and not ice); water=true end
local snowReadbacks = {}
function log(line)
  if line:find("Steam PvP snow clear mirror", 1, true) then
    snowReadbacks[#snowReadbacks+1] = line
  end
end
state.reactions = state.reactions .. ",N9:8"
assert(not render(state) and clearSnowCalls==0 and not ice and water and not oldWater)
snow = true
assert(not render(state) and clearSnowCalls==1)
snow = false
assert(render(state) and clearSnowCalls==1)
assert(render(state) and #snowReadbacks==3)
assert(snowReadbacks[1]:match("8:9 applied=false$") and snowReadbacks[2]:match("9:8 applied=true$"))
assert(snowReadbacks[3]:match("8:9 applied=true$"))
print("Guest requires explicit snow readback, including tiles that are already clear.")

state.statusBridge = true
state.statuses = {["2-1"]={S={turns=1, origin="S", source="1-1"}}}
local statusTurns = {["@P:Serenoa"]=3, ["@B:Serenoa"]=2, ["@S:Roland"]=1}
local clears = {}
function GetStatusEffectCount(query) return statusTurns[query] or 0 end
function AddBuffDebuffToUnit(name, command)
  assert(name=="Serenoa" and (command=="@P0:" or command=="@B0:"))
  clears[#clears+1] = command
  if command=="@B0:" then statusTurns["@B:Serenoa"]=0 end
end
assert(not render(state) and table.concat(clears,",")=="@P0:,@B0:")
statusTurns["@P:Serenoa"] = 0
assert(render(state) and #clears==2 and statusTurns["@S:Roland"]==1)
state.statusBridge = false
print("Guest reads back all removed ailments before accepting the cure snapshot.")

local function buffRecord(prefix) return prefix .. string.rep("0", #nativeBuffIds - #prefix) end
state.buffRead, state.buffDurations = true, {["1-1"]=buffRecord("00220033402255000")}
local nativeBuffs = {DEF_UP_II_M=3, DEF_UP_III_S=0, MDF_UP_III_S=1}
local writes = {}
local invalidateEarlierRead = false
function GetTeamId(query)
  if query == "@V:" then return -1 end
  local action, turns, kind, effect = query:match("^@([VW])(%d?):Serenoa:BATTLE_BUFFEFFECT_([BD]+)_(.+)$")
  if kind == "DB" then effect = kind .. "_" .. effect end
  if action == "W" then
    writes[#writes+1] = effect .. ":" .. turns
    if effect ~= "MDF_UP_III_S" then nativeBuffs[effect] = tonumber(turns) end
    if invalidateEarlierRead and effect == "SPD_UP_II_S" then nativeBuffs.STR_UP_III_S = 0 end
  end
  return nativeBuffs[effect] or 0
end
assert(not render(state) and #writes==10)
assert(nativeBuffs.DEF_UP_II_M==0 and nativeBuffs.DEF_UP_III_S==2 and nativeBuffs.MDF_UP_III_S==1)
assert(nativeBuffs.STR_UP_III_S==3 and nativeBuffs.INT_UP_III_S==3 and nativeBuffs.SPD_UP_II_S==4)
assert(nativeBuffs.STR_UP_II_S==2 and nativeBuffs.INT_UP_II_S==2)
assert(nativeBuffs.DB_DEF_DOWN_III_L_5T==5 and nativeBuffs.DB_MDF_DOWN_III_L_5T==5)
nativeBuffs.MDF_UP_III_S = 2
assert(render(state) and #writes==10)
state.buffDurations["1-1"] = buffRecord("00220033002205113")
assert(render(state) and #writes==15 and writes[11]=="SPD_UP_II_S:0" and writes[12]=="DB_DEF_DOWN_III_L_5T:0")
assert(nativeBuffs.LUK_UP_III_0==1 and nativeBuffs.DEX_UP_III_0==1 and nativeBuffs.DB_DEF_DOWN_II_S==3)
assert(nativeBuffs.STR_UP_III_S==3 and nativeBuffs.MDF_UP_III_S==2)
assert(nativeBuffs.DB_MDF_DOWN_III_L_5T==5)
state.buffDurations["1-1"] = buffRecord("00220033402205003")
invalidateEarlierRead = true
assert(not render(state) and nativeBuffs.STR_UP_III_S==0)
invalidateEarlierRead = false
assert(render(state) and nativeBuffs.STR_UP_III_S==3)
state.buffRead = false
GetTeamId = nil
print("Guest mirrors the host's specific buff variants and waits for duration readback.")

local focusTurn = upvalue(OnActiveUnitPlayer, "focusTurn")
local cameraActor, focusedCell
function ChangeStageCameraToActor(name) cameraActor = name end
function MoveBattleCursor(x, y) focusedCell = x .. ":" .. y end
activate(true)
local nextTurn = {active="1-1", revision=22, winner=0, units={["1-1"]={cell="9:10"}}}
focusTurn(nextTurn, false)
assert(not cameraActor and not focusedCell)
focusTurn(nextTurn, true)
assert(cameraActor=="Serenoa" and focusedCell=="9:10")
cameraActor, focusedCell = nil, nil
focusTurn(nextTurn, true)
assert(not cameraActor and not focusedCell)
activate(false)
upvalue(OnActiveUnitPlayer, "focusTurn", function() end)
print("Both views focus the next turn only after readback and retain manual browsing on later snapshots.")

local frame = 0
local exitReads = 0
function Wait() frame = frame + 1; assert(frame <= 4) end
upvalue(OnActiveUnitPlayer, "snapshot", function()
  return {active="2-1", ready="1,2", winner=0, revision=frame>=2 and 5 or 4, ack=frame>=2 and 9 or 8}
end)
upvalue(OnActiveUnitPlayer, "render", function()
  if frame==2 then assert(mode==INPUT_MODE_NO_INPUT and not cursor and locked); return false end
  if frame>=3 and mode==INPUT_MODE_NO_INPUT then
    exitReads = exitReads + 1
    -- Clearing the spectator preview can change the local grid after the first read.
    return exitReads > 1
  end
  return true
end)
upvalue(OnActiveUnitPlayer, "spectateStep", function()
  error("cursor input opened during synchronization")
end)
upvalue(OnActiveUnitPlayer, "order", function()
  if frame==0 then return "move", "8:10" end
  assert(frame==4 and mode==INPUT_MODE_NO_INPUT and exitReads==3)
  error("input-restored")
end)
local ok, failure = pcall(OnActiveUnitPlayer)
assert(not ok and failure:find("input-restored",1,true), failure)
print("The battle loop stayed in observation while awaiting acknowledgement and local readback.")

local cleared = false
function PadClear()
  assert(mode == INPUT_MODE_NO_INPUT and not cursor)
  cleared = true
end
function OnEndActiveUnitTurn()
  assert(cleared and mode == INPUT_MODE_NO_INPUT and not cursor and locked)
  assert(attackContext==nil and not attackMode and not simulationOpen and sys_info[SysInfo.MESSAGE_COMMAND]=="" and playerUI==0)
end
sys_info = {"Serenoa", "NO_OPTIONAL_EFFECT"}
attackContext = "Serenoa"
attackMode = false
simulationOpen = true
upvalue(OnActiveUnitPlayer, "snapshot", function()
  return {active="2-1", ready="1,2", winner=0, revision=7, ack=9}
end)
upvalue(OnActiveUnitPlayer, "render", function() return true end)
OnActiveUnitPlayer()
assert(cleared)
local facing = upvalue(upvalue(order, "standby"), "chooseFacing")
function SYS_WaitRefreshDangerArea() assert(locked and not attackContext); return true end
function ChangeBattleUnitRotateMode()
  assert(locked and not attackContext)
  return true
end
function SetSelectedDirection(name) assert(name == "Serenoa") end
CHAR_DIR_NORTH = 0
function GetActorDirectionOnMap() return CHAR_DIR_NORTH end
upvalue(facing, "awaitInput", function() return "UNIT_WORK_END" end)
attackContext = "Serenoa"
assert(facing({}, "Serenoa") == "north")
print("Standby and handoff clear an old attack preview even outside attack selection.")

local finishHostTurn = upvalue(OnActiveUnitPlayer, "finishHostTurn")
local phases = {}
INPUT_MODE_ON_STAGE = 4
function OnStartUnitAction() assert(mode==INPUT_MODE_ON_STAGE); phases[#phases+1]="start" end
function TriggerUnitSeriesTurnEndEvent(name)
  assert(name=="Serenoa" and locked and not cursor)
  if sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED]==0 then assert(mode==INPUT_MODE_ON_STAGE) end
  phases[#phases+1]="series"
end
function CheckAndGoInterruptActionByTurnEnd() phases[#phases+1]="interrupt" end
function CheckBattleEndAndWork() phases[#phases+1]="battle-end" end
g_PlayerActiveUnitAfterAction = function() phases[#phases+1]="after-action" end
g_TurnEndPlayerUnitFunction = function() phases[#phases+1]="turn-end" end
local originalBehaviour = function() return 0 end
GetCurrentActionBehaviour = originalBehaviour
local expectedBehaviour = 1
function OnEndActiveUnitTurn()
  assert(GetCurrentActionBehaviour()==expectedBehaviour)
  assert(sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED]==expectedBehaviour%2)
  assert(sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED]==math.floor(expectedBehaviour/2))
  phases[#phases+1]="advance"
end
setmetatable(SysInfo, {__index=function(_, key) return key end})
finishHostTurn({schedule=1}, "Serenoa")
assert(table.concat(phases,",")=="start,series,interrupt,battle-end,after-action,turn-end,advance")
assert(GetCurrentActionBehaviour==originalBehaviour)
phases, expectedBehaviour = {}, 3
finishHostTurn({schedule=3}, "Serenoa")
assert(table.concat(phases,",")=="series,interrupt,battle-end,turn-end,advance")
assert(GetCurrentActionBehaviour==originalBehaviour)
print("Host standby and completed attacks follow the turn-end callbacks without restarting the attack.")
"""

if __name__ == "__main__":
    lua = (MOD / "src" / "steam_match.lua").read_text(encoding="utf-8")
    ids = "local nativeBuffIds = {" + ", ".join(f'"{name}"' for name in BUFF_IDS) + "}\n"
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=(ids + SETUP + lua + CHECK).encode("utf-8"), check=True)
