"""Check that roster weapon abilities are registered on live map units."""
import subprocess
from pathlib import Path


MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
SETUP = """
local spawned, special, upgrades = {}, {}, {}
local movement = {}
local seat = 1
SysInfo = {BATTLE_ACTIVE_UNIT = 1}
sys_info = {"Cordelia"}
function TSModPvpGetOwner(name) return name == "Cordelia" and seat or nil end
function ClearActiveUnitMoveableInfo() movement[#movement + 1] = "clear" end
function UpdateMoveCellInfo() movement[#movement + 1] = "refresh:" .. seat end
function ChangeBattleUnitMoveMode()
  movement[#movement + 1] = "move"
  return true
end
local hero = {master="Cordelia", weaponSkill="OVER_HEAL", weaponAbilities={"HP_UP"}, level=50}
local soldier = {master="Sword", param="SwordParam", level=50, weaponRank=1}
local offline = false
function readLaunch()
  return {map={level="hall", directions={"NORTH","NORTH"}}, teams={{hero},{soldier}},
    positions={{{9,7}},{{10,15}}}, facing={}, steam=not offline and "test" or nil, seat=1}
end
function GetLevelName() return "hall" end
function writeLaunch() end
function log() end
function TSModPvpReset() end
function TSModPvpRegisterUnit(name) assert(spawned[name]) end
function IsPartyIn() return true end
function ChangeUnitMasterClass() end
function LevelUpToTargetLevel() end
function LevelUpWeapon() end
function RankUpWeapon() end
function SpawnUnitByMasterUnit(name) spawned[name] = true end
function SpawnUnit(name) spawned[name] = true end
function LevelUpWeaponOnMapUnit(name) assert(spawned[name]) end
function AddWeaponSpecialAbility(name, ability)
  assert(spawned[name] and not special[name])
  special[name] = ability
end
function AddWeaponAbility(name, abilities)
  assert(spawned[name] and not upgrades[name])
  upgrades[name] = abilities[1]
end
function GetTeamId() return 1 end
function ChangeUnitFriendlyType() end
function SetupInitialChargeTimeOnMap() end
ClassBattle, ClassBattleBase, ClassBattlePreparation = {}, {}, {}
BattleSetupTemplateInstance = {}
ETeamIdTEAM_A, ETeamIdTEAM_B = 1, 2
"""
CHECK = """
ClassBattle:SpawnUnit_Implementation()
assert(special.Cordelia == "OVER_HEAL" and upgrades.Cordelia == "HP_UP")
assert(spawned.PVP2_A and not special.PVP2_A and not upgrades.PVP2_A)
print("Weapon special and upgrades are applied after native map-unit spawn.")
"""


MOVE = """
assert(ChangeBattleUnitMoveMode())
seat = 2
assert(ChangeBattleUnitMoveMode())
sys_info[SysInfo.BATTLE_ACTIVE_UNIT] = "IceWall"
assert(ChangeBattleUnitMoveMode())
assert(table.concat(movement, ",") == "clear,refresh:1,move,clear,refresh:2,move,move")
print("Offline movement refreshes the active unit before entering native movement selection.")
"""

DUPLICATE = """
local parameter
function SpawnUnit(name, master, value) spawned[name] = true; parameter = value end
ClassBattle:SpawnUnit_Implementation()
assert(spawned.PVP1_A and spawned.PVP2_A and not spawned.Cordelia)
assert(parameter == "MirrorParam")
assert(special.PVP1_A == "OVER_HEAL" and special.PVP2_A == "OVER_HEAL")
assert(upgrades.PVP1_A == "HP_UP" and upgrades.PVP2_A == "HP_UP")
print("A shared hero spawns once per side under its own map-unit name.")
"""


PROGRESSION = """
local sameMaster = {master=hero.master, weaponSkill=hero.weaponSkill, weaponAbilities=hero.weaponAbilities,
  level=27, configuredParam="MiddleParam"}
hero.level, hero.configuredParam = 1, "BaseParam"
local previousLaunch = readLaunch
function readLaunch()
  local setup = previousLaunch()
  setup.teams = {{hero}, {sameMaster}}
  return setup
end
local parameters, levels = {}, {}
function SpawnUnit(name, master, parameter)
  assert(master == hero.master)
  spawned[name], parameters[name] = true, parameter
end
function LevelUpToTargetLevel(name, level) levels[name] = level end
%s
ClassBattle:SpawnUnit_Implementation()
assert(parameters.PVP1_A == "BaseParam" and parameters.PVP2_A == "MiddleParam")
assert(levels.PVP1_A == 1 and levels.PVP2_A == 27)
assert(special.PVP1_A == "OVER_HEAL" and special.PVP2_A == "OVER_HEAL")
print("Mirrored heroes spawn at their own configured jobs and levels.")
"""

MIRROR_SETUP = """
local heroMirrorProbe = {master="Cordelia", parameter="MirrorParam"}
local position = {
  Cordelia={X=9,Y=7}, PVP2_A={X=10,Y=15},
}
local status = {Cordelia={Hp=300,Tp=1}, PVP2_A={Hp=300,Tp=1}}
local report
function SpawnUnit(name, master, parameter)
  assert(name == "PVP2_A" and master == "Cordelia" and parameter == "MirrorParam")
  spawned[name] = true
end
function GetActorMapGridLocation(name) return position[name] end
function GetUnitStatus(name) return status[name] end
function AddHP(name, delta) status[name].Hp = status[name].Hp + delta end
function AddTP(name, delta) status[name].Tp = status[name].Tp + delta end
function IsAcquiredAbility(name) return spawned[name] end
function log(line)
  if line:find("Hero mirror native readback", 1, true) then report = line end
end
"""

MIRROR_CHECK = """
ClassBattle:SpawnUnit_Implementation()
ClassBattle:PostSpawnUnit_Implementation()
assert(steamActors["1-1"].name == "Cordelia" and steamActors["2-1"].name == "PVP2_A")
assert(special.Cordelia == "OVER_HEAL" and special.PVP2_A == "OVER_HEAL")
assert(upgrades.Cordelia == "HP_UP" and upgrades.PVP2_A == "HP_UP")
assert(report and report:find("class=true,true independent=true restored=true", 1, true))
print("The experimental row selects a separate map instance and logs reversible HP/TP writes.")
"""


if __name__ == "__main__":
    script = (MOD / "src/arena.lua").read_text(encoding="utf-8")
    shared = SETUP.replace('weaponAbilities={"HP_UP"}, level=50}',
                           'weaponAbilities={"HP_UP"}, level=50, mirrorParam="MirrorParam"}')
    shared = shared.replace("teams={{hero},{soldier}}", "teams={{hero},{hero}}")
    for case in (SETUP + script + CHECK, SETUP + "\noffline = true\n" + script + MOVE,
                 shared + script + DUPLICATE, shared + MIRROR_SETUP + script + MIRROR_CHECK,
                 SETUP + PROGRESSION % script):
        subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"],
                       input=case.encode("utf-8"), check=True)
