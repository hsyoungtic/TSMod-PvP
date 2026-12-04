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
local nativeStatusVisuals = {STOP = {effect = "Stop_Start"}}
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
SysInfo = {BATTLE_ACTIVE_UNIT=1, MESSAGE_COMMAND=2, MOVE_COMMAND_USED=3}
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
local turnStartInterrupts = 0
function CheckAndGoInterruptActionByActiveUnitTurnStart()
  turnStartInterrupts = turnStartInterrupts + 1
end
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
local replay = upvalue(OnActiveUnitPlayer, "replayVisuals")
do
  local function forbid() error("instant presentation touched gameplay or waited") end
  Wait, SetActorMapGridLocation, ChangeStageCameraToActor, ApplyDamage = forbid, forbid, forbid, forbid
  setup.map = {battlefield = {["9:10"]=true, ["8:10"]=true}}
  steamActors["1-1"].nativeSkills = {
    BATTLE_ABILITY_TIME_BREAK={visual={}},
    BATTLE_ABILITY_POWER_SHOOT={visual={effect="ShotHit", sound="ShotSound", landSound="ShotLand"}}
  }
  local effects, sounds = 0, 0
  function IsValidActor(name) return name == "Serenoa" or name == "Roland" end
  function SpawnEffect(name, effect)
    assert(name == "Roland" and effect == (effects == 0 and "Stop_Start" or "ShotHit"))
    effects = effects + 1
  end
  function PlaySE2D(sound, name)
    assert((sound == "ShotSound" and name == "Roland") or (sound == "ShotLand" and name == "Serenoa"))
    sounds = sounds + 1
  end
  local sample = {revision=20, visual="20,1-1,BATTLE_ABILITY_TIME_BREAK,9:10,-,0,2-1:8:10:0:s",
    units={["1-1"]={hp=120, cell="9:10"}, ["2-1"]={hp=120, cell="8:10"}}}
  replay(sample)
  assert(effects == 0)
  sample.revision, sample.visual = 21, "21,1-1,BATTLE_ABILITY_TIME_BREAK,9:10,-,0,2-1:8:10:0:s"
  replay(sample)
  replay(sample)
  assert(effects == 1 and sounds == 0)
  sample.revision, sample.visual = 22, "22,2-1,BATTLE_ABILITY_POWER_SHOOT,8:10,1-1,0,2-1:8:10:1:-"
  replay(sample)
  assert(effects == 2 and sounds == 1)
  sample.revision, sample.visual = 25, "25,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,1,-"
  replay(sample)
  assert(effects == 2 and sounds == 2)
  sample.revision, sample.visual = 29, "26,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0,2-1:8:10:1:-;29,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0,2-1:9:10:1:-"
  replay(sample)
  assert(effects == 2 and sounds == 2)
  animationAttackProbe = {skill="BATTLE_ABILITY_POWER_SHOOT", clips={AttackRow="NativeShot"}}
  steamActors["1-1"].nativeSkills.BATTLE_ABILITY_POWER_SHOOT.parameter = "AttackRow"
  local clips = 0
  EFlipbookPlayTypeAutoResetIdle = 2
  function SetActorAnimationAttack(name, clip, mode, frame)
    assert(name == "Serenoa" and clip == "NativeShot" and mode == 2 and frame == 0)
    clips = clips + 1
  end
  sample.active = "2-1"
  sample.revision, sample.visual = 30, "30,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0,-"
  replay(sample)
  assert(clips == 0)
  sample.active = "1-1"
  sample.revision, sample.visual = 32, "31,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0,-"
  replay(sample)
  replay(sample)
  sample.revision, sample.visual = 33, "33,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0,-"
  replay(sample)
  assert(clips == 1 and effects == 2 and sounds == 2)
  upvalue(replay, "attackClipProbe", {})
  animationAttackProbe.hit = true
  animationAttackProbe.hitDelay = 1
  AnimationType = {Damage=11}
  local clock, originalClock = 100, os.clock
  os.clock = function() return clock end
  local readback, hit = false, false
  function GetActorAnimationInfo(name)
    if name == "Serenoa" then
      readback = true
      return {AnimationGopId="NativeShot"}
    end
    assert(name == "Roland" and hit)
    return {AnimationType=11}
  end
  function SetActorAnimationAttack() return true end
  function SetActorAnimationEx(name, anim, mode, frame)
    assert(readback and name == "Roland" and anim == 11 and mode == 2 and frame == 0)
    assert(not hit)
    hit = true
    return true
  end
  replay({revision=34, active="1-1", visual="-", units=sample.units})
  local after = {revision=35, active="1-1", visual="35,1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0,2-1:8:10:1:-",
    units={["1-1"]=sample.units["1-1"], ["2-1"]={hp=85, cell="8:10"}}}
  replay(after)
  assert(readback and not hit)
  clock = 101
  replay(after)
  replay(after)
  assert(hit and readback and effects == 3 and sounds == 3)
  os.clock = originalClock
  animationAttackProbe = nil
  AnimationType, GetActorAnimationInfo, SetActorAnimationEx = nil, nil, nil
  nativeAttackClips = {AlternateRow="AlternateClip"}
  local played = 0
  function SetActorAnimationAttack(name, clip, mode, frame)
    assert(name == "Serenoa" and clip == "AlternateClip" and mode == 2 and frame == 0)
    played = played + 1
    return true
  end
  local function motion(mark, metadata, active, schedule)
    sample.revision, sample.active, sample.schedule = mark, active, schedule
    sample.visual = mark .. ",1-1,BATTLE_ABILITY_POWER_SHOOT,8:10,-,0," .. metadata .. "!-"
    replay(sample)
  end
  motion(36, "AlternateRow/9:10", "1-1")
  replay(sample)
  motion(37, "UnknownRow/9:10", "1-1")
  motion(38, "AlternateRow/9:9", "1-1")
  motion(39, "AlternateRow/9:10", "2-1")
  assert(played == 1)
  motion(40, "AlternateRow/9:10", "2-1", 2)
  assert(played == 2 and effects == 3 and sounds == 3)
  nativeAttackClips = nil
  steamActors["1-1"].nativeSkills, setup.map = nil, nil
  Wait = function() end
  print("Instant cues and native attack clips use the local catalog and skip duplicate, stale and displaced events.")
end
local spectate = upvalue(OnActiveUnitPlayer, "spectateStep")
local takeEvent = upvalue(OnActiveUnitPlayer, "takeSpectatorEvent")
local function step(state, readOnly) spectate(state, readOnly, takeEvent()) end
local inspect = upvalue(spectate, "inspectUnit")
local cameraResumes = 0
BattleCameraControl = {Init = function() cameraResumes = cameraResumes + 1 end}
local readSnapshot = upvalue(inspect, "snapshot")
local realOpen = io.open
local function wireSnapshot(active, field, statuses, extraUnits)
  local raw = "abcdefabcdef 2 0 0 0 " .. active .. " 120 0 0 1 0 -1 1 1 1 " .. os.time()
    .. "|11|-|1-1,9:10,110,110,2,0,north;2-1,8:9,40,40,2,0,south"
    .. (extraUnits or "") .. "|-|-|-|" .. field .. "|-|-|" .. (statuses or "")
  io.open = function() return {read=function() return raw end, close=function() end} end
  local result = readSnapshot()
  io.open = realOpen
  return result
end
local copy = wireSnapshot("2-1", "-", "-|MC:2-1:1-1:BATTLE_ABILITY_POWER_SHOOT")
assert(copy.mimicCopies["2-1"].source == "1-1")
assert(copy.mimicCopies["2-1"].skill == "BATTLE_ABILITY_POWER_SHOOT")
assert(not wireSnapshot("2-1", "-", "-|MC:2-1:1-1:BATTLE_ABILITY_ROBBERY"))
assert(not wireSnapshot("2-1", "-", "-|MC:2-1:1-3:BATTLE_ABILITY_POWER_SHOOT"))
assert(wireSnapshot("0-0", "V").buffRead)
assert(not wireSnapshot("1-1", "V"))
local emptyBuffs = string.rep("0", #nativeBuffIds)
assert(not wireSnapshot("1-1", "V1-1:0000,2-1:" .. emptyBuffs))
assert(wireSnapshot("1-1", "V1-1:" .. emptyBuffs .. ",2-1:" .. emptyBuffs).buffRead)
local effects = wireSnapshot("1-1", "-", "1-1:k:3:1-1:o:o;2-1:z:2:1-1:0:s").statuses
assert(not wireSnapshot("1-1", "-", "1-1:c:9:2-1:0:e"))
local pairsWire = wireSnapshot("1-1", "-", "1-1:d:2:2-1:0:m;2-1:c:99:1-1:e:e").statuses
assert(pairsWire["2-1"].c.turns == 99 and pairsWire["1-1"].d.turns == 2)
steamActors["1-5"] = {name = "Fifth unit"}
local fifth = wireSnapshot("1-5", "-", "1-5:d:2:2-1:0:m;2-1:c:99:1-5:e:e",
  ";1-5,10:10,40,40,2,0,north")
assert(fifth.active == "1-5" and fifth.statuses["2-1"].c.source == "1-5")
steamActors["1-5"] = nil
assert(not wireSnapshot("1-1", "-", "1-1:k:30:1-1:o:o"))
assert(effects["1-1"].k.origin == "o" and effects["2-1"].z.source == "1-1")
assert(not wireSnapshot("1-1", "-", "1-1:k:3:1-1:o:s"))
assert(not wireSnapshot("1-1", "-", "1-1:a:3:1-1:0:e"))
local state = {revision = 4, turns = {}, units = {["1-1"] = {hp = 110, cell = "9:10"}, ["2-1"] = {hp = 40, cell = "8:9"}}}
local reads = 0
upvalue(inspect, "snapshot", function()
  reads = reads + 1
  return {revision = reads == 1 and 4 or 5}
end)
local submit = upvalue(spectate, "submitOrder")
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
assert(submit(state, "native_begin", "skill@9:10") and not locked and cursor and mode == INPUT_MODE_GAME_PLAY)
event = "SELECT_FREE_COORDINATE"
preview = true
step(state, true)
assert(not preview and writes == 1)
event = "MENU_UNIT_DETAIL"
step(state, true)
assert(opened == 1 and not detail)
assert(pending({ack=5}))
assert(not submit(state, "move", "8:10") and writes == 1)
assert(pending({ack=6, remote="skill@9:10"}))
assert(pending({ack=6, schedule=3}))
assert(opened == 1 and closed == 1 and writes == 1)
assert(not pending({ack=6, revision=7}))
assert(submit(state, "undo_move") and not pending({ack=7, failed=true}))
assert(submit(state, "wait") and pending({ack=8, schedule=0}))
assert(not pending({ack=8}))
print("Guest can inspect and pan while awaiting acknowledgement, with commands discarded.")

local render = upvalue(OnActiveUnitPlayer, "render")
local order = upvalue(OnActiveUnitPlayer, "order")
local resumeCamera = upvalue(order, "resumeSelectionCamera")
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
state.hostActions, state.reach = true, {}
locked = true
local moveEvents = {"SELECT_ENEMY_COORDINATE", "SELECT_FREE_COORDINATE"}
upvalue(order, "awaitInput", function() return table.remove(moveEvents, 1) end)
local originalSnapshot = upvalue(order, "snapshot", function() return state end)
local location, previews = {X=8, Y=9}, 0
local originalLocation = GetActorMapGridLocation
function GetActorMapGridLocation() return location end
GhostPlayer = {
  Init = function() end,
  Spwan = function() location = GetBattleCursorMapCoordinate(); previews = previews + 1 end,
  Destroy = function() location = {X=8, Y=9} end,
}
local originalSelect = upvalue(order, "selectNativeCommand", function(s)
  assert(s.previewCell == "8:10" and location.Y == 10)
  return "cancel_move_preview"
end)
local previousStatusRefreshes = statusRefreshes
local move, destination = order(state, "Roland")
assert(move == nil and destination == nil and previews == 1 and location.Y == 9 and not state.previewCell)
assert(statusRefreshes == previousStatusRefreshes + 1 and opened == 1)
print("Movement refresh precedes selection and canceling a native preview restores the unit without sending a move.")
local released = upvalue(order, "releasedWallCells")
released["8:10"] = true
upvalue(order, "refreshWallMoveRange", true)
local waited = false
function SYS_WaitRefreshDangerArea()
  assert(locked and not refreshed)
  waited = true
end
function GetActorNameOnMapGrid(x, y)
  assert(waited and x == 8 and y == 10)
end
upvalue(order, "awaitInput", function()
  assert(waited and not locked)
  return "SELECT_FREE_COORDINATE"
end)
move, destination = order(state, "Roland")
assert(move == nil and destination == nil and previews == 2 and location.Y == 9)
assert(not upvalue(order, "refreshWallMoveRange") and not next(upvalue(order, "releasedWallCells")))
upvalue(order, "snapshot", originalSnapshot)
upvalue(order, "selectNativeCommand", originalSelect)
GetActorMapGridLocation = originalLocation
state.hostActions, state.reach = nil, {"9:10", "8:10"}
print("A released wall cell waits for native range refresh before accepting the next move.")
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
live = {Hp=391, Tp=2}
applied = nil
assert(statsSynced(recipient, {hp=521, tp=2}, false, 0, true))
assert(live.Hp == 391 and applied == nil)
live = {Hp=75, Tp=2}
assert(statsSynced(recipient, {hp=130, maxHp=100, tp=2}, true) and applied==65666)
assert(statsSynced(recipient, {hp=120, maxHp=100, tp=2}, true) and applied==65656)
assert(statsSynced(recipient, {hp=90, maxHp=100, tp=2}, true) and applied==-30)

local iceReady, freezes = false, 0
function IsFreezing(x,y) assert(x==9 and y==10); return iceReady end
function StartFreeze() freezes = freezes + 1 end
function SetBattleTurnCount() end
upvalue(render, "syncNativeStats", function() return true end)
upvalue(render, "syncPlacement", function() return true end)
upvalue(render, "syncExchangedCells", function() return true end)
upvalue(render, "syncBulwark", function() end)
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
local poses = {}
AnimationType = {BattleIdle = 1}
function ChangeIdleAnimation(name, animation)
  poses[#poses + 1] = name .. ":" .. animation
end
local chargeActor = steamActors["1-1"]
chargeActor.nativeSkills = {BATTLE_ABILITY_FIRE_001 = {chargeIdleAnimation = 57}}
state.charges = {["1-1"] = {revision = 7, skill = "BATTLE_ABILITY_FIRE_001"}}
assert(not render(state) and #poses == 0, "pose must wait for snapshot alignment")
iceReady, fireReady = true, true
setup.seat = 1
assert(render(state) and #poses == 0, "host leaves charge animation to the original engine")
setup.seat = 2
assert(render(state) and render(state) and table.concat(poses, ",") == "Serenoa:57")
state.charges = {}
assert(render(state) and render(state) and table.concat(poses, ",") == "Serenoa:57,Serenoa:1")
state.charges["1-1"] = {revision = 9, skill = "BATTLE_ABILITY_FIRE_001"}
assert(render(state) and poses[3] == "Serenoa:57")
state.charges = {}
assert(render(state) and render(state) and #poses == 4 and poses[4] == "Serenoa:1")
state.charges["1-1"] = {revision = 11, skill = "BATTLE_ABILITY_FIRE_001"}
assert(render(state) and poses[5] == "Serenoa:57")
chargeActor.dead = true
state.charges = {}
assert(render(state) and #poses == 5, "a removed actor has no animation to restore")
chargeActor.dead = nil
print("Guest applies the native charge pose once per aligned registration and clears it when the charge ends.")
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
local liveSlots = {
  ["@LB1:Serenoa"]=125, ["@LB2:Serenoa"]=1,
  ["@F1:BATTLE_STATUSEFFECT_POISON"]=125, ["@F2:BATTLE_STATUSEFFECT_POISON"]=0,
  ["@F1:BATTLE_STATUSEFFECT_POISON_P019"]=125, ["@F2:BATTLE_STATUSEFFECT_POISON_P019"]=1,
  ["@QB:Serenoa:Roland"]=1,
}
local poisonReadbacks = {}
local clears = {}
function GetStatusEffectCount(query)
  if query == "@LB0:Serenoa" then return statusTurns["@P:Serenoa"] end
  return statusTurns[query] or liveSlots[query] or 0
end
function log(line)
  if line:find("native status slot Serenoa:P ", 1, true) then
    poisonReadbacks[#poisonReadbacks+1] = line
  end
end
function AddBuffDebuffToUnit(name, command)
  assert(name=="Serenoa" and (command=="@P0:" or command=="@B0:"))
  clears[#clears+1] = command
  if command=="@B0:" then statusTurns["@B:Serenoa"]=0 end
end
assert(not render(state) and table.concat(clears,",")=="@P0:,@B0:")
assert(poisonReadbacks[1]:match("turns=3 legacy=3 row=POISON_P019 source=2%-1$"))
liveSlots["@LB2:Serenoa"] = 0
liveSlots["@QB:Serenoa:Roland"] = 2
liveSlots["@QB:Serenoa:Serenoa"] = 2
assert(not render(state) and poisonReadbacks[2]:match("turns=3 legacy=3 row=POISON source=expired$"))
statusTurns["@P:Serenoa"] = 0
assert(render(state) and #clears==3 and statusTurns["@S:Roland"]==1)
assert(poisonReadbacks[3]:match("turns=0 legacy=0 row=%- source=%-$"))
state.statuses = {["1-1"]={P={turns=3, origin="0", source="-", row="M"}}}
statusTurns["@S:Roland"] = 0
statusTurns["@P:Serenoa"] = 3
liveSlots["@Q:"] = -1
liveSlots["@A" .. "B1:Serenoa"] = 420
liveSlots["@N1:BATTLE_ABILITY_POISON_THROW"] = 420
local exactWrites = 0
function AddBuffDebuffToUnit(name, command)
  assert(name=="Serenoa" and command=="@P3:+!")
  exactWrites = exactWrites + 1
  liveSlots["@LB2:Serenoa"] = 1
  if exactWrites == 2 then liveSlots["@AB1:Serenoa"] = 0 end
end
assert(not render(state) and exactWrites==1)
assert(render(state) and exactWrites==2)
assert(render(state) and exactWrites==2)
print("Guest keeps input gated until row, empty attack name, and expired source agree.")
state.statuses["2-1"] = {R={turns=3, origin="0", source="1-1", row="R"}}
local regenerationWrites = 0
function AddBuffDebuffToUnit(name, command)
  assert(name=="Roland" and (command=="@R3:!Serenoa" or command=="@R0:"))
  regenerationWrites = regenerationWrites + 1
  if command=="@R3:!Serenoa" and regenerationWrites==2 then
    liveSlots["@L^0:Roland"], liveSlots["@L^1:Roland"] = 3, 511
    liveSlots["@F1:BATTLE_STATUSEFFECT_REGENE"] = 511
    liveSlots["@Q^:Roland:Serenoa"] = 1
  end
  if command=="@R0:" then liveSlots["@L^0:Roland"] = 0 end
end
assert(not render(state) and regenerationWrites==1)
assert(render(state) and regenerationWrites==2)
state.statuses["2-1"] = nil
assert(render(state) and regenerationWrites==3)
print("Guest applies and clears the original regeneration row through the exact status bridge.")
state.statuses["2-1"] = {I={turns=2, origin="0", source="1-1", row="I"}}
local immovableWrites = 0
function AddBuffDebuffToUnit(name, command)
  assert(name=="Roland" and (command=="@I2:!Serenoa" or command=="@I0:"))
  immovableWrites = immovableWrites + 1
  if command=="@I2:!Serenoa" and immovableWrites==2 then
    liveSlots["@LH0:Roland"], liveSlots["@LH1:Roland"] = 2, 602
    liveSlots["@F1:BATTLE_STATUSEFFECT_IMMOVABLE"] = 602
    liveSlots["@QH:Roland:Serenoa"] = 1
  end
  if command=="@I0:" then liveSlots["@LH0:Roland"] = 0 end
end
assert(not render(state) and immovableWrites==1)
assert(render(state) and immovableWrites==2)
state.statuses["2-1"] = nil
assert(render(state) and immovableWrites==3)
print("Guest waits for the native Immovable slot and clears it on expiry.")
local priorHostActions = state.hostActions
state.hostActions = true
state.statuses["2-1"] = {L={turns=1, origin="0", source="1-1", row="L"}}
local delayedWrites = 0
function AddBuffDebuffToUnit(name, command)
  assert(name=="Roland" and command=="@L0:")
  delayedWrites = delayedWrites + 1
  liveSlots["@Lb0:Roland"] = 0
end
assert(render(state, true) and delayedWrites == 0, "guest scheduler must not arm host-owned damage")
liveSlots["@Lb0:Roland"] = 1
assert(render(state, true) and delayedWrites == 1, "clear a leftover native slot before advancing")
assert(render(state) and delayedWrites == 1 and state.statuses["2-1"].L.turns == 1)
state.hostActions = priorHostActions
state.statuses["2-1"] = nil
print("Guest advances without a live Delayed Damage slot and keeps the authoritative status snapshot.")
for _, slot in ipairs({{"V", "G", "STEALTH", 2, 701}, {"F", "V", "ABSORB_FIRE", 3, 702},
                         {"Y", "N", "AMBUSH_BY_BOW", 1, 703}, {"H", "K", "INVINCIBLE_COUNT", 1, 704},
                         {"N", "M", "REFLECT_ICE", 1, 705}, {"U", "p", "INVINCIBLE_COUNT_REFLECT_ICE", 1, 706},
                         {"O", "]", "AUTO_REVIVE", 1, 707}, {"A", "A", "PARALYSIS_1T", 1, 708, "W"},
                         {"Q", "F", "ANGRY_1T", 1, 709, "q"},
                         {"i", "L", "INVINCIBLE_TURN_1", 1, 710},
                         {"k", "c", "CHANGE_AROUND_UNIT_PARAM", 3, 713, "o", "o"},
                         {"z", "i", "STOP", 2, 714, "s", "s"}}) do
  local kind, selector, row, turns, index = unpack(slot)
  local rowCode = slot[6] or kind
  local prefix = "@L" .. selector
  local origin = kind == "k" and "o" or "0"
  local source = origin == "0" and "!Serenoa" or "Serenoa"
  state.statuses["2-1"] = {[kind]={turns=turns, origin=origin, source="1-1", row=rowCode}}
  local writes = 0
  function AddBuffDebuffToUnit(name, command)
    assert(name=="Roland")
    writes = writes + 1
    if command=="@" .. rowCode .. turns .. ":" .. source then
      liveSlots[prefix .. "0:Roland"], liveSlots[prefix .. "1:Roland"] = turns, index
      liveSlots["@F1:BATTLE_STATUSEFFECT_" .. row] = index
      liveSlots["@Q" .. selector .. ":Roland:Serenoa"] = 1
      if origin == "o" then
        liveSlots["@A" .. selector .. "1:Roland"] = 810
        liveSlots["@N1:BATTLE_ABILITY_GUARDIAN"] = 810
      end
    else
      assert(command=="@" .. (slot[7] or kind) .. "0:")
      liveSlots[prefix .. "0:Roland"] = 0
    end
  end
  assert(render(state) and writes==1)
  assert(render(state) and writes==1)
  state.statuses["2-1"] = nil
  assert(render(state) and writes==2)
end
print("Guest aligns the protective rows by exact identity and clears them on host expiry.")
local readStatus = upvalue(render, "readStatusDuration")
liveSlots["@L]0:Roland"], liveSlots["@L]1:Roland"] = 1, 707
liveSlots["@A]1:Roland"] = 11783478
liveSlots["@Q]:Roland:Serenoa"], liveSlots["@Q]:Roland:Roland"] = 0, 1
local turns, row, source, actual, origin = readStatus("Roland", "O")
assert(turns == 1 and actual == 1 and row == "AUTO_REVIVE" and source == "2-1" and origin == "0")
liveSlots["@Q]:Roland:Serenoa"], liveSlots["@Q]:Roland:Roland"] = 1, 0
local _, _, otherOwner, _, otherOwnerOrigin = readStatus("Roland", "O")
assert(otherOwner == "1-1" and otherOwnerOrigin == "0")
liveSlots["@L]0:Roland"], liveSlots["@A]1:Roland"], liveSlots["@Q]:Roland:Serenoa"] = 0, 0, 0
state.statuses["2-1"] = wireSnapshot("2-1", "-", "2-1:O:1:2-1:0:O").statuses["2-1"]
local revivalWrites = 0
function AddBuffDebuffToUnit(name, command)
  assert(name == "Roland" and command == "@O1:!Roland")
  revivalWrites = revivalWrites + 1
  liveSlots["@L]0:Roland"], liveSlots["@Q]:Roland:Roland"] = 1, 1
end
assert(render(state) and render(state) and revivalWrites == 1)
liveSlots["@L]0:Roland"], liveSlots["@Q]:Roland:Roland"] = 0, 0
state.statuses["2-1"] = nil
print("The live Miraculous Light record keeps its one charge and recipient on the wire.")
statusTurns["@P:Serenoa"] = 0
state.revision = state.revision + 1
state.statuses = {
  ["1-1"]={d={turns=2, origin="0", source="2-1", row="m"}},
  ["2-1"]={c={turns=99, origin="e", source="1-1", row="e"}}
}
local pairWrites = {}
local coverAttackNumber = 16777216
function AddBuffDebuffToUnit(name, command)
  pairWrites[#pairWrites + 1] = command
  if command == "@e99:Serenoa" then
    assert(name == "Roland")
    liveSlots["@Ld0:Roland"], liveSlots["@Ld1:Roland"] = 99, 900
    liveSlots["@F1:BATTLE_STATUSEFFECT_COVER"] = 900
    liveSlots["@Qd:Roland:Serenoa"] = 1
    liveSlots["@Ad1:Roland"], liveSlots["@N1:BATTLE_ABILITY_COVER_P001"] = 901, 901
    liveSlots["@Ad2:Roland"] = coverAttackNumber
    liveSlots["@Ll0:Serenoa"], liveSlots["@Ll1:Serenoa"] = 2, 902
    liveSlots["@F1:BATTLE_STATUSEFFECT_COVER_MASTER"] = 902
    liveSlots["@Ql:Serenoa:Roland"] = 1
  elseif command == "@m1:Roland" then
    assert(name == "Serenoa")
    liveSlots["@Ll0:Serenoa"] = 1
  else
    assert(name == "Roland" and command == "@e0:")
    liveSlots["@Ld0:Roland"], liveSlots["@Ll0:Serenoa"] = 0, 0
  end
end
local master = state.statuses["1-1"].d
state.statuses["1-1"].d = nil
assert(not render(state) and #pairWrites == 0)
state.statuses["1-1"].d = master
assert(render(state, true) and #pairWrites == 0, "native guest scheduling must precede Cover alignment")
assert(not render(state) and #pairWrites == 1)
assert(not render(state) and #pairWrites == 1, "mismatched attack name triggered a second write")
liveSlots["@Ad2:Roland"] = 0
assert(render(state) and #pairWrites == 1, "delayed correct readback should release the input gate")
coverAttackNumber = 0
liveSlots["@Ld0:Roland"], liveSlots["@Ll0:Serenoa"] = 0, 0
assert(render(state, true) and #pairWrites == 1, "early native expiry should give way to local turn advancement")
assert(render(state) and #pairWrites == 2, "restore the host pair when the guest scheduler reaches its actor")
assert(render(state) and #pairWrites == 2)
state.revision = state.revision + 1
state.statuses["1-1"].d.turns = 1
assert(render(state) and #pairWrites == 3)
state.revision = state.revision + 1
state.statuses = {}
assert(render(state) and #pairWrites == 4)
print("Guest installs the protected row before checking the linked master and clears both on expiry.")
state.statusBridge = false
print("Guest observes same-duration poison variants and reads back cleared ailments before accepting the cure snapshot.")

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
    if effect ~= "MDF_UP_III_S" or turns == "0" then nativeBuffs[effect] = tonumber(turns) end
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
local dispelled = {}
for i, id in ipairs(nativeBuffIds) do
  local digit = state.buffDurations["1-1"]:sub(i,i)
  dispelled[i] = id:match("^BATTLE_BUFFEFFECT_B_") and "0" or digit
end
state.buffDurations["1-1"] = table.concat(dispelled)
local previousWrites = #writes
assert(render(state) and #writes==previousWrites+7)
for i=previousWrites+1,#writes do
  assert(writes[i]:match("_UP_.*:0$"), writes[i])
end
assert(nativeBuffs.DEF_UP_III_S==0 and nativeBuffs.MDF_UP_III_S==0)
assert(nativeBuffs.DB_MDF_DOWN_III_L_5T==5 and nativeBuffs.DB_DEF_DOWN_II_S==3)

local nativeWind, windWrites, windWriteReady = 3, 0, false
function GetWindType() return nativeWind end
function SetWindType(wind, immediate)
  assert(immediate)
  windWrites = windWrites + 1
  if windWriteReady then nativeWind = wind end
end
state.wind = 2
assert(not render(state) and nativeWind == 3 and windWrites == 1)
windWriteReady = true
assert(render(state) and nativeWind == 2 and windWrites == 2)
assert(render(state) and windWrites == 2)
state.wind = 3
assert(render(state) and nativeWind == 3 and windWrites == 3)
state.wind = nil
GetWindType, SetWindType = nil, nil
print("Guest mirrors wind cast and expiry alongside buffs and waits for native readback.")

do
  local nativeWeather, weatherWrites, ready = 0, 0, false
  local extraWater, expectedWater, fire, puddleReady = false, false, true, false
  local oldFreezing, oldBurning, oldPuddle = IsFreezing, IsBurning, StartPuddle
  local oldRevision = state.revision
  setup.map = {battlefield={["8:9"]=true, ["10:9"]=true}}
  function GetWeatherType() return nativeWeather end
  function SetWeatherType(weather, immediate)
    assert(immediate)
    weatherWrites = weatherWrites + 1
    if ready then nativeWeather, extraWater = weather, weather == 3 end
  end
  function IsBurning(x, y) assert(x==10 and y==9); return fire end
  function IsFreezing(x, y)
    if x == 40000 then return y == 1 or y == 2 end
    assert(y == 9)
    if x == 20008 then return extraWater end
    if x == 20010 then return expectedWater end
    if x == 70008 then extraWater = false; return true end
    if x == 70010 then expectedWater = false; return true end
    if x == 50010 then fire = false; return true end
    error("unexpected rain terrain lookup " .. tostring(x))
  end
  function StartPuddle(x, y)
    assert(x == 10 and y == 9 and not fire)
    if puddleReady then expectedWater = true end
  end
  state.weather, state.revision = 3, oldRevision + 10
  state.reactions, state.expiredFire = "W10:9", "10:9"
  assert(not render(state) and weatherWrites == 1 and fire)
  ready = true
  assert(not render(state) and weatherWrites == 2 and not extraWater and not fire)
  puddleReady = true
  assert(render(state) and expectedWater and weatherWrites == 2)
  state.weather, state.revision, state.reactions = 0, oldRevision + 11, "D10:9"
  assert(render(state) and nativeWeather == 0 and not expectedWater and weatherWrites == 3)
  state.weather, state.revision = nil, oldRevision
  state.reactions, state.expiredFire, setup.map = "", "", nil
  IsFreezing, IsBurning, StartPuddle = oldFreezing, oldBurning, oldPuddle
  GetWeatherType, SetWeatherType = nil, nil
  print("Guest gates input until weather, fire and random puddle layout all match the host.")
end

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
assert(not cameraActor and not focusedCell)
activate(false)
focusTurn(nextTurn, true)
assert(cameraActor=="Serenoa" and not focusedCell)
cameraActor, focusedCell = nil, nil
focusTurn(nextTurn, true)
assert(not cameraActor and not focusedCell)
upvalue(OnActiveUnitPlayer, "focusTurn", function() end)
print("A waiting camera stays in place and the acting camera focuses after readback.")

local frame = 0
local exitReads = 0
local visualFrames = {}
upvalue(OnActiveUnitPlayer, "replayVisuals", function()
  visualFrames[frame] = true
end)
function Wait() frame = frame + 1; assert(frame <= 4) end
upvalue(OnActiveUnitPlayer, "snapshot", function()
  return {active="2-1", ready="1,2", winner=0, revision=frame>=2 and 5 or 4, ack=frame>=2 and 9 or 8}
end)
upvalue(OnActiveUnitPlayer, "render", function()
  assert(mode==INPUT_MODE_NO_INPUT and (frame==0 or locked) and not preview)
  if frame==2 then return false end
  if frame>=3 and mode==INPUT_MODE_NO_INPUT then
    exitReads = exitReads + 1
    -- Clearing the spectator preview can change the local grid after the first read.
    return exitReads > 1
  end
  return true
end)
upvalue(OnActiveUnitPlayer, "spectateStep", function(current, readOnly, incoming)
  assert(readOnly and not incoming and frame >= 1)
  spectate(current, readOnly, incoming)
  assert(mode == INPUT_MODE_GAME_PLAY and cursor and not locked)
  event, preview = "SELECT_FREE_COORDINATE", true
end)
upvalue(OnActiveUnitPlayer, "order", function()
  if frame==0 then return "move", "8:10" end
  assert(frame==4 and mode==INPUT_MODE_NO_INPUT and exitReads==3)
  error("input-restored")
end)
local ok, failure = pcall(OnActiveUnitPlayer)
assert(not ok and failure:find("input-restored",1,true), failure)
assert(visualFrames[0] and visualFrames[1] and not visualFrames[2] and not visualFrames[3] and visualFrames[4])
upvalue(OnActiveUnitPlayer, "replayVisuals", replay)
print("The battle loop stayed in observation while awaiting acknowledgement and local readback.")

local cleared = false
function PadClear()
  assert(mode == INPUT_MODE_NO_INPUT and not cursor)
  cleared = true
end
function OnEndActiveUnitTurn() error("guest must not run stock turn-end settlement") end
function GetCurrentActionBehaviour() return 0 end
local advanced = false
function UpdateChargeTime(name, behaviour)
  assert(name == "Serenoa" and behaviour == 0)
  assert(cleared and mode == INPUT_MODE_NO_INPUT and not cursor and locked)
  assert(attackContext==nil and not attackMode and not simulationOpen and sys_info[SysInfo.MESSAGE_COMMAND]=="" and playerUI==0)
  advanced = true
end
local selectedNext = false
function CheckNextActiveUnit(delay)
  assert(advanced and delay == 0.2)
  CheckAndGoInterruptActionByActiveUnitTurnStart()
  selectedNext = true
end
sys_info = {"Serenoa", "NO_OPTIONAL_EFFECT"}
attackContext = "Serenoa"
attackMode = false
simulationOpen = true
upvalue(OnActiveUnitPlayer, "snapshot", function()
  return {active="2-1", ready="1,2", winner=0, revision=7, ack=9}
end)
upvalue(OnActiveUnitPlayer, "render", function(_, advancingGuestScheduler)
  assert(advancingGuestScheduler and mode == INPUT_MODE_NO_INPUT and locked and not cursor,
    "guest turn catch-up must lock input and defer Cover repair")
  return true
end)
OnActiveUnitPlayer()
assert(cleared and selectedNext and turnStartInterrupts == 0)
TSModTitlePvPActive = false
CheckAndGoInterruptActionByActiveUnitTurnStart()
assert(turnStartInterrupts == 1)
TSModTitlePvPActive = true
print("Guest catch-up advances the native clock and skips stock turn-end and turn-start settlement.")
local facing = upvalue(upvalue(order, "standby"), "chooseFacing")
local cursorPosition = {X=8, Y=10}
function GetBattleCursorMapCoordinate() return cursorPosition end
function MoveBattleCursor(x, y) cursorPosition = {X=x, Y=y} end
function WaitFrame() end
function SYS_WaitRefreshDangerArea() assert(locked and not attackContext); return true end
function ChangeBattleUnitRotateMode()
  assert(locked and not attackContext and cursorPosition.X == 9 and cursorPosition.Y == 10)
  return true
end
function SetSelectedDirection(name) assert(name == "Serenoa") end
CHAR_DIR_NORTH = 0
function GetActorDirectionOnMap() return CHAR_DIR_NORTH end
upvalue(facing, "awaitInput", function() return "UNIT_WORK_END" end)
attackContext = "Serenoa"
assert(facing({}, "Serenoa") == "north")
assert(locked and not cursor)
sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "Roland"
assert(facing({}, "Serenoa") == nil)
sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "Serenoa"
upvalue(facing, "awaitInput", function()
  sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "Roland"
  return "UNIT_WORK_END"
end)
function SetSelectedDirection() error("a stale rotation must not commit") end
assert(facing({}, "Serenoa") == nil and locked and not cursor)
sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "Serenoa"
function SetSelectedDirection(name) assert(name == "Serenoa") end
upvalue(facing, "awaitInput", function() return "UNIT_WORK_END" end)
local usedFreeAction
function SetUsedNotEndAction(name, used)
  assert(name == "Serenoa")
  usedFreeAction = used
end
local selectCommand = upvalue(order, "selectNativeCommand")
local clearCell = ClearCellInfo
local resetAttack = ResetCurrentAttackCommand
local cellClears = 0
function ClearCellInfo() cellClears = cellClears + 1; clearCell() end
function BattleActionPanelReset() end
function OpenBattleCommandMenu() return "UNIT_STANDBY" end
function ResetCurrentAttackCommand(name) assert(name == "Serenoa" and not simulationOpen) end
attackContext, simulationOpen = "Serenoa", true
local nextOrder, nextFacing = selectCommand({revision=8, freeActionUsed=true}, "Serenoa")
assert(nextOrder == "wait" and nextFacing == "north" and cellClears == 1 and usedFreeAction)
assert(locked and not cursor and not simulationOpen and not attackContext)
function OpenBattleCommandMenu() return "MENU_CANCEL" end
assert(selectCommand({revision=9, active="1-1", previewCell="8:10"}, "Serenoa") == "cancel_move_preview")
assert(selectCommand({revision=9, active="1-1", undoMove=true}, "Serenoa") == "undo_move")
assert(selectCommand({revision=10, active="1-1", undoMove=false}, "Serenoa") == nil)
assert(not usedFreeAction)
print("Right click requests undo only while the host snapshot permits it.")
ClearCellInfo = clearCell
ResetCurrentAttackCommand = resetAttack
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

local probeInventory = upvalue(OnActiveUnitPlayer, "probeBattleInventory")
local inventory = {[0]=0, [1]=10}
local writes = {}
function GetStatusEffectCount(query)
  if query == "@I:" then return -1 end
  local readTeam = query:match("^@IR([01]):ITEM_BATTLE_HEAL_HP_REGULAR$")
  if readTeam then return inventory[tonumber(readTeam)] end
  local writeTeam, count = query:match("^@IW([01])(%d%d):ITEM_BATTLE_HEAL_HP_REGULAR$")
  assert(writeTeam and count)
  local team, desired = tonumber(writeTeam), tonumber(count)
  inventory[team] = desired
  writes[#writes + 1] = writeTeam .. ":" .. desired
  return desired
end
assert(probeInventory())
assert(inventory[0] == 0 and inventory[1] == 10)
assert(table.concat(writes, ",") == "0:1,1:11,0:1,0:0,1:10")
local originalInventoryQuery = GetStatusEffectCount
function GetStatusEffectCount(query)
  local result = originalInventoryQuery(query)
  if query == "@IW111:ITEM_BATTLE_HEAL_HP_REGULAR" then return -2 end
  return result
end
assert(not probeInventory())
assert(inventory[0] == 0 and inventory[1] == 10)
print("The inventory probe restores both baselines after a successful write or a failed readback.")

local syncInventory = upvalue(render, "syncInventory")
local nativeQuery = GetStatusEffectCount
local openedInventory, staleRead = 0, false
function GetStatusEffectCount(query)
  if query == "@I+" then openedInventory = openedInventory + 1; return -1 end
  if staleRead and query == "@IR0:ITEM_BATTLE_HEAL_HP_REGULAR" then return 10 end
  return nativeQuery(query)
end
local item = "ITEM_BATTLE_HEAL_HP_REGULAR"
local inventoryState = {active="2-1", inventory={{[item]=4}, {[item]=10}}}
setup.seat = 2
assert(syncInventory(inventoryState) and openedInventory == 1)
assert(inventory[0] == 10 and inventory[1] == 4)
inventoryState.inventory[2][item] = 0
staleRead = true
assert(not syncInventory(inventoryState))
staleRead = false
assert(syncInventory(inventoryState) and inventory[0] == 0 and openedInventory == 1)
setup.seat = 1
assert(not syncInventory(inventoryState) and inventory[0] == 0 and inventory[1] == 4)
print("The guest requires native inventory readback and the active host never rewrites a count.")

-- Keep publishing stale lobby snapshots after submission, as the file bridge may do.
local frame, dialogs, submissions, browsing
local lobbyFinished = {}
local clearTurn = upvalue(OnActiveUnitPlayer, "clearPlayerTurn", function() end)
upvalue(OnActiveUnitPlayer, "openBattleMenus", function() end)
upvalue(OnActiveUnitPlayer, "spectateStep", function(state, readOnly)
  assert(state.active == "0-0" and readOnly and frame >= 4 and frame <= 6)
  spectate(state, readOnly)
  assert(mode == INPUT_MODE_GAME_PLAY and cursor and not locked)
  browsing = browsing + 1
end)
upvalue(OnActiveUnitPlayer, "waitingForGuestOrder", function() return false end)
upvalue(OnActiveUnitPlayer, "render", function() return frame > 1 end)
upvalue(OnActiveUnitPlayer, "snapshot", function()
  frame = frame + 1
  assert(frame <= 7)
  return {active="0-0", ready=frame >= 6 and tostring(setup.seat) or "",
    winner=frame == 7 and setup.seat or 0, revision=20 + frame}
end)
upvalue(OnActiveUnitPlayer, "submitOrder", function(_, action)
  assert(action == "ready" and (frame == 2 or frame == 3))
  submissions = submissions + 1
  return frame == 3
end)
function TSModPvpInitializePlayerCommand() end
function RefreshBattleStatusTargetInfo() end
function DoMessageDialogChoice(_, accept, decline)
  assert(accept == "Ready" and decline == "Exit" and (frame == 2 or frame == 3))
  dialogs = dialogs + 1
  return 0
end
function TSModTitlePvPFinish(message)
  assert(frame == 7 and message == "Steam PvP: Victory")
  error(lobbyFinished)
end
function Wait() end
for seat = 1, 2 do
  setup.seat = seat
  frame, dialogs, submissions, browsing = 0, 0, 0, 0
  local ok, result = pcall(OnActiveUnitPlayer)
  assert(not ok and result == lobbyFinished, tostring(result))
  assert(dialogs == 2 and submissions == 2 and browsing == 3)
end
print("Both seats wait for lobby alignment, retry a failed write, and suppress prompts after Ready is sent.")
upvalue(OnActiveUnitPlayer, "clearPlayerTurn", clearTurn)

local recoveryTick = 0
local reportedRevision = {61, false, 60, 62, 62}
local readbacks = 0
upvalue(OnActiveUnitPlayer, "spectateStep", function(state, readOnly, incoming)
  if recoveryTick == 2 or recoveryTick == 3 then assert(not state and readOnly) end
  spectate(state, readOnly, incoming)
  assert(mode == INPUT_MODE_GAME_PLAY and cursor and not locked)
end)
upvalue(OnActiveUnitPlayer, "snapshot", function()
  recoveryTick = recoveryTick + 1
  local rev = reportedRevision[recoveryTick]
  if rev then
    return {active=recoveryTick == 1 and "1-1" or "2-1", ready="12", winner=0, revision=rev}
  end
end)
upvalue(OnActiveUnitPlayer, "render", function(state)
  assert(recoveryTick ~= 2 and recoveryTick ~= 3, "missing and stale snapshots must not reach native readback")
  readbacks = readbacks + 1
  return state.revision == 62 and readbacks >= 3
end)
upvalue(OnActiveUnitPlayer, "order", function()
  assert(recoveryTick == 5 and readbacks == 4 and mode == INPUT_MODE_NO_INPUT and not cursor and locked)
  error(lobbyFinished)
end)
sys_info = {upvalue(OnActiveUnitPlayer, "steamActors")["2-1"].name, ""}
function Wait() assert(recoveryTick < 5) end
function UpdateChargeTime() error("recovery must not advance an already aligned actor") end
local recoveryOK, recoveryResult = pcall(OnActiveUnitPlayer)
assert(not recoveryOK and recoveryResult == lobbyFinished, tostring(recoveryResult))
print("Guest skips a missing and a stale snapshot and only restores input after readback succeeds.")

local earlyTurn = {
  active="2-1", ready="12", winner=0, revision=71, schedule=3,
  preCTTurn=70, preCTRevision=71, preCTWords="test", units={}
}
local syncPreTurn = upvalue(OnActiveUnitPlayer, "syncGuestPreTurnCharge")
local recovery = upvalue(syncPreTurn, "guestHandoff")
local chargeWrites, earlySteps = 0, 0
recovery.ctTurn = 70
upvalue(syncPreTurn, "applyGuestCharge", function()
  chargeWrites = chargeWrites + 1
  return function() end, 1
end)
function GetStatusEffectCount(query)
  assert(query == "@CT:")
  return -1
end
local buffsAligned = false
upvalue(OnActiveUnitPlayer, "render", function()
  return buffsAligned
end)
upvalue(OnActiveUnitPlayer, "snapshot", function() return earlyTurn end)
function UpdateChargeTime(name, behaviour)
  assert(buffsAligned and name == sys_info[SysInfo.BATTLE_ACTIVE_UNIT] and behaviour == 3)
  assert(mode == INPUT_MODE_NO_INPUT and not cursor and locked)
  assert(chargeWrites == 1 and recovery.ctTurn == nil)
  earlySteps = earlySteps + 1
end
function CheckNextActiveUnit(delay) assert(delay == 0.2 and earlySteps == 1) end
function Wait()
  assert(chargeWrites == 0 and earlySteps == 0)
  buffsAligned = true
end
OnActiveUnitPlayer()
assert(earlySteps == 1)
function Wait() error(lobbyFinished) end
local earlyOK, earlyResult = pcall(OnActiveUnitPlayer)
assert(not earlyOK and earlyResult == lobbyFinished and earlySteps == 1)
print("An anchored ordinary turn waits for buffs, applies the pre-turn CT, and advances once with the host behaviour.")

local realTime = os.time
local now = 100
os.time = function() return now end
upvalue(OnActiveUnitPlayer, "snapshot", function()
  return {active="2-1", ready="12", winner=0, revision=80 + now - 100}
end)
upvalue(OnActiveUnitPlayer, "render", function() return false end)
upvalue(OnActiveUnitPlayer, "order", function() error("guest input opened before handoff") end)
sys_info = {"Serenoa", ""}
function Wait() now = now + 10; assert(now <= 130) end
function TSModTitlePvPFinish(message)
  assert(now == 130 and message == "Steam PvP: guest handoff synchronization timed out")
  error(lobbyFinished)
end
local ok, result = pcall(OnActiveUnitPlayer)
os.time = realTime
assert(not ok and result == lobbyFinished, tostring(result))
print("A stalled guest handoff times out as a local synchronization error.")
"""

PROJECTILE_SETUP = r"""
local setup = {map={battlefield={["8:11"]=true, ["9:11"]=true}}}
local projectileAssets = {net={asset="PROJ_NETLAUNCHER", speed=0}}
local projectileVariants = {[147]={cueDelay=0.5}}
local now, launched, impacts = 10, 0, 0
os.clock = function() return now end
function GetMapGridPosition(x, y)
  return {X=x*100, Y=y*100, Z=50}
end
function LaunchProjectile(tag, asset, origin, aim, arc, time, speed, persist)
  assert(tag == "" and asset == "PROJ_NETLAUNCHER" and not persist)
  assert(origin.X == 800 and aim.X == 900 and aim.Z == 140 and aim.Y == 1100)
  assert(arc == 25 and time == 0.5 and speed == 1)
  launched = launched + 1
end
function log() end
"""

PROJECTILE_CHECK = r"""
local function onImpact(state)
  assert(state.revision == 41)
  impacts = impacts + 1
end
assert(not projectileReplay.launch({parameter="unknown"}, "8:11", "9:11", 147, 40, onImpact))
assert(not projectileReplay.launch({parameter="net"}, "8:11", "9:11", 148, 40, onImpact))
assert(not projectileReplay.launch({parameter="net"}, "8:11", "8:11", 147, 40, onImpact))
assert(not projectileReplay.launch({parameter="net"}, "8:11", "7:11", 147, 40, onImpact))
assert(projectileReplay.launch({parameter="net"}, "8:11", "9:11", 147, 40, onImpact))
assert(launched == 1)
projectileReplay.update({revision=41})
assert(impacts == 0)
now = 10.5
projectileReplay.update({revision=41})
projectileReplay.update({revision=41})
assert(impacts == 1)
assert(projectileReplay.launch({parameter="net"}, "8:11", "9:11", 147, 40, onImpact))
now = 11
projectileReplay.update({revision=43})
assert(launched == 2 and impacts == 1)
print("Guest projectile uses validated world cells and fires its deferred impact once.")
"""


if __name__ == "__main__":
    lua = (MOD / "src" / "steam_match.lua").read_text(encoding="utf-8")
    ids = "local nativeBuffIds = {" + ", ".join(f'"{name}"' for name in BUFF_IDS) + "}\n"
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=(ids + "local originalCopyFlags = {BATTLE_ABILITY_POWER_SHOOT=true}\n"
                          + SETUP + lua + CHECK).encode("utf-8"), check=True)
    projectile = (MOD / "src" / "projectile_replay.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=(PROJECTILE_SETUP + projectile + PROJECTILE_CHECK).encode("utf-8"), check=True)
