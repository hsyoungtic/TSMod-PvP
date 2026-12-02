-- Exercise the Springboard confirmation and registration in the original hall.
do
  local original = OnActiveUnitPlayer
  local owner = "UNIT_MASTER_CH_P020"
  local skill = "BATTLE_ABILITY_SPRINGBOARD"
  local finished = false

  local function report(text)
    local file = io.open("TSMod_TitlePvP.trap-direction-result", "a")
    if file then
      file:write(text .. "\n")
      file:close()
    end
  end

  local function event()
    for _ = 1, 40 do
      local value = PeekMessage()
      if value then return value end
      Wait(0.05)
    end
  end

  local function confirm(direction)
    SetActionInputMode(INPUT_MODE_ON_STAGE)
    SetBattleCursorMoveLock(false)
    OnStartUnitAction()
    AttachBattleCursorToActiveUnit()
    SetCurrentAttackCommand(owner, "UNIT_ATTACK", ATK_CAT_ABILITY, skill, "")
    ChangeBattleUnitAttackMode(ATK_CAT_ABILITY, skill)
    MoveBattleCursor(8, 15)
    Wait(0.4)
    DecideAITarget()
    local primary = event()
    local target = GetAttackTargetCoordinate()
    if primary ~= "OPTIONAL_EFFECT_ATTACKTARGET_ROTATE" or not target or target.X ~= 8 or target.Y ~= 15 then
      report("primary failed event=" .. tostring(primary) .. " x=" .. tostring(target and target.X)
        .. " y=" .. tostring(target and target.Y))
      return false
    end
    GhostTrap:Spawn()
    ChangeAttackTargetRotateTrapMode()
    Wait(0.1)
    local result = CheckTrapOnMap("@D:C" .. direction)
    local secondary = event()
    local actual = CheckTrapOnMap("@D:R")
    GhostTrap:Destroy()
    report(string.format("direction=%d result=%s event=%s read=%s", direction, tostring(result),
      tostring(secondary), tostring(actual)))
    return result == direction and secondary == "UNIT_WORK_END" and actual == direction
  end

  function OnActiveUnitPlayer(...)
    if finished then return original(...) end
    local active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
    if active ~= owner then
      OnStartUnitAction()
      TriggerUnitSeriesTurnEndEvent(active)
      CheckAndGoInterruptActionByTurnEnd(active)
      return OnEndActiveUnitTurn()
    end
    finished = true
    OnPreStartActiveUnitCommandSelect()
    GhostTrap:Init()
    if CheckTrapOnMap("@D:") ~= -27122 or CheckTrapOnMap("@T:") ~= -27120 then
      report("FAIL bridge marker missing")
      return original(...)
    end
    for direction = 0, 7 do
      if not confirm(direction) then
        report("FAIL confirm")
        return OnEndActiveUnitTurn()
      end
    end
    local command = GetCurrentAttackCommand()
    local sequence = command and GetBattleSequenceIndex(command.AttackParam)
    if type(sequence) ~= "number" then
      report("FAIL sequence")
      return OnEndActiveUnitTurn()
    end
    OnStartLastAction()
    ReflectAttackerUnitReservedDirection(owner)
    CloseMenuBattleAll()
    sys_info[SysInfo.ATTACK_COMMAND_USED] = 1
    sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = 1
    SetLastUseAbilityId(owner)
    BeginPlaySequenceForBattle(owner, sequence, ATK_CAT_ABILITY, skill)
    local packed = CheckTrapOnMap("@T:008015:" .. owner)
    report("formal trap=" .. tostring(packed) .. " expected=1793")
    report(packed == 1793 and "PASS" or "FAIL formal registration")
    return OnEndActiveUnitTurn()
  end
end
