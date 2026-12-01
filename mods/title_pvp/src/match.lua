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

  -- Called by the original command loop when the menu button is pressed or
  -- the window loses focus. A title match must not pause, otherwise switching
  -- between the two lab windows freezes the match. Returning nil resumes the
  -- current command.
  local pauseLogged = false
  function OpenMainMenuMain()
    if not pauseLogged then
      pauseLogged = true
      log("Steam PvP pause request ignored")
    end
    PadClear()
    return nil
  end
end
