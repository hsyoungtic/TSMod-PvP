if setup and TSModTitlePvPActive then
  function TSModTitlePvPFinish(message)
    if g_GameEnd ~= 0 then return end
    g_GameEnd = 1
    SetSysGlobal(SysGlobal.BATTLE_UI_CAN_OPEN_UI_GENERAL, 0)
    SetSysGlobal(SysGlobal.BATTLE_UI_CAN_OPEN_UI_TURN_COUNT, 0)
    SetBattleCursorVisibility(false)
    _retry(SYS_WaitBattleUI)
    SetActionInputMode(INPUT_MODE_GAME_UI)
    BattleOrderMenuMessageDialog(message)
    log(message)
    SetActionInputMode(INPUT_MODE_NO_INPUT)
    OnPreBattleEnd()
    OpenLevel("/Game/Newera/Map/System/Startup")
  end

  function CheckBattleEndAndWork()
    if g_GameEnd ~= 0 or TSModTitlePvPNetwork then return end
    local winner = TSModPvpWinner()
    if winner ~= nil then
      TSModTitlePvPFinish(winner == 0 and "PvP: Draw" or "PvP: Player " .. winner .. " wins!")
    end
  end

  -- Called by the original command loop. Returning nil resumes its current
  -- command; the campaign menu is never entered during a title match.
  function OpenMainMenuMain()
    local inputMode = SetActionInputMode(INPUT_MODE_GAME_UI)
    local choice = DoMessageDialogChoice("PvP match paused", "Resume", "Withdraw")
    if choice == 1 then
      local confirm = DoMessageDialogChoice("End this match and return to the title?", "Withdraw", "Resume")
      if confirm == 0 then
        TSModTitlePvPFinish("PvP: Match abandoned")
        -- As in the original withdrawal path, keep this input coroutine
        -- suspended until map travel tears down the match.
        while true do Wait(5) end
      end
    end
    PadClear()
    SetActionInputMode(inputMode)
    return nil
  end
end
