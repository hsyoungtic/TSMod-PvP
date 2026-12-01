-- Build-only dialog confirmation for the isolated dual-end lab. Appended to the
-- title chunk when the build uses --skill-probe. The stock title menu is still
-- driven by keyboard so the new-game flow starts from its normal state; only
-- the mod's own dialogs are auto-confirmed here.
if readLine("TSMod_TitlePvP.skill-probe") == "trace" then
  local stockDialog = DoMessageDialogChoice
  function DoMessageDialogChoice(text, yes, no)
    if text == "Title PvP" or text == "Choose a PvP match" then
      log("PvP steam title probe auto confirm " .. tostring(text))
      return 0
    end
    return stockDialog(text, yes, no)
  end
end
