local credits = OnOpenTitleStaffRoll
local startNewGame = OnOpenNewGameUI2
TSModTitlePvPActive = nil
TSModTitlePvPNetwork = nil
if TSModTitlePvPInventoryOpen and type(GetStatusEffectCount) == "function" then
  GetStatusEffectCount("@I-")
  TSModTitlePvPInventoryOpen = nil
end
writeLaunch("")

local function chooseMatch()
  local steam = readLine("TSMod_TitlePvP.online")
  local parsed = steam and parseLaunchProfile(steam)
  if not parsed or not parsed.steam then steam = nil end
  local localSetup = readLine(profileFile)
  if not localSetup or not parseRequest(localSetup) then localSetup = nil end

  if steam and localSetup then
    local choice = DoMessageDialogChoice("Choose a PvP match", "Load Steam match", "Load deployment planner")
    if choice == 0 then return steam end
    if choice == 1 then return localSetup end
    return nil
  end
  if steam or localSetup then return steam or localSetup end
  DoMessageDialogChoice("Start the Steam room or export a match from the deployment planner.", "Return", "Return")
end

function OnOpenTitleStaffRoll()
  SetSysInfo(SysInfo.RESEARCH_START, 0)
  local oldMode = SetActionInputMode(INPUT_MODE_GAME_UI)
  local choice = DoMessageDialogChoice("Title PvP", "Play PvP", "Credits")
  if choice ~= 0 then
    SetActionInputMode(oldMode)
    if choice == 1 then return credits() end
    SetSysInfo(SysInfo.RESEARCH_START, TITLE_RESULT.RESTART_TITLE)
    return
  end
  local text = chooseMatch()
  SetActionInputMode(oldMode)
  if not text or not writeLaunch(launchKey .. " " .. text) then
    SetSysInfo(SysInfo.RESEARCH_START, TITLE_RESULT.RESTART_TITLE)
    return
  end
  log("Title selected " .. text)
  SetNewGameDifficulty(0)
  startNewGame()
end

