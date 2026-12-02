-- Replay an authoritative move before player input.
local function settleFieldMove(actor, trapTriggered)
  if sys_info[SysInfo.MOVE_COMMAND_USED] > 0 then
    sys_info[SysInfo.SOMETHING_MOVED] = 1
    sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] = 1
  end
  if trapTriggered then
    sys_info[SysInfo.ATTACK_COMMAND_USED] = 1
    sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = 1
    _retry(SYS_WaitActorKnockBackExec)
    CheckSlipDamageAfterAction(actor)
    CheckTrapKnockBackDamageAtGimmick()
  end
  CheckAfterAttackSequenceTrigger()
  CheckBeforeKillEventTrigger()
  local defeated = {}
  for _, unit in pairs(GetUnitNameListAllIncludeDecoyAndTurret()) do
    if CheckTriggerHPZeroFromSlipDamage(unit) or (IsBattleUnitDead(unit) and GetUnitCategory(unit) == 0
        and IsNeedPlayDeathAct(unit) and CheckHpZero(unit)) then
      defeated[#defeated + 1] = unit
    end
  end
  if #defeated > 0 then
    Wait(0.9)
    for _, unit in ipairs(defeated) do DefaultHPZero(unit, nil) end
    UpdateBattleDefeatCount()
  end
  if trapTriggered then return true end
  CheckAndGoInterruptRecovery(actor)
  local interrupted = CheckAndGoInterruptAction(actor) == true
  CheckBattleEndAndWork()
  return interrupted or IsBattleUnitDead(actor)
end

local function replayFieldMove(cell, settle, restoreCursorLock)
  local function coordinate(value)
    return type(value) == "number" and value >= 0 and value <= 255 and value % 1 == 0
  end

  local function cellText(position)
    if not position then return "-" end
    return tostring(position.X) .. ":" .. tostring(position.Y) .. ":" .. tostring(position.Z)
  end

  local function reject(reason)
    log("PvP move replay rejected reason=" .. reason .. " settlement=pending")
    return false
  end

  if type(cell) ~= "table" or not coordinate(cell.x) or not coordinate(cell.y) then
    return reject("invalid-coordinate")
  end
  local actor = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
  if type(actor) ~= "string" or actor == "" or IsBattleUnitDead(actor) then
    return reject("no-live-active-unit")
  end
  if sys_info[SysInfo.MESSAGE_COMMAND] ~= "" or sys_info[SysInfo.IS_MOVE_END_WITH_TRAP] ~= 0 then
    return reject("pending-native-state")
  end
  local origin = GetActorMapGridLocation(actor)
  if not origin or (origin.X == cell.x and origin.Y == cell.y) then
    return reject("no-displacement")
  end
  local prefix = "PvP move replay actor=" .. actor .. " start=" .. cellText(origin)
    .. " requested=" .. cell.x .. ":" .. cell.y
  local previousMode = SetActionInputMode(INPUT_MODE_ON_STAGE)

  local function restoreUI()
    ClearCellInfo()
    AttachBattleCursorToActiveUnit()
    if restoreCursorLock then SetBattleCursorMoveLock(true) end
    SetActionInputMode(previousMode)
  end

  local function cancel(reason)
    OnCancelClick()
    OnCloseBattleCommandMenu()
    restoreUI()
    log(prefix .. " rejected reason=" .. reason .. " exec=false settlement=pending")
    return false
  end

  AttachBattleCursorToActiveUnit()
  OnStartUnitAction()
  ClearActiveUnitMoveableInfo()
  UpdateMoveCellInfo()
  ChangeBattleUnitMoveMode()
  Wait(0.4)
  SetBattleCursorMoveLock(false)
  MoveBattleCursor(cell.x, cell.y)
  Wait(0.3)
  if sys_info[SysInfo.BATTLE_ACTIVE_UNIT] ~= actor or sys_info[SysInfo.MESSAGE_COMMAND] ~= "" then
    return cancel("native-state-changed")
  end
  local cursor = GetBattleCursorMapCoordinate()
  if not cursor or cursor.X ~= cell.x or cursor.Y ~= cell.y then
    return cancel("cursor:" .. cellText(cursor))
  end
  local result = DecideAITarget()
  local message = PeekMessage()
  local reserved = GetReservedMoveTargetCoordinate()
  local reservedText = cellText(reserved)
  if result ~= 0 or message ~= "UNIT_WORK_END" or not reserved
      or reserved.X ~= cell.x or reserved.Y ~= cell.y or type(reserved.Z) ~= "number" then
    return cancel("booking:" .. tostring(result) .. ":" .. tostring(message) .. ":" .. reservedText)
  end

  -- The stock AI branch starts the last-action phase before executing its booked path.
  OnStartLastAction()
  if settle then TriggerActWalkThrough(actor) end
  if ExecUnitMove() ~= true then return cancel("path-not-dispatched:" .. reservedText) end
  WaitActorPathMoving(actor)
  TriggerUnitMoveEndEvent(actor)
  local trapFlag = sys_info[SysInfo.IS_MOVE_END_WITH_TRAP]
  local endsTurn = settle and settleFieldMove(actor, trapFlag > 0)
  local actual = cellText(GetActorMapGridLocation(actor))
  restoreUI()
  log(prefix .. " reserved=" .. reservedText .. " actual=" .. actual
    .. " exec=true trapMove=" .. tostring(trapFlag) .. " moveEndEvent=true settlement="
    .. (settle and ("complete endsTurn=" .. tostring(endsTurn)) or "pending"))
  return true, trapFlag, endsTurn
end
