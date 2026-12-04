local credits = OnOpenTitleStaffRoll
local startNewGame = OnOpenNewGameUI2
TSModTitlePvPActive = nil
TSModTitlePvPNetwork = nil
if TSModTitlePvPInventoryOpen and type(GetStatusEffectCount) == "function" then
  GetStatusEffectCount("@I-")
  TSModTitlePvPInventoryOpen = nil
end
writeLaunch("")

local matchOptionsFile = "TSMod_TitlePvP.match-options"
local function readSteamMatch()
  local steam = readLine("TSMod_TitlePvP.online")
  local parsed = steam and parseLaunchProfile(steam)
  if parsed and parsed.steam then
    return steam
  end
end

local function waitForSteamMatch(options)
  local steam = readSteamMatch()
  local message = options:match("^browser") and "请在浏览器的 PvP 页面选择存档后，返回此处。" or "等待主机确认对局存档并同步房间。"
  while not steam do
    if DoMessageDialogChoice(message, "重新检查", "返回") ~= 0 then return nil end
    steam = readSteamMatch()
  end
  return steam
end

local function chooseMatch()
  local steam = readSteamMatch()
  local options = not steam and readLine(matchOptionsFile)
  local localSetup = readLine(profileFile)
  if not localSetup or not parseRequest(localSetup) then localSetup = nil end

  if (steam or options) and localSetup then
    local choice = DoMessageDialogChoice("Choose a PvP match", "Load Steam match", "Load deployment planner")
    if choice == 1 then return localSetup end
    if choice ~= 0 then return nil end
  end
  if steam then return steam end
  if options then return waitForSteamMatch(options) end
  if localSetup then return localSetup end
  if DoMessageDialogChoice("Start the Steam room or export a match from the deployment planner.", "重新检查", "返回") ~= 0 then
    return nil
  end
  return chooseMatch()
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

