"""Check that roster weapon abilities are registered on live map units."""
import subprocess
from pathlib import Path


MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
SETUP = """
local spawned, special, upgrades = {}, {}, {}
local hero = {master="Cordelia", weaponSkill="OVER_HEAL", weaponAbilities={"HP_UP"}, level=50}
local soldier = {master="Sword", param="SwordParam", level=50, weaponRank=1}
function readLaunch()
  return {map={level="hall", directions={"NORTH","NORTH"}}, teams={{hero},{soldier}},
    positions={{{9,7}},{{10,15}}}, facing={}, steam="test", seat=1}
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


if __name__ == "__main__":
    script = (MOD / "src/arena.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"],
                   input=(SETUP + script + CHECK).encode("utf-8"), check=True)
