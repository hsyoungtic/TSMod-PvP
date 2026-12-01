local battleSetup = OnBattleSetup
function OnBattleSetup(...)
  if TSModResetTavernCoop then TSModResetTavernCoop() end
  return battleSetup(...)
end
