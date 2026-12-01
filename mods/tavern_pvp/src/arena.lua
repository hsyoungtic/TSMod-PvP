local function arenaTrace(step)
  pcall(function()
    local log = io.open("TSMod_PvP_trace.txt", "a")
    if log then log:write(step, "\n"); log:close() end
  end)
end
arenaTrace("Arena script loaded")
require("Src/Newera_Handling/Scenario/CommonDef/CharIdDef")
require("Src/Newera_Handling/Scenario/CommonDef/BattleUnitParamId")
require("Src/Newera_Handling/Scenario/CommonDef/ClassBattleBase")
require("Src/Newera_Handling/Scenario/CommonDef/ClassBattlePreparation")

local title = "TEXT_QUEST_TSMOD_TAVERN_PVP_TITLE"
local units = {
  {name = "SWORD", class = "M011_SLD_B_SWD", x = 9},
  {name = "SPEAR", class = "M012_SLD_B_SLD", x = 7},
  {name = "BOW", class = "M011_SLD_B_BOW", x = 11},
}

BattleTemplateInstance:OverrideSetting({
  MapCfgGopId = "BATTLE_MAPCFG_SQ01_01",
  BattleFieldTextId = title,
  CameraEffectCoordinateStart = {X = 9, Y = 7},
  CameraEffectCoordinateEnd = {X = 9, Y = 14},
  InitialBGM = "BGM_M08_SYS_NEGOTIATION",
  bUseResultBGM = false,
})

function ClassBattle:SetupInitialPositionAndUnit_Implementation()
  arenaTrace('setup positions')
  -- One preview slot lets the native briefing proceed. Both finished squads
  -- are instantiated from temporary NPC templates when the fight starts.
  AddInitialPosition(9, 15, CHAR_DIR_WEST)
end

function ClassBattle:SetupEventTriggers_Implementation()
end

function ClassBattle:PreStartBattle_Implementation()
end

local prepareCampaignUnits = SpawnInitialUnits
function SpawnInitialUnits(...)
  if GetCurrentQuestInfoId() ~= "QUEST_INFO_TSMOD_TAVERN_PVP" then
    return prepareCampaignUnits(...)
  end
end

function ClassBattle:SpawnEnemyAndNeutralUnit_Implementation()
  arenaTrace('start spawning')
  if TSModPvpReset then TSModPvpReset() end
  for player = 1, 2 do
    local direction = player == 1 and CHAR_DIR_WEST or CHAR_DIR_EAST
    for _, unit in ipairs(units) do
      local x = player == 1 and unit.x or 18 - unit.x
      local y = player == 1 and (unit.name == "BOW" and 16 or 15) or (unit.name == "BOW" and 6 or 7)
      local name = "PVP" .. player .. "_" .. unit.name
      SpawnUnit(name, "UNIT_MASTER_CH_" .. unit.class, "BATTLE_UNITPARAM_CH_" .. unit.class, x, y, direction, 0, 0)
      LevelUpToTargetLevel(name, 5)
      LevelUpWeaponOnMapUnit(name, 1)
      if player == 1 then ChangeUnitFriendlyType(name, true) end
    end
  end
  arenaTrace('six spawned')
  SetupInitialChargeTimeOnMap()
end

function ClassBattle:SpawnUnit_Implementation()
  self:SpawnEnemyAndNeutralUnit_Implementation()
end

local faithByDeployment = AddFaithByRecommendedUnits
function AddFaithByRecommendedUnits(...)
  if GetCurrentQuestInfoId() ~= "QUEST_INFO_TSMOD_TAVERN_PVP" then
    return faithByDeployment(...)
  end
end

function ClassBattle:ResultVictory()
  local winner = TSModPvpWinner()
  local mode = SetActionInputMode(INPUT_MODE_GAME_UI)
  if winner == 1 or winner == 2 then
    BattleOrderMenuMessageDialog("PvP: Player " .. winner .. " wins!")
  else
    BattleOrderMenuMessageDialog("PvP: Draw")
  end
  FadeOutBGM(2)
  NowloadStart(2, false)
  _retry(WaitNowloadStart)
  SetSysInfo(SysInfo.BOOL_BATTLE_END, ON)
  SetActionInputMode(mode)
  SetSysGlobal(SysGlobal.QUEST_END_CODE, 2)
  self:OpenNextLevelFromQuestBattle()
end

