local function openLabBar()
  require("Src/Newera_Handling/Scenario/CommonDef/BarCommon")
  TSModLabTrace("opening tavern menu from camp")
  if OnBarMainMenu() == true then
    OnQuestStart(GetMainMenuBarMainResultTable())
  end
end

local enter = TransitionToStation
function TransitionToStation()
  enter()
  openLabBar()
end

local resume = OnLoadInStation
function OnLoadInStation()
  resume()
  openLabBar()
end
