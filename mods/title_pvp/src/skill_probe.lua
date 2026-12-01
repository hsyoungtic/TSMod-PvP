-- Offline scripted skill probe. Normal builds omit it.
-- Enable by writing "trace" to TSMod_TitlePvP.skill-probe, then list casts in
-- TSMod_TitlePvP.skill-cast, one per line: cast <side>-<slot> <skill> <x>:<y>
if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.skill-probe") == "trace" then
  local castFile = "TSMod_TitlePvP.skill-cast"

  local function actorName(side, slot)
    local fighter = setup.teams and setup.teams[side] and setup.teams[side][slot]
    if not fighter then return nil end
    return fighter.weaponSkill and fighter.master or "PVP" .. side .. "_" .. string.char(64 + slot)
  end

  local plan = {}
  do
    local file = io.open(castFile, "rb")
    if file then
      local data = file:read("*a")
      file:close()
      for line in tostring(data):gmatch("[^\r\n]+") do
        local side, slot, skill, x, y = line:match("^cast%s+(%d+)%-(%d+)%s+([%w_]+)%s+(%d+):(%d+)%s*$")
        if side then
          plan[#plan + 1] = {side = tonumber(side), slot = tonumber(slot), skill = skill,
            x = tonumber(x), y = tonumber(y), line = line}
        end
      end
    end
  end

  local used = {}
  local function findPlan(active)
    for index, entry in ipairs(plan) do
      if not used[index] and actorName(entry.side, entry.slot) == active then
        return entry, index
      end
    end
  end
  local function hasUnused()
    for index = 1, #plan do
      if not used[index] then return true end
    end
  end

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

  local function snapshotUnits()
    local result = {}
    for side, roster in ipairs(setup.teams or {}) do
      for slot in ipairs(roster) do
        local name = actorName(side, slot)
        if name and (type(IsValidActor) ~= "function" or IsValidActor(name) ~= false)
            and (type(IsBattleUnitDead) ~= "function" or IsBattleUnitDead(name) ~= true) then
          local stats = type(GetUnitStatus) == "function" and GetUnitStatus(name)
          local cell = type(GetActorMapGridLocation) == "function" and GetActorMapGridLocation(name)
          if stats and cell then
            local statuses = {}
            for _, status in ipairs(statusEnums) do
              if IsStatusEffectTriggered(name, status.id) == true then
                statuses[#statuses + 1] = status.name
              end
            end
            table.sort(statuses)
            result[name] = string.format("hp=%s tp=%s cell=%d:%d status=%s",
              tostring(stats.Hp), tostring(stats.Tp), cell.X, cell.Y,
              #statuses > 0 and table.concat(statuses, ",") or "-")
          end
        end
      end
    end
    return result
  end

  local function reportChanges(before, after, label)
    local changes = {}
    for name, current in pairs(after) do
      if before[name] ~= current then
        changes[#changes + 1] = name .. " " .. (before[name] or "-") .. " -> " .. current
      end
    end
    for name, previous in pairs(before) do
      if not after[name] then changes[#changes + 1] = name .. " " .. previous .. " -> -" end
    end
    table.sort(changes)
    log("PvP skill probe " .. label .. " | " .. (#changes == 0 and "none" or table.concat(changes, "; ")))
  end

  local function waitEvent(limit, sleep)
    for _ = 1, limit do
      local event = PeekMessage()
      if event then return event end
      Wait(sleep)
    end
  end

  -- Probe-only: some skills (e.g. charm) have a short range, so reposition the
  -- caster next to the target first using the same snapshot teleport that the
  -- guest replay relies on.
  local function ensureRange(active, tx, ty)
    local cell = GetActorMapGridLocation(active)
    if not cell then return false end
    if math.max(math.abs(cell.X - tx), math.abs(cell.Y - ty)) <= 3 then return true end
    local offsets = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {1, 1}, {1, -1}, {-1, 1}, {-1, -1}}
    for _, offset in ipairs(offsets) do
      local nx, ny = tx + offset[1], ty + offset[2]
      local occupant = GetActorNameOnMapGrid(nx, ny)
      if occupant == nil or occupant == "" then
        local position = GetActorMapGridLocation(active)
        position.X, position.Y = nx, ny
        SetActorMapGridLocation(active, position, GetActorDirectionOnMap(active), 0, 0)
        sys_info[SysInfo.SOMETHING_MOVED] = 1
        sys_info[SysInfo.MOVE_COMMAND_USED] = 1
        sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] = 1
        log("PvP skill probe reposition " .. active .. " " ..
          tostring(cell.X) .. ":" .. tostring(cell.Y) .. " -> " .. nx .. ":" .. ny)
        Wait(0.4)
        return true
      end
    end
    return false
  end

  local function castSkill(active, entry)
    local fighter = setup.teams[entry.side] and setup.teams[entry.side][entry.slot]
    local skills = fighter and fighter.nativeSkills
    local support = skills and skills[entry.skill]
    if type(support) ~= "table" then
      for _, value in pairs(skills or {}) do
        if type(value) == "table"
            and (value.commandId == entry.skill or value.parameter == entry.skill) then
          support = value
          break
        end
      end
    end
    if type(support) ~= "table" or type(support.parameter) ~= "string"
        or type(support.commandId) ~= "string" or support.commandId == "" then
      log("PvP skill probe rejected " .. entry.line .. " catalog")
      return false
    end
    local category = support.commandId == "basic" and ATK_CAT_WEAPON or ATK_CAT_ABILITY
    local target = entry.x .. ":" .. entry.y
    ensureRange(active, entry.x, entry.y)
    SetActionInputMode(INPUT_MODE_ON_STAGE)
    SetBattleCursorMoveLock(false)
    OnStartUnitAction()
    AttachBattleCursorToActiveUnit()
    SetCurrentAttackCommand(active, "UNIT_ATTACK", category, support.commandId, "")
    ChangeBattleUnitAttackMode(category, support.commandId)
    MoveBattleCursor(entry.x, entry.y)
    Wait(0.4)
    local cursor = GetBattleCursorMapCoordinate()
    if not cursor or (cursor.X .. ":" .. cursor.Y) ~= target then
      log("PvP skill probe rejected " .. entry.line .. " cursor="
        .. tostring(cursor and cursor.X .. ":" .. cursor.Y))
      return false
    end
    if DecideAITarget() ~= 0 then
      log("PvP skill probe rejected " .. entry.line .. " target")
      return false
    end
    local event = waitEvent(100, 0.05)
    local reserved = GetAttackTargetCoordinate()
    if (event ~= "UNIT_WORK_END" and event ~= "NO_OPTIONAL_EFFECT")
        or not reserved or (reserved.X .. ":" .. reserved.Y) ~= target then
      log("PvP skill probe rejected " .. entry.line .. " confirm=" .. tostring(event)
        .. " reserved=" .. tostring(reserved and reserved.X .. ":" .. reserved.Y))
      return false
    end
    local attackType = CheckAttackType(true)
    if not attackType or attackType.Type ~= "Instant" then
      log("PvP skill probe rejected " .. entry.line .. " attack type="
        .. tostring(attackType and attackType.Type))
      return false
    end
    local index = GetBattleSequenceIndex(support.parameter)
    if type(index) ~= "number" then
      log("PvP skill probe rejected " .. entry.line .. " sequence")
      return false
    end
    OnStartLastAction()
    ReflectAttackerUnitReservedDirection(active)
    CloseMenuBattleAll()
    sys_info[SysInfo.ATTACK_COMMAND_USED] = 1
    sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = 1
    SetLastUseAbilityId(active)
    BeginPlaySequenceForBattle(active, index, category, support.commandId)
    Wait(0.1)
    CheckTrapAndSlipAfterAction(active)
    DamageUnitsTrigger(active, GetDamageInfo())
    MissUnitsTrigger(active, GetMissDamageInfo())
    CheckAndGoInterruptActionByActionEnd(active)
    CheckAfterAttackSequenceTrigger()
    TriggerUnitActionEndEvent(active)
    UpdateEvaluationInfo()
    CheckBattleEndAndWork()
    log("PvP skill probe native " .. entry.line .. " sequence=" .. index)
    return true
  end

  local normalTurn = OnActiveUnitPlayer
  function OnActiveUnitPlayer(...)
    local active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
    local entry, index = findPlan(active)
    if not entry then
      if not hasUnused() then return normalTurn(...) end
      log("PvP skill probe auto pass active=" .. tostring(active))
      OnStartUnitAction()
      TriggerUnitSeriesTurnEndEvent(active)
      CheckAndGoInterruptActionByTurnEnd(active)
      return OnEndActiveUnitTurn()
    end
    used[index] = true
    OnPreStartActiveUnitCommandSelect()
    SetBattleCursorVisibility(false)
    local before = snapshotUnits()
    log("PvP skill probe begin " .. entry.line .. " active=" .. tostring(active))
    local result = castSkill(active, entry)
    log("PvP skill probe " .. (result and "ok" or "reject") .. " " .. entry.line)
    reportChanges(before, snapshotUnits(), "cast " .. entry.skill)
    if g_GameEnd ~= 0 then return end
    TriggerUnitSeriesTurnEndEvent(active)
    CheckAndGoInterruptActionByTurnEnd(active)
    OnEndActiveUnitTurn()
  end
  log("PvP skill probe ready plan=" .. #plan .. " status enums=" .. #statusEnums)
end
