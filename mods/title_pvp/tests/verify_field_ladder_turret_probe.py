"""Exercise the offline ladder and turret observers against the stock callback order."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]

SETUP = r"""
local setup = {steam = true}
TSModTitlePvPActive = true
SysInfo = {BATTLE_ACTIVE_UNIT = 1}
sys_info = {"Jens"}
local marker = "trace"
local messages, casts = {}, 0
local target = {X = 4, Y = 7, Z = 2}
local reservation = {X = 5, Y = 7, Z = 5}
local units, gimmicks = {"Jens", "enemy"}, {}
local positions = {Jens = {X = 4, Y = 7, Z = 1}}
local status = {Jens = {Tp = 12}, enemy = {Hp = 100}}
local sources = {"Turret001", "Jens", "Turret002"}
local shot = 0
local breaking = false

local function readLine(name)
  assert(name == "TSMod_TitlePvP.effects-probe")
  return marker
end

local function log(message) messages[#messages + 1] = message end
function GetAttackTargetCoordinate() return target end
function GetReservedMoveTargetCoordinate() return reservation end
function GetActorMapGridLocation(actor) return positions[actor] end
function GetActorDirectionOnMap() return 3 end
function GetUnitStatus(actor) return status[actor] end
function GetTeamId() return 1 end
function GetUnitNameListAllIncludeDecoyAndTurret() return units end
function GetMapGimmickNameListAll() return gimmicks end
function GetUnitGopId(actor)
  return actor == "Turret001" and "UNIT_MASTER_OBJ_TURRET" or actor
end

function BeginPlaySequenceForBattle(actor, sequence, category, skill, sentinel)
  assert(actor == "Jens" and sequence == 77 and category == 2 and sentinel == "forwarded")
  casts = casts + 1
  status.Jens.Tp = status.Jens.Tp - 1
  if skill == "BATTLE_ABILITY_TURRET" then
    units = {"Jens", "enemy", "Turret001"}
    gimmicks = {"Turret001"}
    positions.Turret001 = target
    status.Turret001 = {Hp = 20}
  elseif skill == "BATTLE_ABILITY_LADDER" and target.X == 9 then
    return -1, nil, "cast"
  end
  return 0, nil, "cast"
end
local originalCast = BeginPlaySequenceForBattle

function ExecUnitMove(sentinel)
  assert(sentinel == "move")
  return true, nil, "moving"
end

function TriggerUnitMoveEndEvent(actor, sentinel)
  assert(actor == "Jens" and sentinel == "end")
  return false, "ended"
end

function GetAutoAttackDefenderInfo() return {{Id = "enemy"}}, "queued" end
function PlayInterruptAction()
  shot = shot + 1
  if shot < 3 then status.enemy.Hp = status.enemy.Hp - 10 end
  return "playing"
end
function GetSequenceCurrentActiveUnit() return {sources[shot]}, "active" end
function EndWorkingInterruptAction() return "ended" end
function DamageUnitsTrigger(actor, damages)
  assert(actor == "Jens" and type(damages) == "table")
  return "damage", shot
end
function AutoAttackImpl(actor)
  for _ = 1, 3 do
    local defenders, queued = GetAutoAttackDefenderInfo()
    assert(defenders[1].Id == "enemy" and queued == "queued")
    assert(PlayInterruptAction() == "playing")
    local actors, active = GetSequenceCurrentActiveUnit()
    assert(actors[1] == sources[shot] and active == "active")
    assert(EndWorkingInterruptAction() == "ended")
    local damage, index = DamageUnitsTrigger(actor, shot == 3 and {} or {enemy = {}})
    assert(damage == "damage" and index == shot)
  end
  return nil, 23
end

function IsTurretBreak() return breaking, 25 end
function CheckAndGoInterruptActionByTurnEnd(actor)
  local _, result = AutoAttackImpl(actor)
  assert(result == 23)
  local broken, sentinel = IsTurretBreak()
  assert(broken and sentinel == 25)
  units, gimmicks = {"Jens", "enemy"}, {}
  return 42
end

local function find(fragment)
  for _, message in ipairs(messages) do
    if message:find(fragment, 1, true) then return message end
  end
end
"""

CHECK = r"""
local function cast(skill, expected)
  local result, missing, sentinel = BeginPlaySequenceForBattle("Jens", 77, 2, skill, "forwarded")
  assert(result == expected and missing == nil and sentinel == "cast")
end

cast("OTHER_SKILL", 0)
assert(#messages == 1 and find("ladder/turret probe ready"))
cast("BATTLE_ABILITY_LADDER", 0)
target = {X = 5, Y = 7, Z = 3}
cast("BATTLE_ABILITY_LADDER_2", 0)
target = {X = 9, Y = 7, Z = 4}
cast("BATTLE_ABILITY_LADDER", -1)
target = {X = 6, Y = 7, Z = 4}
cast("BATTLE_ABILITY_LADDER", 0)
assert(find("target=4:7:2 result=0 tp=11->10 previousCastTarget=-"))
assert(find("target=5:7:3 result=0 tp=10->9 previousCastTarget=-"))
assert(find("target=9:7:4 result=-1 tp=9->8 previousCastTarget=4:7:2"))
assert(find("target=6:7:4 result=0 tp=8->7 previousCastTarget=4:7:2"))

local ok, missing, sentinel = ExecUnitMove("move")
assert(ok == true and missing == nil and sentinel == "moving")
positions.Jens = reservation
local ended, ending = TriggerUnitMoveEndEvent("Jens", "end")
assert(ended == false and ending == "ended")
assert(find("ladder movement actor=Jens start=4:7:1 reserved=5:7:5 actual=5:7:5 execResult=true"))

cast("BATTLE_ABILITY_TURRET", 0)
target = {X = 7, Y = 7, Z = 4}
cast("BATTLE_ABILITY_TURRET", 0)
assert(find("turret before cast=5 units=ok gimmicks=ok actors=[]"))
assert(find("turret before cast=6 units=ok gimmicks=ok actors=[Turret001@6:7:4"))
assert(find("actors=[Turret001@7:7:4 master=UNIT_MASTER_OBJ_TURRET hp=20 team=1 facing=3 in=unit+gimmick]"))
assert(casts == 7)

breaking = true
assert(CheckAndGoInterruptActionByTurnEnd("Jens") == 42)
assert(find("turret auto-shot source=Turret001 active=Jens phase=turn-end targets=[enemy:damage-entry:hp=100->90]"))
assert(find("turret auto-shot source=Turret002 active=Jens phase=turn-end targets=[enemy:queued-defender:hp=80->80]"))
assert(not find("turret auto-shot source=Jens"))
assert(find("turret after-break phase=turn-end units=ok gimmicks=ok actors=[]"))
"""


def main():
    probe = (MOD / "src/field_ladder_turret_probe.lua").read_text(encoding="utf-8")
    program = "\n".join([
        SETUP,
        probe,
        "assert(#messages == 0 and BeginPlaySequenceForBattle == originalCast)",
        "setup.steam, marker = nil, 'off'",
        probe,
        "assert(#messages == 0 and BeginPlaySequenceForBattle == originalCast)",
        "marker = 'trace'",
        probe,
        CHECK,
    ])
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"], input=program, text=True, check=True)
    print("Field ladder and turret probe verified with Lua 5.1")


if __name__ == "__main__":
    main()
