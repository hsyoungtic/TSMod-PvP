-- The native game owns movement, AI, RNG, and save data for the shared battle.
local session
local currentTurnUnit

local function isMockBattle()
  local ok, quest = pcall(GetCurrentQuestInfoId)
  if not ok then return false end
  local number = type(quest) == "string" and tonumber(quest:match("^QUEST_INFO_SQ_(%d%d)$"))
  return number and number >= 1 and number <= 35
end

local function choose(message, left, right)
  local inputMode = SetActionInputMode(INPUT_MODE_GAME_UI)
  local guide = GetCommonButtonGuideId()
  SetCommonButtonGuideId("COMMON_BTNGUIDE_DIALOGYES_NO")
  _retry(SYS_CreateCommonDialogChoice, message, left, right)
  _retry(SYS_CommonDialogChoiceInputPad)
  RequestCommonDialogChoicePlayCloseAnimation()
  _retry(SYS_DestroyCommonDialogChoice)
  local result = GetCommonDialogChoiceLastSelect()
  SetCommonButtonGuideId(guide)
  SetActionInputMode(inputMode)
  PadClear()
  return result
end

local function selectPlayerCount()
  if choose("Tavern mock battle: play co-op?", "Co-op", "Solo") ~= 0 then
    return 1
  end
  if choose("How many players?", "2", "3 or 4") ~= 1 then
    return 2
  end
  if choose("How many players?", "3", "4") == 1 then
    return 4
  end
  return 3
end

local function assign(unit)
  session.owners[unit] = session.nextPlayer
  session.nextPlayer = session.nextPlayer % session.count + 1
end

local function createSession(activeUnit)
  local count = selectPlayerCount()
  session = {count = count, owners = {}, nextPlayer = 1}
  if count == 1 then return end
  local units = {}
  for _, name in pairs(GetUnitNameList(ETeamIdTEAM_A) or {}) do
    if type(name) == "string" and name ~= activeUnit then
      units[#units + 1] = name
    end
  end
  table.sort(units)
  assign(activeUnit)
  for _, name in ipairs(units) do
    if not session.owners[name] then assign(name) end
  end
end

function TSModResetTavernCoop()
  session = nil
  currentTurnUnit = nil
end

local spawnUnits = PostSpawnUnits
function PostSpawnUnits(...)
  TSModResetTavernCoop()
  return spawnUnits(...)
end

local playerTurn = OnActiveUnitPlayer
function OnActiveUnitPlayer(...)
  local scope = currentTurnUnit
  if isMockBattle() then
    currentTurnUnit = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
  else
    currentTurnUnit = nil
  end
  playerTurn(...)
  currentTurnUnit = scope
end

-- The normal player turn reaches this after skip/death checks and before the
-- action loop. In the upstream TSMod replacement it is at the same point.
local resetPanel = BattleActionPanelReset
function BattleActionPanelReset(unit, ...)
  if currentTurnUnit == unit and type(unit) == "string" and unit ~= "" then
    if not session then createSession(unit) end
    if session.count > 1 then
      if not session.owners[unit] then assign(unit) end
      local player = session.owners[unit]
      if player ~= session.lastPlayer then
        local inputMode = SetActionInputMode(INPUT_MODE_GAME_UI)
        BattleOrderMenuMessageDialog("Player " .. player .. " - take control")
        SetActionInputMode(inputMode)
        PadClear()
        session.lastPlayer = player
      end
    end
  end
  return resetPanel(unit, ...)
end
