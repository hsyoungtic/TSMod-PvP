local initialiseGame = OnInit
function OnInit(...)
  local setup = readLaunch()
  initialiseGame(...)
  if setup then
    log("New Game initialized; opening " .. setup.map.level)
    OpenLevel(setup.map.level)
  end
end
