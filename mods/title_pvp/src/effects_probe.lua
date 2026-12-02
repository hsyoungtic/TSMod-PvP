-- This lab observes offline PvP only. Normal builds omit it.
if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.effects-probe") == "trace" then
  local battleCells, validCells = {}, {}
  local statusEnums = {}
  if type(IsStatusEffectTriggered) == "function" then
    local byValue = {}
    for key, value in pairs(_G) do
      if type(key) == "string" and key:match("^EStatusEffect[A-Z][A-Z0-9_]+$")
          and not key:match("MAX$") and not key:match("COUNT$")
          and type(value) == "number" and value > 0
          and (not byValue[value] or key < byValue[value]) then
        byValue[value] = key
      end
    end
    for value, name in pairs(byValue) do
      statusEnums[#statusEnums + 1] = {id = value, name = name:sub(#"EStatusEffect" + 1)}
    end
    table.sort(statusEnums, function(a, b) return a.name < b.name end)
  end
  for key, map in pairs(maps) do
    if map == setup.map then
      for _, cell in ipairs(effectProbeBoards[key]) do
        local x, y = cell:match("^(%d+):(%d+)$")
        battleCells[#battleCells + 1] = {id = cell, x = tonumber(x), y = tonumber(y)}
        validCells[cell] = battleCells[#battleCells]
      end
    end
  end
  local pendingSelection
  local turretTestFile = "TSMod_TitlePvP.turret-test"
  local refillTurretTP = readLine(turretTestFile) == "refill"
  if refillTurretTP then
    local marker = io.open(turretTestFile, "wb")
    if marker then marker:close() else refillTurretTP = false end
  end
  local function formatCell(reader)
    if type(reader) ~= "function" then return "-" end
    local cell = reader()
    if not cell or cell.X == nil or cell.Y == nil then return "-" end
    return tostring(cell.X) .. ":" .. tostring(cell.Y)
  end

  local function reportSelection(event)
    local ghost = type(IsValidActor) == "function" and IsValidActor("GHOST_TRAP") == true
    local preview = ""
    if ghost then
      preview = " preview=" .. formatCell(function() return GetActorMapGridLocation("GHOST_TRAP") end)
        .. " previewFacing=" .. tostring(GetActorDirectionOnMap("GHOST_TRAP"))
    end
    log("PvP effects optional " .. pendingSelection.kind .. " " .. event
      .. " active=" .. tostring(pendingSelection.active)
      .. " initial=" .. pendingSelection.initial
      .. " cursor=" .. formatCell(GetBattleCursorMapCoordinate)
      .. " reservedMove=" .. formatCell(GetReservedMoveTargetCoordinate) .. preview)
  end

  local function observeOptionalMode(original, kind)
    if type(original) ~= "function" then return original end
    return function(...)
      pendingSelection = {
        kind = kind,
        active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT],
        initial = formatCell(GetAttackTargetCoordinate),
      }
      local result = original(...)
      reportSelection("entered")
      return result
    end
  end

  local originalPeek = PeekMessage
  if type(originalPeek) == "function" then
    ChangeAttackTargetMoveMode = observeOptionalMode(ChangeAttackTargetMoveMode, "move")
    ChangeAttackTargetRotateMode = observeOptionalMode(ChangeAttackTargetRotateMode, "rotate")
    ChangeAttackTargetRotateTrapMode = observeOptionalMode(ChangeAttackTargetRotateTrapMode, "trap-rotate")
    function PeekMessage(...)
      local event = originalPeek(...)
      if pendingSelection and (event == "UNIT_WORK_END" or event == "UNIT_WORK_CANCEL") then
        reportSelection(event)
        pendingSelection = nil
      end
      return event
    end
    local originalCancel = OnCancelClick
    if type(originalCancel) == "function" then
      function OnCancelClick(...)
        if pendingSelection then
          reportSelection("OnCancelClick")
          pendingSelection = nil
        end
        return originalCancel(...)
      end
    end
  end

  local function observeTrapCheck(original, label, noTrap)
    if type(original) ~= "function" then return original end
    return function(name)
      local result = original(name)
      if result ~= noTrap and not (type(name) == "string" and name:sub(1, 3) == "@T:") then
        log("PvP effects trap " .. label .. " actor=" .. tostring(name) .. " result=" .. tostring(result))
      end
      return result
    end
  end

  CheckTrapOnMap = observeTrapCheck(CheckTrapOnMap, "check", 0)
  CheckAndActivationTrapOnMap = observeTrapCheck(CheckAndActivationTrapOnMap, "activate", -1)

  local function snapshotEffects()
    local fields, actors = {}, {}
    local durationProbe = type(GetStatusEffectCount) == "function" and GetStatusEffectCount("@P:") == -1
    for _, cell in ipairs(battleCells) do
      local fire = IsBurning(cell.x, cell.y) == true
      local ice = IsFreezing(cell.x, cell.y) == true
      if fire or ice then fields[cell.id] = fire and ice and "fire+ice" or fire and "fire" or "ice" end
    end
    for _, name in pairs(GetUnitNameListAll() or {}) do
      if IsBattleUnitDead(name) == false then
        local stats = GetUnitStatus(name)
        local cell = GetActorMapGridLocation(name)
        if stats and cell then
          local statuses = {}
          for _, status in ipairs(statusEnums) do
            if IsStatusEffectTriggered(name, status.id) == true then
              local prefix = status.name == "POISON" and "@P:" or status.name == "BLIND" and "@B:"
              local turns = durationProbe and prefix and GetStatusEffectCount(prefix .. name)
              statuses[#statuses + 1] = turns and (status.name .. ":" .. turns) or status.name
            end
          end
          actors[name] = string.format("%s,%s hp=%s tp=%s statusCount=%s statuses=%s",
            tostring(cell.X), tostring(cell.Y), tostring(stats.Hp), tostring(stats.Tp),
            tostring(GetStatusEffectCount(name)), #statuses > 0 and table.concat(statuses, ",") or "-")
        end
      end
    end
    return {fields = fields, actors = actors, decoys = snapshotFieldDecoys and snapshotFieldDecoys(),
      gimmicks = fieldObjects and fieldObjects.observeGimmicks()}
  end

  local function reportChanges(before, after, label)
    local changes = {}
    for cell, current in pairs(after) do
      if before[cell] ~= current then
        changes[#changes + 1] = cell .. " " .. (before[cell] or "-") .. " -> " .. current
      end
    end
    for cell, previous in pairs(before) do
      if not after[cell] then changes[#changes + 1] = cell .. " " .. previous .. " -> -" end
    end
    table.sort(changes)
    log("PvP effects " .. label .. " | " .. (#changes == 0 and "none" or table.concat(changes, "; ")))
  end

  local function compare(before, label)
    local after = snapshotEffects()
    reportChanges(before.fields, after.fields, label .. " terrain")
    reportChanges(before.actors, after.actors, label .. " units")
    if before.gimmicks and after.gimmicks then
      reportChanges(before.gimmicks, after.gimmicks, label .. " gimmicks")
    end
    if before.decoys and after.decoys and (next(before.decoys) or next(after.decoys)) then
      reportChanges(before.decoys, after.decoys, label .. " decoys")
    end
  end

  local wallMirror
  local probeWallName = "TSMOD_WALL_PROBE"
  local function reportWall(target, cell, aligned)
    local valid = IsValidActor(probeWallName)
    local stats = valid and GetUnitStatus(probeWallName)
    local facing = valid and GetActorDirectionOnMap(probeWallName)
    log("PvP effects wall mirror " .. target .. " cell=" .. cell.id .. " aligned=" .. tostring(aligned)
      .. " actor=" .. tostring(valid) .. " occupant=" .. tostring(GetActorNameOnMapGrid(cell.x, cell.y))
      .. " hp=" .. tostring(stats and stats.Hp) .. " facing=" .. tostring(facing))
    return aligned
  end

  local function replayWall(target, cell)
    wallMirror = wallMirror or fieldObjects.wallMirror()
    local desired = {}
    if target ~= "clear" then
      desired.PROBE = {kind = "wall", template = "UNIT_MASTER_OBJ_ICE_ROCK", source = "1-1",
        cell = cell.id, facing = 0, hp = target == "damage" and 25 or 50, turns = 0}
    end
    for _ = 1, 30 do
      if fieldObjects.align(wallMirror, desired) then
        return reportWall(target, cell, true)
      end
      Wait(0.1)
    end
    return reportWall(target, cell, false)
  end

  local function probeWallDamage(cell, label, apply, amount)
    if type(apply) ~= "function" then
      log("PvP effects wall mirror " .. label .. " unavailable")
      return
    end
    local ok, result = pcall(apply, probeWallName, amount)
    log("PvP effects wall write " .. label .. " amount=" .. amount .. " called=" .. tostring(ok)
      .. " result=" .. tostring(result))
    Wait(0.1)
    local walls = wallMirror.read()
    local wall = walls and walls.PROBE
    reportWall(label, cell, wall ~= nil and wall.hp == 25 and wall.facing == 0)
    return wall
  end

  local replayFile = "TSMod_TitlePvP.effects-replay"
  local function replayOneEffect()
    local request = readLine(replayFile)
    if not request then return end
    local file = io.open(replayFile, "wb")
    if not file then return end
    file:close()
    local kind, target = request:match("^(%l+) ([%w_:]+)$")
    local cell = validCells[target]
    local before = snapshotEffects()
    if cell and replayFieldDecoy and kind == "decoycycle" then
      local staging = validCells[cell.x .. ":" .. (cell.y + 1)]
      replayFieldDecoy(cell, staging, fighters.p027.level)
      return
    elseif cell and replayFieldMove and (kind == "movecycle" or kind == "movesettle") then
      replayFieldMove(cell, kind == "movesettle")
      if kind == "movesettle" then compare(before, "move settlement") end
      return
    elseif cell and fieldObjects and kind == "wallcycle" then
      if replayWall("wall", cell) then
        local wall = probeWallDamage(cell, "AddHP", AddHP, -25)
        if wall and wall.hp == 50 and wall.facing == 0 then
          probeWallDamage(cell, "ApplyDamage", ApplyDamage, 25)
        end
      end
      replayWall("clear", cell)
      return
    elseif cell and fieldObjects and (kind == "wall" or kind == "damage" or kind == "clear") then
      replayWall(kind, cell)
      return
    elseif cell and (kind == "fire" or kind == "ice") then
      local apply = kind == "fire" and StartFire or StartFreeze
      if type(apply) == "function" then apply(cell.x, cell.y) end
    elseif kind == "bulwark" and before.actors[target] and type(AddBuffDebuffToUnit) == "function" then
      AddBuffDebuffToUnit(target, "BATTLE_ATTACKPARAM_ABILITY_DEFFENCE_MEASURE")
    else
      log("PvP effects replay rejected " .. request)
      return
    end
    compare(before, "replay " .. request)
  end

  if #battleCells > 0 and type(IsBurning) == "function" and type(IsFreezing) == "function" then
    local sequence = 0
    local interruptPhase = "unspecified"
    local function observePhase(original, phase)
      if type(original) ~= "function" then return original end
      return function(...)
        local previous = interruptPhase
        interruptPhase = phase
        local result = original(...)
        interruptPhase = previous
        return result
      end
    end

    BeginPlaySequenceForBattle = observePhase(BeginPlaySequenceForBattle, "cast")
    CheckAndGoInterruptAction = observePhase(CheckAndGoInterruptAction, "after-move")
    CheckAndGoInterruptActionByTurnEnd = observePhase(CheckAndGoInterruptActionByTurnEnd, "turn-end")
    CheckAndGoInterruptActionByActionEnd = observePhase(CheckAndGoInterruptActionByActionEnd, "action-end")
    CheckAndGoInterruptActionByPreStartActiveUnit =
      observePhase(CheckAndGoInterruptActionByPreStartActiveUnit, "before-turn-input")

    local originalAuto = AutoAttackImpl
    if type(originalAuto) == "function" then
      function AutoAttackImpl(active)
        sequence = sequence + 1
        local label = "interrupt " .. sequence .. " phase=" .. interruptPhase .. " active=" .. tostring(active)
        local before = snapshotEffects()
        log("PvP effects " .. label)
        local result = originalAuto(active)
        compare(before, label)
        return result
      end
    end

    local function observeReaction(original, kind)
      if type(original) ~= "function" then return original end
      return function(...)
        local result = original(...)
        if result then log("PvP effects reaction " .. kind .. " phase=" .. interruptPhase) end
        return result
      end
    end
    PlayCounterSequence = observeReaction(PlayCounterSequence, "counter")
    PlayPursuitSequence = observeReaction(PlayPursuitSequence, "pursuit")

    local originalSequence = BeginPlaySequenceForBattle
    function BeginPlaySequenceForBattle(active, index, category, skill)
      sequence = sequence + 1
      local label = "cast " .. tostring(sequence) .. " " .. tostring(active) .. " " .. tostring(skill)
      local before = snapshotEffects()
      local target = GetAttackTargetCoordinate()
      log("PvP effects " .. label .. " sequence=" .. tostring(index)
        .. (target and " target=" .. target.X .. ":" .. target.Y or ""))
      local result = originalSequence(active, index, category, skill)
      compare(before, label)
      return result
    end

    local originalEnd = OnEndActiveUnitTurn
    function OnEndActiveUnitTurn()
      sequence = sequence + 1
      local label = "handoff " .. tostring(sequence)
      local before = snapshotEffects()
      log("PvP effects " .. label .. " active=" .. tostring(sys_info[SysInfo.BATTLE_ACTIVE_UNIT])
        .. " behaviour=" .. tostring(GetCurrentActionBehaviour()))
      local previous = interruptPhase
      interruptPhase = "turn-handoff"
      local result = originalEnd()
      interruptPhase = previous
      log("PvP effects " .. label .. " next=" .. tostring(sys_info[SysInfo.BATTLE_ACTIVE_UNIT]))
      compare(before, label)
      return result
    end
    local originalPlayer = OnActiveUnitPlayer
    function OnActiveUnitPlayer(...)
      local active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
      log("PvP effects turn entered active=" .. tostring(active))
      if refillTurretTP and active == "UNIT_MASTER_CH_P020" then
        local status = GetUnitStatus(active)
        local tp = status and status.Tp
        if type(tp) == "number" and tp < 4 then
          AddTP(active, 4 - tp)
          local after = GetUnitStatus(active)
          log("PvP turret test refill tp=" .. tp .. "->" .. tostring(after and after.Tp))
        end
      end
      replayOneEffect()
      return originalPlayer(...)
    end

    local originalCharge = BeginPlaySequenceCTForBattle
    function BeginPlaySequenceCTForBattle(skill)
      log("PvP effects charge pose skill=" .. tostring(skill))
      return originalCharge(skill)
    end

    local originalRegister = RegistDelayAbility
    function RegistDelayAbility(active)
      sequence = sequence + 1
      local label = "charge registered " .. sequence .. " " .. tostring(active)
      local before = snapshotEffects()
      local result = originalRegister(active)
      compare(before, label)
      return result
    end

    local originalDelayed = BeginDelayedAttack
    function BeginDelayedAttack()
      local info = originalDelayed()
      if info then
        log("PvP effects charge triggered skill=" .. tostring(info.AbilityId) .. " attack=" .. tostring(info.AttackId))
      end
      return info
    end

    local originalAbility = OnActiveAbility
    function OnActiveAbility()
      sequence = sequence + 1
      local label = "charged effect " .. sequence .. " " .. tostring(sys_info[SysInfo.BATTLE_ACTIVE_UNIT])
      local before = snapshotEffects()
      local result = originalAbility()
      compare(before, label)
      return result
    end

    local originalPreTurn = OnPreStartActiveUnitCommandSelect
    function OnPreStartActiveUnitCommandSelect()
      sequence = sequence + 1
      local label = "turn start effects " .. sequence .. " " .. tostring(sys_info[SysInfo.BATTLE_ACTIVE_UNIT])
      local before = snapshotEffects()
      local result = originalPreTurn()
      compare(before, label)
      return result
    end
    log("PvP effects probe ready, cells=" .. #battleCells .. " status enums=" .. #statusEnums)
  else
    log("PvP effects probe unavailable: missing map coordinates or terrain readers")
  end
end
