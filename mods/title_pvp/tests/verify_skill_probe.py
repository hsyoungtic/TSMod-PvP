"""Exercise the offline scripted skill probe with Lua 5.1."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]

SETUP = r"""
ATK_CAT_WEAPON, ATK_CAT_ABILITY = 0, 1
INPUT_MODE_ON_STAGE = 3
SysInfo = {BATTLE_ACTIVE_UNIT = 1, ATTACK_COMMAND_USED = 2, BATTLE_UNIT_TURN_ACTED = 3}
sys_info = {}
g_GameEnd = 0
TSModTitlePvPActive = true
EStatusEffectCOVER = 60
EStatusEffectCOVER_MASTER = 61
EStatusEffectMAX = 100

local fighterA = {master = "UNIT_MASTER_CH_P001", nativeSkills = {COVER_P001 = {
  commandId = "BATTLE_ABILITY_COVER_P001", parameter = "BATTLE_ATTACKPARAM_ABILITY_COVER_P001"}}}
local fighterB = {master = "UNIT_MASTER_CH_P002", nativeSkills = {}}
local fighterC = {master = "UNIT_MASTER_CH_P029", nativeSkills = {basic = {
  commandId = "basic", parameter = "BATTLE_ATTACKPARAM_WEAPON_SWORD"}}}
setup = {teams = {{fighterA, fighterB}, {fighterC}}}

local planText = "cast 1-1 COVER_P001 1:0\ncast 2-1 basic 3:3\n"
io.open = function(name)
  if name == "TSMod_TitlePvP.skill-cast" then
    return {read = function() return planText end, close = function() return true end}
  end
  return {read = function() return nil end, close = function() return true end}
end
local function readLine(name)
  if name == "TSMod_TitlePvP.skill-probe" then return "trace" end
end
local messages = {}
local function log(message) messages[#messages + 1] = message end
local calls = {}
local cursor, coverApplied = nil, false
local cells = {PVP1_A = {X = 0, Y = 0}, PVP1_B = {X = 1, Y = 0}, PVP2_A = {X = 5, Y = 5}}

function OnActiveUnitPlayer() calls[#calls + 1] = "normal" end
function OnPreStartActiveUnitCommandSelect() calls[#calls + 1] = "pre" end
function SetBattleCursorVisibility(value) calls[#calls + 1] = "vis" .. tostring(value) end
function SetActionInputMode() end
function SetBattleCursorMoveLock(value) assert(value == false) end
function OnStartUnitAction() calls[#calls + 1] = "action" end
function AttachBattleCursorToActiveUnit() calls[#calls + 1] = "attach" end
function SetCurrentAttackCommand(name, verb, category, id)
  assert(verb == "UNIT_ATTACK")
  calls[#calls + 1] = "command:" .. id .. ":" .. category
end
function ChangeBattleUnitAttackMode(category, id) calls[#calls + 1] = "mode:" .. id .. ":" .. category end
function MoveBattleCursor(x, y) cursor = {X = x, Y = y} end
function GetBattleCursorMapCoordinate() return cursor end
function DecideAITarget() return 0 end
function GetAttackTargetCoordinate() return cursor end
function PeekMessage() return "UNIT_WORK_END" end
function CheckAttackType() return {Type = "Instant"} end
function GetBattleSequenceIndex(parameter) assert(parameter); return 7 end
function OnStartLastAction() calls[#calls + 1] = "last" end
function ReflectAttackerUnitReservedDirection(name) calls[#calls + 1] = "reflect:" .. name end
function CloseMenuBattleAll() calls[#calls + 1] = "close" end
function SetLastUseAbilityId(name) calls[#calls + 1] = "use:" .. name end
function BeginPlaySequenceForBattle(name, index, category, id)
  calls[#calls + 1] = "begin:" .. id .. ":" .. index
  if id == "BATTLE_ABILITY_COVER_P001" then coverApplied = true end
end
function Wait() end
function CheckTrapAndSlipAfterAction() calls[#calls + 1] = "trap" end
function GetDamageInfo() return {} end
function GetMissDamageInfo() return {} end
function DamageUnitsTrigger() calls[#calls + 1] = "damage" end
function MissUnitsTrigger() calls[#calls + 1] = "miss" end
function CheckAndGoInterruptActionByActionEnd() calls[#calls + 1] = "endaction" end
function CheckAfterAttackSequenceTrigger() calls[#calls + 1] = "after" end
function TriggerUnitActionEndEvent() calls[#calls + 1] = "actionend" end
function UpdateEvaluationInfo() calls[#calls + 1] = "evaluation" end
function CheckBattleEndAndWork() calls[#calls + 1] = "battleend" end
function TriggerUnitSeriesTurnEndEvent() calls[#calls + 1] = "series" end
function CheckAndGoInterruptActionByTurnEnd() calls[#calls + 1] = "turnend" end
function OnEndActiveUnitTurn() calls[#calls + 1] = "endturn" end
function IsValidActor() return true end
function IsBattleUnitDead() return false end
function GetUnitStatus() return {Hp = 100, Tp = 5} end
function GetActorMapGridLocation(name) return cells[name] or {X = 0, Y = 0} end
function IsStatusEffectTriggered(name, id)
  if not coverApplied then return false end
  return (name == "PVP1_B" and id == EStatusEffectCOVER)
    or (name == "PVP1_A" and id == EStatusEffectCOVER_MASTER)
end
"""

CHECK = r"""
sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "PVP1_A"
OnActiveUnitPlayer()
local logs = table.concat(messages, "\n")
local function has(text) assert(logs:find(text, 1, true), text) end
has("PvP skill probe ready plan=2")
has("PvP skill probe begin cast 1-1 COVER_P001 1:0 active=PVP1_A")
has("PvP skill probe ok cast 1-1 COVER_P001 1:0")
has("PvP skill probe native cast 1-1 COVER_P001 1:0 sequence=7")
has("PVP1_B hp=100 tp=5 cell=1:0 status=- -> hp=100 tp=5 cell=1:0 status=COVER")
local joined = table.concat(calls, ",")
assert(joined:find("command:BATTLE_ABILITY_COVER_P001:1", 1, true))
assert(joined:find("begin:BATTLE_ABILITY_COVER_P001:7", 1, true))

local beforePass = #calls
sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "PVP1_B"
OnActiveUnitPlayer()
logs = table.concat(messages, "\n")
has("PvP skill probe auto pass active=PVP1_B")
assert(calls[#calls] == "endturn" and #calls > beforePass)

sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "PVP2_A"
OnActiveUnitPlayer()
logs = table.concat(messages, "\n")
has("PvP skill probe begin cast 2-1 basic 3:3 active=PVP2_A")
joined = table.concat(calls, ",")
assert(joined:find("command:basic:0", 1, true))

sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "PVP1_A"
OnActiveUnitPlayer()
assert(calls[#calls] == "normal")
print("Skill probe auto-cast, auto-pass and normal fallback verified.")
"""

if __name__ == "__main__":
    lua = (MOD / "src" / "skill_probe.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=(SETUP + lua + CHECK).encode("utf-8"), check=True)
