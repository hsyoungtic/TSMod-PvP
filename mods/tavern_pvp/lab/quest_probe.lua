local start = OnQuestStart
function OnQuestStart(quest)
  if quest and quest.battle then
    TSModLabTrace("quest " .. tostring(quest.QuestSelfId)
      .. " level=" .. tostring(quest.battle.LevelName)
      .. " script=" .. tostring(quest.battle.ScriptName)
      .. " category=" .. tostring(quest.BattleCategory))
    if TSModLabOverride ~= "" and quest.QuestSelfId == "QUEST_INFO_SQ_01" then
      quest.battle.LevelName = TSModLabOverride
      quest.battle.ScriptName = "sq01_battle_99"
      TSModLabTrace("substituted level " .. TSModLabOverride)
    end
  end
  return start(quest)
end
