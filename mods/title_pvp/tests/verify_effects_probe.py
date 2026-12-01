"""Exercise the optional selection, charge, and status probe with Lua 5.1."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]

SETUP = """
local maps = {arena = {}}
local setup = {map = maps.arena}
local effectProbeBoards = {arena = {"1:0"}}
local messages = {}
TSModTitlePvPActive = true
SysInfo = {BATTLE_ACTIVE_UNIT = 1}
sys_info = {"caster"}
EStatusEffectCHARGING = 4
EStatusEffectPOISON = 6
EStatusEffectMAX = 100
local status, hp = nil, 100
local mode, event, cursorX, reads = nil, nil, 1, 0
local ghost, reactionReady, autoCalls = false, true, 0
function ChangeAttackTargetMoveMode() mode = "move"; return 5 end
function ChangeAttackTargetRotateMode() mode = "rotate"; return 6 end
function ChangeAttackTargetRotateTrapMode() mode = "trap-rotate"; return 8 end
function IsValidActor(name) return name == "GHOST_TRAP" and ghost end
function GetActorDirectionOnMap(name) assert(name == "GHOST_TRAP"); return 5 end
function GetAttackTargetCoordinate() return {X = 1, Y = 0} end
function GetBattleCursorMapCoordinate() return {X = cursorX, Y = 0} end
function GetReservedMoveTargetCoordinate() return {X = 3, Y = 0} end
function PeekMessage()
  local result = event
  event = nil
  reads = reads + 1
  return result
end
function OnCancelClick() mode = nil; return 7 end
local function readLine(name)
  if name == "TSMod_TitlePvP.effects-probe" then return "trace" end
end
local function log(message) messages[#messages + 1] = message end
function IsBurning() return false end
function IsFreezing() return false end
function GetUnitNameListAll() return {"caster"} end
function IsBattleUnitDead() return false end
function GetUnitStatus() return {Hp = hp, Tp = 3} end
function GetActorMapGridLocation() return {X = 1, Y = 0} end
function GetStatusEffectCount(name)
  if name == "@P:" then return -1 end
  if name == "@P:caster" then return 3 end
  return status and 1 or 0
end
function IsStatusEffectTriggered(_, id)
  assert(id ~= EStatusEffectMAX)
  return id == status
end
function BeginPlaySequenceCTForBattle(skill) assert(skill == "SUNFALL"); return 1 end
function RegistDelayAbility() status = EStatusEffectCHARGING; return 2 end
function BeginDelayedAttack() return {AbilityId = "SUNFALL", AttackId = "FIRE"} end
function OnActiveAbility()
  assert(BeginDelayedAttack().AttackId == "FIRE")
  status, hp = EStatusEffectPOISON, 80
  return 3
end
function PlayCounterSequence()
  local result = reactionReady
  reactionReady = false
  return result
end
function PlayPursuitSequence() return false end
function AutoAttackImpl(active)
  assert(active == "")
  autoCalls = autoCalls + 1
  hp = hp - 10
  assert(PlayCounterSequence() == true)
  assert(PlayCounterSequence() == false)
  assert(PlayPursuitSequence() == false)
  return 9
end
function CheckAndGoInterruptActionByPreStartActiveUnit() return AutoAttackImpl("") end
function OnPreStartActiveUnitCommandSelect()
  status = nil
  assert(CheckAndGoInterruptActionByPreStartActiveUnit() == 9)
  return 4
end
"""

CHECK = r"""
assert(BeginPlaySequenceCTForBattle("SUNFALL") == 1)
assert(RegistDelayAbility("caster") == 2)
assert(OnActiveAbility() == 3)
assert(OnPreStartActiveUnitCommandSelect() == 4)
assert(autoCalls == 1)
assert(ChangeAttackTargetMoveMode() == 5 and mode == "move")
cursorX = 2
assert(PeekMessage() == nil)
event = "UNIT_WORK_END"
assert(PeekMessage() == "UNIT_WORK_END" and event == nil)
assert(ChangeAttackTargetRotateMode() == 6 and mode == "rotate")
event = "UNIT_WORK_CANCEL"
assert(PeekMessage() == "UNIT_WORK_CANCEL")
assert(ChangeAttackTargetMoveMode() == 5)
assert(OnCancelClick() == 7 and mode == nil)
event = "UNIT_WORK_END"
assert(PeekMessage() == "UNIT_WORK_END" and reads == 4)
ghost = true
assert(ChangeAttackTargetRotateTrapMode() == 8 and mode == "trap-rotate")
event = "UNIT_WORK_END"
assert(PeekMessage() == "UNIT_WORK_END" and reads == 5)
local logText = table.concat(messages, "\n")
assert(logText:find("charge pose skill=SUNFALL", 1, true))
assert(logText:find("statuses=CHARGING", 1, true))
assert(logText:find("charge triggered skill=SUNFALL attack=FIRE", 1, true))
assert(logText:find("statuses=POISON:3", 1, true))
assert(logText:find("hp=70 tp=3 statusCount=0 statuses=-", 1, true))
assert(logText:find("optional move entered active=caster initial=1:0 cursor=1:0", 1, true))
local committed = "optional move UNIT_WORK_END active=caster initial=1:0 cursor=2:0 reservedMove=3:0"
local first = assert(logText:find(committed, 1, true))
assert(not logText:find(committed, first + #committed, true))
assert(logText:find("optional rotate UNIT_WORK_CANCEL", 1, true))
assert(logText:find("optional move OnCancelClick", 1, true))
assert(logText:match("optional trap%-rotate UNIT_WORK_END [^\n]+ preview=1:0 previewFacing=5"))
assert(logText:match("interrupt %d+ phase=before%-turn%-input active= units | [^\n]+hp=70"))
local counter = "reaction counter phase=before-turn-input"
local hit = assert(logText:find(counter, 1, true))
assert(not logText:find(counter, hit + #counter, true))
assert(not logText:find("reaction pursuit", 1, true))
print("Probe preserved native input and observed trap preview, queued reactions, charge and status changes.")
"""

CALLBACK = """
local modes = {}
TSModTitlePvPActive = true
TSModTitlePvPNetwork = true
SysInfo = {BATTLE_ACTIVE_UNIT = 1, BATTLE_ACTIVE_UNIT_TYPE = 2}
UNIT_PLAYER, UNIT_AI, UNIT_ABILITY = 0, 1, 2
sys_info = {"caster", UNIT_ABILITY}
function OnActiveUnit()
  modes[#modes + 1] = sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE]
end
"""

WALL_SETUP = r"""
local mode, wall, damageCalls, clears = "ignored", nil, 0, 0
local oldReadLine = readLine
local function readLine(name)
  if name == "TSMod_TitlePvP.effects-replay" then return "wallcycle 1:0" end
  return oldReadLine(name)
end
io.open = function() return {close = function() end} end
function OnActiveUnitPlayer() end
function Wait() end
function IsValidActor() return wall ~= nil end
function GetUnitStatus() return wall or {Hp=100} end
function GetActorNameOnMapGrid() return wall and "TSMOD_WALL_PROBE" end
function GetActorDirectionOnMap() return 0 end
local function align(_, desired)
  if not desired.PROBE then
    clears, wall = clears + 1, nil
    return true
  end
  if mode == "spawn-fails" then return false end
  wall = {Hp=50}
  return true
end
local fieldObjects = {observeGimmicks=function() return {} end, align=align, wallMirror=function()
  return {read=function() return {PROBE={hp=wall.Hp, facing=0}} end}
end}
function AddHP(name, amount)
  assert(name == "TSMOD_WALL_PROBE" and amount == -25 and wall.Hp == 50)
  if mode == "accepted" then wall.Hp = wall.Hp + amount end
  if mode == "different-hp" then wall.Hp = 40 end
end
function ApplyDamage(name, amount)
  assert(name == "TSMOD_WALL_PROBE" and amount == 25 and wall.Hp == 50)
  damageCalls, wall.Hp = damageCalls + 1, wall.Hp - amount
end
"""

CHECK_WALL = r"""
OnActiveUnitPlayer()
local logs = table.concat(messages, "\n")
assert(logs:find("AddHP cell=1:0 aligned=false actor=true occupant=TSMOD_WALL_PROBE hp=50", 1, true))
assert(logs:find("ApplyDamage cell=1:0 aligned=true actor=true occupant=TSMOD_WALL_PROBE hp=25", 1, true))
for _, scenario in ipairs({"accepted", "different-hp", "spawn-fails"}) do
  mode = scenario
  OnActiveUnitPlayer()
end
assert(damageCalls == 1 and clears == 4 and not wall)
print("Wall damage probe compares writers only when AddHP leaves the registered wall at 50 HP.")
"""

CHECK_CALLBACK = """
TSModPvpRegisterUnit("caster", 2)
OnActiveUnit()
sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE] = UNIT_AI
OnActiveUnit()
assert(#modes == 2 and modes[1] == UNIT_ABILITY and modes[2] == UNIT_PLAYER)
print("PvP kept the original delayed ability callback and redirected ordinary AI turns.")
"""

if __name__ == "__main__":
    lua = (MOD / "src" / "effects_probe.lua").read_text(encoding="utf-8")
    battle = (ROOT / "mods/tavern_pvp/src/battlebase_append.lua").read_text(encoding="utf-8")
    for script in (SETUP + lua + CHECK, SETUP + WALL_SETUP + lua + CHECK_WALL,
                   CALLBACK + battle + CHECK_CALLBACK):
        subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                       input=script.encode("utf-8"), check=True)
