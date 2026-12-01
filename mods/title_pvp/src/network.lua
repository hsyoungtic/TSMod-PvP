if setup and setup.room and TSModTitlePvPActive then
  local sequence = 0
  local normalTurn = OnActiveUnitPlayer

  local function exitBattle(message)
    TSModTitlePvPFinish(message)
    while true do Wait(5) end
  end

  local function signal(key, status)
    local file = io.open("TSMod_TitlePvP.turn-out", "wb")
    if not file then exitBattle("PvP: cannot write turn") end
    local wrote = file:write(key, " ", status)
    local closed = file:close()
    if not wrote or not closed then exitBattle("PvP: cannot write turn") end
  end

  local attackPattern = "^attack:(%d+):([A-Z0-9_]+):([A-Z0-9_]+):(%d+):(%d+)$"

  local function chooseAttack()
    SetActionInputMode(INPUT_MODE_GAME_PLAY)
    AttachBattleCursorToActiveUnit()
    SetBattleCursorVisibility(true)
    OpenMenuBattleAll()
    if OpenBattleCommandMenu() ~= "UNIT_ATTACK" then return end
    local command = TSModPvpSelectedAttack()
    if not command or command.Category == ATK_CAT_ITEM then return end
    ChangeBattleUnitAttackMode(command.Category, command.InfoGopId)
    OnStartControlBattleCursor()
    local event = _retry(PeekMessage)
    if event ~= "NO_OPTIONAL_EFFECT" then
      OnCancelClick()
      return
    end
    if not command or CheckAttackType(true).Type ~= "Instant" then
      OnCancelClick()
      return
    end
    local cell = GetAttackTargetCoordinate()
    if type(cell) ~= "table" or not cell.X or not cell.Y then
      cell = GetBattleCursorMapCoordinate()
    end
    local order = table.concat({"attack", command.Category, command.InfoGopId,
      command.AttackParam, cell.X, cell.Y}, ":")
    if order:match(attackPattern) then return order end
    OnCancelClick()
  end

  local function replayAttack(active, order, isLocal)
    local category, id, parameter, x, y = order:match(attackPattern)
    category, x, y = tonumber(category), tonumber(x), tonumber(y)
    if not isLocal then
      SetCurrentAttackCommand(active, "UNIT_ATTACK", category, id, "")
      ChangeBattleUnitAttackMode(category, id)
      MoveBattleCursor(x, y)
      Wait(0.1)
      if DecideAITarget() ~= 0 then
        exitBattle("PvP: remote attack could not select its target")
      end
      local confirmed
      for _ = 1, 100 do
        confirmed = PeekMessage()
        if confirmed then break end
        Wait(0.05)
      end
      if confirmed ~= "UNIT_WORK_END" and confirmed ~= "NO_OPTIONAL_EFFECT" then
        exitBattle("PvP: remote attack confirmation failed")
      end
    end
    if CheckAttackType(true).Type ~= "Instant" then
      exitBattle("PvP: unsupported attack type")
    end
    OnStartLastAction()
    ReflectAttackerUnitReservedDirection(active)
    CloseMenuBattleAll()
    sys_info[SysInfo.ATTACK_COMMAND_USED] = 1
    sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = 1
    SetLastUseAbilityId(active)
    BeginPlaySequenceForBattle(active, GetBattleSequenceIndex(parameter), category, id)
    _retry(SYS_WaitTrapActivationEffectExec)
    CheckTrapAndSlipAfterAction(active)
    local damage, misses = GetDamageInfo(), GetMissDamageInfo()
    DamageUnitsTrigger(active, damage)
    MissUnitsTrigger(active, misses)
    log("Network attack sequence completed " .. sequence .. " " .. id)
    CheckAndGoInterruptActionByActionEnd(active)
    CheckAfterAttackSequenceTrigger()
    TriggerUnitActionEndEvent(active)
    UpdateEvaluationInfo()
    CheckBattleEndAndWork()
  end

  local function chooseOrder()
    while g_GameEnd == 0 do
      SetActionInputMode(INPUT_MODE_GAME_UI)
      local action = DoMessageDialogChoice("Network turn " .. sequence, "Attack", "Move or wait")
      if action == 0 then
        local command = chooseAttack()
        if command then return command end
      elseif action == 1 then
        local choice = DoMessageDialogChoice("Network turn " .. sequence, "Move", "Other")
        if choice == 0 then
          SetActionInputMode(INPUT_MODE_GAME_PLAY)
          SetBattleCursorVisibility(true)
          AttachBattleCursorToActiveUnit()
          ChangeBattleUnitMoveMode()
          OnStartControlBattleCursor()
          while g_GameEnd == 0 do
            local event = PeekMessage()
            if event == "SELECT_FREE_COORDINATE" or event == "UNIT_DECIDEMOVE_AND_STANDBY" then
              local cell = GetBattleCursorMapCoordinate()
              return "move:" .. cell.X .. ":" .. cell.Y
            end
            if event == "UNIT_STANDBY" then return "standby" end
            if event == "UNIT_WORK_CANCEL" or event == "MENU_CANCEL"
                or event == "SELECT_SELF_COORDINATE" then break end
            Wait(0.05)
          end
        else
          local option = DoMessageDialogChoice("Network turn " .. sequence, "Stand by", "Withdraw")
          return option == 0 and "standby" or "withdraw"
        end
      end
    end
  end

  function OnActiveUnitPlayer(...)
    local active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
    local player = TSModPvpGetOwner(active)
    if not player then return normalTurn(...) end
    sequence = sequence + 1
    local key = setup.room .. " " .. sequence .. " " .. player .. " " .. active
    signal(key, "ready")
    log("Network turn ready " .. key)

    OnPreStartActiveUnitCommandSelect()
    SetBattleCursorVisibility(false)
    if player == setup.seat then
      local order = chooseOrder()
      if not order then return end
      signal(key, order)
      if order == "withdraw" then exitBattle("PvP: Match abandoned") end
    end

    SetBattleCursorVisibility(false)
    SetActionInputMode(INPUT_MODE_NO_INPUT)
    local result
    local initialTime, lastTrace = os.time(), os.time()
    while os.difftime(os.time(), initialTime) < 120 do
      local incoming = readLine("TSMod_TitlePvP.turn-in")
      local prefix = key .. " "
      if incoming and incoming:sub(1, #prefix) == prefix then
        result = incoming:sub(#prefix + 1)
        if result == "standby" or result == "withdraw" or result == "mismatch"
            or result:match("^move:%d+:%d+$") or result:match(attackPattern) then break end
      end
      result = nil
      local now = os.time()
      if os.difftime(now, lastTrace) >= 5 then
        log("Network wait tick " .. sequence .. " at " .. now)
        lastTrace = now
      end
      Wait(0.1)
    end
    if not result or result == "mismatch" or result == "withdraw" then
      exitBattle(result == "mismatch" and "PvP: turn order differs"
        or result == "withdraw" and "PvP: Other player withdrew"
        or "PvP: timed out waiting for the other player")
    end

    log("Network " .. result .. " applied " .. key)
    if IsSkipTurn() then
      OnSkipTurn(active)
    else
      local x, y = result:match("^move:(%d+):(%d+)$")
      if x then
        local position = GetActorMapGridLocation(active)
        local occupied = GetActorNameOnMapGrid(tonumber(x), tonumber(y))
        if occupied and occupied ~= "" and occupied ~= active then
          exitBattle("PvP: destination occupied on this client")
        end
        position.X, position.Y = tonumber(x), tonumber(y)
        SetActorMapGridLocation(active, position, GetActorDirectionOnMap(active), 0, 0)
        sys_info[SysInfo.SOMETHING_MOVED] = 1
        sys_info[SysInfo.MOVE_COMMAND_USED] = 1
        sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] = 1
        TriggerUnitMoveEndEvent(active)
      end
      OnStartUnitAction()
      if result:match(attackPattern) then
        replayAttack(active, result, player == setup.seat)
        if g_GameEnd ~= 0 then return end
      end
      TriggerUnitSeriesTurnEndEvent(active)
      CheckAndGoInterruptActionByTurnEnd(active)
    end
    OnEndActiveUnitTurn()
  end
end
