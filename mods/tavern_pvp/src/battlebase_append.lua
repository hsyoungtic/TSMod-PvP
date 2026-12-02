local questId = "QUEST_INFO_TSMOD_TAVERN_PVP"
local lastPlayer
local registeredUnits = {}

function TSModIsTavernPvp()
  if TSModTitlePvPActive == true then return true end
  local ok, id = pcall(GetCurrentQuestInfoId)
  return ok and id == questId
end

function TSModPvpReset()
  lastPlayer = nil
  registeredUnits = {}
end

function TSModPvpRegisterUnit(name, player)
  registeredUnits[name] = player
end

local function owner(unit)
  if type(unit) == "string" then
    return registeredUnits[unit] or tonumber(unit:match("^PVP([12])_[A-Z]+$"))
  end
end

TSModPvpGetOwner = owner

local function livingUnits()
  local units = {{}, {}}
  for _, team in ipairs({ETeamIdTEAM_A, ETeamIdTEAM_B}) do
    for _, unit in pairs(GetUnitNameList(team) or {}) do
      local player = owner(unit)
      if player and not IsBattleUnitDead(unit) then
        units[player][#units[player] + 1] = unit
      end
    end
  end
  return units
end

function TSModPvpWinner()
  local units = livingUnits()
  if #units[1] == 0 and #units[2] == 0 then return 0 end
  if #units[1] == 0 then return 2 end
  if #units[2] == 0 then return 1 end
  return nil
end

local checkBattleEnd = CheckBattleEnd
function CheckBattleEnd(...)
  if TSModTitlePvPNetwork then return 0 end
  if TSModIsTavernPvp() then
    if TSModPvpWinner() ~= nil then return 1 end
    return 0
  end
  return checkBattleEnd(...)
end

local getAIType = GetAIType
function GetAIType(unit, ...)
  if TSModIsTavernPvp() and owner(unit) then return EUnitAITypeNONE end
  return getAIType(unit, ...)
end

local isAutoBattle = IsAutoBattle
function IsAutoBattle(...)
  if TSModIsTavernPvp() then return false end
  return isAutoBattle(...)
end

local function pvpMessage(message)
  local mode = SetActionInputMode(INPUT_MODE_GAME_UI)
  BattleOrderMenuMessageDialog(message)
  SetActionInputMode(mode)
  PadClear()
end

-- Offline skill-probe runs drive both sides without input; skip the blocking
-- hand-off dialog so casts can proceed unattended. Normal play has no marker.
local function pvpProbeActive()
  local file = io.open("TSMod_TitlePvP.skill-probe", "rb")
  if not file then return false end
  local data = file:read(64)
  file:close()
  return data ~= nil and data:match("^%s*trace") ~= nil
end

local activeTurn = OnActiveUnit
function OnActiveUnit(...)
  local unit = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
  local player = TSModIsTavernPvp() and owner(unit)
  if player then
    -- Native commands select friendly/hostile targets relative to team A.
    -- Keep the acting squad friendly for the entire action and its reactions.
    local units = not TSModTitlePvPNetwork and livingUnits() or {}
    for side, members in ipairs(units) do
      local friendly = side == player
      local targetTeam = friendly and ETeamIdTEAM_A or ETeamIdTEAM_B
      for _, name in ipairs(members) do
        if GetTeamId(name) ~= targetTeam then
          ChangeUnitFriendlyType(name, friendly)
        end
      end
    end
    if sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE] ~= UNIT_ABILITY then
      sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE] = UNIT_PLAYER
      if TSModTitlePvPActive and not TSModTitlePvPNetwork and player ~= lastPlayer then
        if not pvpProbeActive() then
          pvpMessage("PvP: Player " .. player .. " - take control")
        end
        lastPlayer = player
      end
    end
  end
  return activeTurn(...)
end

local resetPanel = BattleActionPanelReset
function BattleActionPanelReset(unit, ...)
  local player = TSModIsTavernPvp() and owner(unit)
  if not TSModTitlePvPActive and player and player ~= lastPlayer and unit == sys_info[SysInfo.BATTLE_ACTIVE_UNIT] then
    pvpMessage("PvP: Player " .. player .. " - take control")
    lastPlayer = player
  end
  return resetPanel(unit, ...)
end

local saveBattle = AutoSaveBattle
function AutoSaveBattle(...)
  if not TSModIsTavernPvp() then return saveBattle(...) end
end

local checkBattleOrder = CheckBattleOrderMenu
function CheckBattleOrderMenu(...)
  if TSModIsTavernPvp() then return false end
  return checkBattleOrder(...)
end

local openCommand = OpenBattleCommandMenu
function OpenBattleCommandMenu(...)
  local result = openCommand(...)
  if TSModIsTavernPvp() then
    while result == "UNIT_BATTLE_ORDER"
      or (result == "UNIT_ATTACK" and l_SelectedAttackInfo.Category == ATK_CAT_ITEM) do
      pvpMessage("Items and Quietuses are unavailable in PvP.")
      result = openCommand(...)
    end
  end
  return result
end

function TSModPvpSelectedAttack()
  return l_SelectedAttackInfo
end

function TSModPvpOpenDoubleItemMenu()
  if TSModTitlePvPActive == true then return openCommand() end
end

function TSModPvpInitializePlayerCommand(unit)
  BattleActionPanelReset(unit)
  l_SelectedAttackInfo = GetCurrentAttackCommand() or {}
  l_MenuBackupSelectedAttackInfo = l_SelectedAttackInfo
end
