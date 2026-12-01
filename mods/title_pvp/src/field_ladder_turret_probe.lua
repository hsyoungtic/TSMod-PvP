-- Read-only observations of stock ladder and turret actions in the offline effects lab.
if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.effects-probe") == "trace" then
  local ladderSkills = {
    BATTLE_ABILITY_LADDER = 1,
    BATTLE_ABILITY_LADDER_2 = 2,
  }
  local turretSkill = "BATTLE_ABILITY_TURRET"
  local lastLadderCast = {}
  local castNumber = 0
  local pendingMove
  local interrupt
  local phase
  local turretCastTarget

  local function pack(...)
    return {n = select("#", ...), ...}
  end

  local function read(reader, ...)
    if type(reader) == "function" then return reader(...) end
  end

  local function value(item)
    if item == nil then return "-" end
    return tostring(item)
  end

  local function coordinate(cell)
    if not cell or cell.X == nil or cell.Y == nil then return "-" end
    return value(cell.X) .. ":" .. value(cell.Y) .. ":" .. value(cell.Z)
  end

  local function position(actor)
    return coordinate(read(GetActorMapGridLocation, actor))
  end

  local function stat(actor, key)
    local status = read(GetUnitStatus, actor)
    return status and status[key]
  end

  local function report(message)
    log("PvP field lab " .. message)
  end

  local function turretIdentity(actor)
    if type(actor) ~= "string" or actor == "" then return end
    local master = read(GetUnitGopId, actor)
    if master == "UNIT_MASTER_OBJ_TURRET" or actor:upper():find("TURRET", 1, true) then
      return master or "-"
    end
  end

  local function turrets()
    local units = read(GetUnitNameListAllIncludeDecoyAndTurret)
    local gimmicks = read(GetMapGimmickNameListAll)
    local actors, records, members = {}, {}, {}
    for _, actor in pairs(units or {}) do actors[actor] = "unit" end
    for _, actor in pairs(gimmicks or {}) do
      actors[actor] = actors[actor] and "unit+gimmick" or "gimmick"
    end
    for actor, registry in pairs(actors) do
      local master = turretIdentity(actor)
      if master then
        records[#records + 1] = string.format("%s@%s master=%s hp=%s team=%s facing=%s in=%s",
          actor, position(actor), master, value(stat(actor, "Hp")), value(read(GetTeamId, actor)),
          value(read(GetActorDirectionOnMap, actor)), registry)
      else
        members[#members + 1] = string.format("%s:%s", actor, registry)
      end
    end
    table.sort(records)
    local details = string.format("units=%s gimmicks=%s actors=[%s]",
      units and "ok" or "unavailable", gimmicks and "ok" or "unavailable",
      table.concat(records, ","))
    if turretCastTarget then
      local occupant = read(GetActorNameOnMapGrid, turretCastTarget.X, turretCastTarget.Y)
      details = details .. " target=" .. coordinate(turretCastTarget) .. " occupant=" .. value(occupant)
    end
    if #records == 0 and turretCastTarget then
      table.sort(members)
      details = details .. " otherMembers=[" .. table.concat(members, ",") .. "]"
    end
    return details
  end

  local originalCast = BeginPlaySequenceForBattle
  if type(originalCast) == "function" then
    function BeginPlaySequenceForBattle(active, sequence, category, skill, ...)
      local ladder = ladderSkills[skill]
      if not ladder and skill ~= turretSkill then
        return originalCast(active, sequence, category, skill, ...)
      end
      castNumber = castNumber + 1
      local cast = castNumber
      local targetCell = read(GetAttackTargetCoordinate)
      local target = coordinate(targetCell)
      if not ladder and target ~= "-" then
        targetCell = {X = targetCell.X, Y = targetCell.Y, Z = targetCell.Z}
      end
      local source = position(active)
      local beforeTp = stat(active, "Tp")
      local previous = lastLadderCast[ladder]
      if not ladder then report("turret before cast=" .. cast .. " " .. turrets()) end

      local result = pack(originalCast(active, sequence, category, skill, ...))
      local label = string.format(" cast=%d skill=%s actor=%s sequence=%s source=%s target=%s result=%s tp=%s->%s",
        cast, skill, value(active), value(sequence), source, target, value(result[1]),
        value(beforeTp), value(stat(active, "Tp")))
      if ladder then
        report("ladder original-cast" .. label .. " previousCastTarget=" .. value(previous))
        if result[1] == 0 then lastLadderCast[ladder] = target end
      else
        if result[1] == 0 and target ~= "-" then turretCastTarget = targetCell end
        report("turret after" .. label .. " " .. turrets())
      end
      return unpack(result, 1, result.n)
    end
  end

  local originalMove = ExecUnitMove
  local originalMoveEnd = TriggerUnitMoveEndEvent
  if type(originalMove) == "function" and type(originalMoveEnd) == "function" then
    function ExecUnitMove(...)
      local actor = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
      if type(actor) ~= "string" or actor == "" then return originalMove(...) end
      pendingMove = {
        actor = actor,
        start = position(actor),
        target = coordinate(read(GetReservedMoveTargetCoordinate)),
      }
      local result = pack(originalMove(...))
      if pendingMove and pendingMove.actor == actor then pendingMove.result = result[1] end
      return unpack(result, 1, result.n)
    end

    function TriggerUnitMoveEndEvent(actor, ...)
      if pendingMove and pendingMove.actor == actor then
        local move = pendingMove
        pendingMove = nil
        report(string.format("ladder movement actor=%s start=%s reserved=%s actual=%s execResult=%s",
          actor, move.start, move.target, position(actor), value(move.result)))
      end
      return originalMoveEnd(actor, ...)
    end
  end

  local originalAutoAttack = AutoAttackImpl
  local originalDefenders = GetAutoAttackDefenderInfo
  local originalPlay = PlayInterruptAction
  local originalActive = GetSequenceCurrentActiveUnit
  local originalEnd = EndWorkingInterruptAction
  local originalDamage = DamageUnitsTrigger
  if type(originalAutoAttack) == "function" and type(originalPlay) == "function"
      and type(originalActive) == "function" and type(originalEnd) == "function"
      and type(originalDamage) == "function" then
    function AutoAttackImpl(active, ...)
      local previous = interrupt
      interrupt = {active = active, beforeHp = {}}
      local result = pack(originalAutoAttack(active, ...))
      interrupt = previous
      return unpack(result, 1, result.n)
    end

    if type(originalDefenders) == "function" then
      function GetAutoAttackDefenderInfo(...)
        local result = pack(originalDefenders(...))
        if interrupt and type(result[1]) == "table" then
          for _, defender in pairs(result[1]) do
            if type(defender) == "table" and type(defender.Id) == "string" then
              interrupt.beforeHp[defender.Id] = value(stat(defender.Id, "Hp"))
            end
          end
        end
        return unpack(result, 1, result.n)
      end
    end

    function PlayInterruptAction(...)
      if interrupt then
        interrupt.playing = true
        interrupt.source = nil
      end
      return originalPlay(...)
    end

    function GetSequenceCurrentActiveUnit(...)
      local result = pack(originalActive(...))
      if interrupt and interrupt.playing then
        local actor = result[1] and result[1][1]
        interrupt.source = turretIdentity(actor) and actor or nil
        if not interrupt.source then interrupt.observedSource = actor end
      end
      return unpack(result, 1, result.n)
    end

    function EndWorkingInterruptAction(...)
      if interrupt then interrupt.playing = false end
      return originalEnd(...)
    end

    function DamageUnitsTrigger(active, damageUnits, ...)
      if interrupt and not interrupt.playing and interrupt.source then
        local shot = interrupt
        local targets = {}
        for actor in pairs(damageUnits or {}) do
          targets[actor] = "damage-entry"
        end
        for actor in pairs(shot.beforeHp) do
          targets[actor] = targets[actor] or "queued-defender"
        end
        local hits = {}
        for actor, evidence in pairs(targets) do
          hits[#hits + 1] = string.format("%s:%s:hp=%s->%s", actor, evidence,
            value(shot.beforeHp[actor]), value(stat(actor, "Hp")))
        end
        table.sort(hits)
        report(string.format("turret auto-shot source=%s active=%s phase=%s targets=[%s]",
          shot.source, value(shot.active), value(phase and phase.name), table.concat(hits, ",")))
      end
      if interrupt and not interrupt.playing then
        if not interrupt.source and turretCastTarget and interrupt.observedSource then
          report("interrupt sequence source=" .. value(interrupt.observedSource)
            .. " active=" .. value(interrupt.active) .. " phase=" .. value(phase and phase.name))
        end
        interrupt.source = nil
        interrupt.observedSource = nil
        interrupt.beforeHp = {}
      end
      return originalDamage(active, damageUnits, ...)
    end
  end

  local function observePhase(original, name)
    if type(original) ~= "function" then return original end
    return function(...)
      local previous = phase
      phase = {name = name}
      local result = pack(original(...))
      if phase.broken then report("turret after-break phase=" .. name .. " " .. turrets()) end
      phase = previous
      return unpack(result, 1, result.n)
    end
  end

  CheckAndGoInterruptAction = observePhase(CheckAndGoInterruptAction, "after-move")
  CheckAndGoInterruptActionByActionEnd = observePhase(CheckAndGoInterruptActionByActionEnd, "action-end")
  CheckAndGoInterruptActionByTurnEnd = observePhase(CheckAndGoInterruptActionByTurnEnd, "turn-end")
  CheckAndGoInterruptActionByPreStartActiveUnit =
    observePhase(CheckAndGoInterruptActionByPreStartActiveUnit, "before-turn-input")

  local originalBreak = IsTurretBreak
  if type(originalBreak) == "function" then
    function IsTurretBreak(...)
      local result = pack(originalBreak(...))
      if phase and result[1] == true then phase.broken = true end
      return unpack(result, 1, result.n)
    end
  end

  report("ladder/turret probe ready")
end
