-- Build-only scripted turn driver for the isolated dual-end title PvP lab.
-- Appended after steam_match.lua when the build uses --skill-probe. It stays
-- inert for normal builds because the marker file is absent.
-- Enable per runtime with "trace" in TSMod_TitlePvP.skill-probe and list the
-- local side's casts in TSMod_TitlePvP.skill-cast, one per line:
--   cast <side>-<slot> <SKILL_ID> <x>:<y> (or a live seat-slot target), with optional eight-way dN
--   cast <side>-<slot> BATTLE_ABILITY_SWAP_DECOY decoy
--   cast <side>-<slot> basic turret (wait for the opposing turret)
--   finish (continue with basic attacks after the scripted casts)
-- The host executes the same native selection sequence the proven guest-order
-- replay uses; the guest submits a native_begin order to the host.
if setup and TSModTitlePvPActive and setup.steam
    and type(TSModInstallSteamProbe) == "function"
    and readLine("TSMod_TitlePvP.skill-probe") == "trace" then
  if setup.seat == 1 then
    local function traceNative(name, label)
      local original = _G[name]
      if type(original) ~= "function" then return end
      _G[name] = function(...)
        log("PvP sequence probe " .. label .. " start " .. tostring((...)))
        local result = original(...)
        log("PvP sequence probe " .. label .. " returned " .. tostring(result))
        return result
      end
    end
    traceNative("UseMimicAbilityCheck", "mimic check")
    traceNative("PlaySequenceForBattleSimpleAbility", "simple ability")
    traceNative("PlaySequenceForBattle", "attack")
    traceNative("PlaySequence", "event")
    local retry = _retry
    if type(retry) == "function" then
      function _retry(callback, ...)
        if callback ~= SYS_WaitSequencePlaying then return retry(callback, ...) end
        log("PvP sequence probe wait start")
        local result = retry(callback, ...)
        log("PvP sequence probe wait returned")
        return result
      end
    end
  end
  local stockDialog = DoMessageDialogChoice
  function DoMessageDialogChoice(text, yes, no)
    if type(text) == "string" and text:match("^Steam PvP: Player %d+$") then
      log("PvP steam probe auto ready " .. text)
      return 0
    end
    return stockDialog(text, yes, no)
  end
  local plan, finishMatch = {}, false
  do
    local file = io.open("TSMod_TitlePvP.skill-cast", "rb")
    if file then
      local data = file:read("*a")
      file:close()
      for line in tostring(data):gmatch("[^\r\n]+") do
        if line == "finish" then finishMatch = true end
        local key, skill, target = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+([%d:%-]+)%s*$")
        local direction, charged, poisoned, buffed, destination, via, trap
        if not key then
          key, skill, target, via = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+([%d:%-]+)%s+via%s+(%d+:%d+)%s*$")
        end
        if not key then
          key, skill, target, via = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+([%d:%-]+)%s+via%-trap%s+(%d+:%d+)%s*$")
          trap = key ~= nil
        end
        if not key then
          key, skill, target = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+charged%-([12]%-[1-9])%s*$")
          charged = key ~= nil
        end
        if not key then
          key, skill, target = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+poisoned%-([12]%-[1-9])%s*$")
          poisoned = key ~= nil
        end
        if not key then
          key, skill, target = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+buffed%-([12]%-[1-9])%s*$")
          buffed = key ~= nil
        end
        if not key then
          key, skill, target = line:match("^cast%s+(%d+%-%d+)%s+(BATTLE_ABILITY_SWAP_DECOY)%s+(decoy)%s*$")
        end
        if not key then
          key, skill, target = line:match("^cast%s+(%d+%-%d+)%s+(basic)%s+(turret)%s*$")
        end
        if not key then
          key, skill, target, direction = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+([%d:%-]+)%s+d([0-7])%s*$")
        end
        if not key then
          key, skill, target, destination = line:match("^cast%s+(%d+%-%d+)%s+([%w_]+)%s+([%d:%-]+)%s+(%d+:%d+)%s*$")
        end
        if key then
          plan[#plan + 1] = {key = key, skill = skill, target = target, direction = direction, charged = charged,
            destination = destination, poisoned = poisoned, buffed = buffed, via = via, trap = trap, line = line}
        end
      end
    end
  end
  local used = {}
  if finishMatch then
    local stockMessage = BattleOrderMenuMessageDialog
    function BattleOrderMenuMessageDialog(text, ...)
      if text == "Steam PvP: Victory" or text == "Steam PvP: Defeat" or text == "Steam PvP: Draw" then return end
      return stockMessage(text, ...)
    end
  end

  local function manhattan(a, b)
    local ax, ay = a:match("^(%d+):(%d+)$")
    local bx, by = b:match("^(%d+):(%d+)$")
    if not ax or not bx then return 999 end
    return math.abs(ax - bx) + math.abs(ay - by)
  end

  local function cancel()
    OnCancelClick()
    if IsInBattleUnitSelectActionTargetMode() then OnCloseBattleCommandMenu() end
    ClearCellInfo()
  end

  local function confirm()
    for _ = 1, 40 do
      local event = PeekMessage()
      if event then return event end
      Wait(0.05)
    end
  end

  local function supportFor(api, state, entry)
    local support = api.support(state, entry.skill)
    if type(support) ~= "table" then return nil end
    if type(support.commandId) ~= "string" or type(support.parameter) ~= "string" then return nil end
    return support
  end

  -- Self-only skills (Sprint, Fortress) anchor on the caster's current tile so
  -- the plan does not have to repeat an exact cell after any handoff drift.
  local function targetOf(state, entry, support)
    if entry.target == "turret" then
      for _, object in pairs(state.fieldObjects or {}) do
        if object.kind == "turret" and object.source:sub(1, 1) ~= state.active:sub(1, 1) then
          return object.cell
        end
      end
      return nil
    end
    if support.fieldObject == "decoy_swap" then
      for _, object in pairs(state.fieldObjects or {}) do
        if object.kind == "decoy" and object.source == state.active then return object.cell end
      end
      return nil
    end
    if tonumber(support.maximum) == 0 then return entry.via or state.units[state.active].cell end
    if entry.target:find("-", 1, true) then
      local unit = state.units[entry.target]
      return unit and unit.hp > 0 and unit.cell or nil
    end
    return entry.target
  end

  local function inRange(state, target, support, origin)
    local minimum = tonumber(support.minimum) or 0
    local maximum = tonumber(support.maximum) or 1
    local distance = manhattan(origin or state.units[state.active].cell, target)
    return minimum <= distance and distance <= maximum
  end

  local function approach(state, target)
    local best, bestDistance
    for _, cell in ipairs(state.reach or {}) do
      local distance = manhattan(cell, target)
      if not bestDistance or distance < bestDistance then best, bestDistance = cell, distance end
    end
    return best
  end

  local function cast(api, state, name, entry, support, target)
    local direction = support.fieldTemplate == "BATTLE_TRAP_SPRING" and (entry.direction or "0")
    local destination = direction and "d" .. direction or entry.destination
    if setup.seat == 2 and state.hostActions and not state.previewCell then
      log("PvP steam probe order " .. entry.line .. " active=" .. tostring(state.active))
      return api.submitOrder(state, "native_begin", entry.skill .. "@" .. target .. (destination and "@" .. destination or ""))
    end
    local category = support.stockItem and ATK_CAT_ITEM or (entry.skill == "basic" and ATK_CAT_WEAPON or ATK_CAT_ABILITY)
    local tx, ty = target:match("^(%d+):(%d+)$")
    SetActionInputMode(INPUT_MODE_ON_STAGE)
    SetBattleCursorMoveLock(false)
    OnStartUnitAction()
    AttachBattleCursorToActiveUnit()
    SetCurrentAttackCommand(name, "UNIT_ATTACK", category, support.commandId, "")
    ChangeBattleUnitAttackMode(category, support.commandId)
    MoveBattleCursor(tonumber(tx), tonumber(ty))
    Wait(0.4)
    local cursor = api.cellKey()
    if cursor ~= target then
      cancel()
      log("PvP steam probe rejected " .. entry.line .. " cursor=" .. tostring(cursor)
        .. " target=" .. target)
      return false
    end
    local decision = DecideAITarget()
    if decision ~= 0 and not state.optionalTargets then
      cancel()
      log("PvP steam probe rejected " .. entry.line .. " decode=" .. tostring(decision))
      return false
    end
    local outcome = confirm()
    local reserved = api.coordinate(GetAttackTargetCoordinate())
    local confirmed = direction and outcome == "OPTIONAL_EFFECT_ATTACKTARGET_ROTATE" and api.confirmTrapDirection(direction)
      or entry.destination and outcome == "OPTIONAL_EFFECT_ATTACKTARGET_MOVE" and api.confirmSecondaryDestination(destination)
      or not destination and (outcome == "UNIT_WORK_END" or outcome == "NO_OPTIONAL_EFFECT")
    if not confirmed or reserved ~= target then
      cancel()
      log("PvP steam probe rejected " .. entry.line .. " confirm=" .. tostring(outcome)
        .. " reserved=" .. tostring(reserved))
      return false
    end
    local selected = GetCurrentAttackCommand()
    if not selected or selected.Category ~= category or selected.AttackParam ~= support.parameter then
      cancel()
      log("PvP steam probe rejected " .. entry.line .. " parameter="
        .. tostring(selected and selected.AttackParam))
      return false
    end
    if state.previewCell then return api.confirmedMoveCast(state, entry.skill, reserved, destination) end
    OnStartLastAction()
    log("PvP steam probe native " .. entry.line .. " sequence="
      .. tostring(GetBattleSequenceIndex(support.parameter)))
    local continues = not state.moved or state.actionsLeft > 1 or support.continues
      or support.stockItem and not state.doubleItemPending
    -- No existing lease: executeNativeAttack sends native_begin itself. The
    -- probe flag in steam_match.lua suppresses the interactive facing prompt.
    api.execute(state, name, selected, entry.skill, target, continues, support, nil, destination, true)
    return true
  end

  local function facing(api, name) return api.directionName(name) or "north" end

  local function fight(state, name, api)
    local basic = {skill = "basic"}
    local support = supportFor(api, state, basic)
    if not support then return "wait", facing(api, name) end
    local foes = {}
    for key, unit in pairs(state.units) do
      if unit.hp > 0 and key:sub(1, 1) ~= state.active:sub(1, 1) then
        foes[#foes + 1] = key
      end
    end
    table.sort(foes, function(a, b)
      local origin = state.units[state.active].cell
      local da, db = manhattan(origin, state.units[a].cell), manhattan(origin, state.units[b].cell)
      return da == db and a < b or da < db
    end)
    if state.actionsLeft > 0 then
      for _, key in ipairs(foes) do
        local target = state.units[key].cell
        if inRange(state, target, support) then
          basic.line = "basic " .. state.active .. " -> " .. key
          if cast(api, state, name, basic, support, target) then return nil end
        end
      end
    end
    if not state.moved and foes[1] then
      local target = state.units[foes[1]].cell
      local cell = approach(state, target)
      if cell and manhattan(cell, target) < manhattan(state.units[state.active].cell, target) then
        return "move", cell
      end
    end
    return "wait", facing(api, name)
  end

  local function probe(state, name, api)
    local index, entry
    for candidate, planEntry in ipairs(plan) do
      if not used[candidate] and planEntry.key == state.active then
        index, entry = candidate, planEntry
        break
      end
    end
    if not entry then
      if finishMatch then return fight(state, name, api) end
      return "wait", facing(api, name)
    end
    if entry.skill == "BATTLE_ABILITY_COPY_ABILITY" and entry.copyRevision then
      if (state.mimicCopies or {})[state.active] then
        used[index] = true
        log("PvP steam probe ok " .. entry.line .. " copy registered")
        return nil
      end
      if state.revision <= entry.copyRevision or state.actionsLeft <= 0 then
        return "wait", facing(api, name)
      end
      if entry.copyAttempts >= 5 then
        used[index] = true
        log("PvP steam probe reject " .. entry.line .. " no copied command after five casts")
        return "wait", facing(api, name)
      end
    end
    if entry.skill == "move" or entry.skill == "step_trap" then
      local unit = state.units[state.active]
      local trapPresent = false
      for _, object in pairs(state.fieldObjects or {}) do
        if object.kind == "trap" and object.cell == entry.target then trapPresent = true end
      end
      if unit.cell == entry.target or entry.triggerPending and not trapPresent then
        used[index] = true
        log("PvP steam probe ok " .. entry.line .. " reached=" .. unit.cell .. " hp=" .. unit.hp)
        return "wait", facing(api, name)
      end
      if entry.skill == "step_trap" and not trapPresent then return "wait", facing(api, name) end
      if not state.moved then
        local cell = approach(state, entry.target)
        if cell and manhattan(cell, entry.target) < manhattan(unit.cell, entry.target) then
          local leg = unit.cell .. " -> " .. cell
          if entry.moveLeg == leg then
            entry.moveAttempts = entry.moveAttempts + 1
          else
            entry.moveLeg = leg
            entry.moveAttempts = 1
          end
          if entry.moveAttempts > 2 then
            used[index] = true
            log("PvP steam probe reject " .. entry.line .. " repeated move " .. leg)
            return "wait", facing(api, name)
          end
          entry.triggerPending = cell == entry.target and trapPresent
          return "move", cell
        end
      end
      return "wait", facing(api, name)
    end
    if state.actionsLeft <= 0 then return "wait", facing(api, name) end
    local support = supportFor(api, state, entry)
    if not support then
      used[index] = true
      log("PvP steam probe skipped " .. entry.line .. " catalog")
      return "wait", facing(api, name)
    end
    local target = targetOf(state, entry, support)
    if not target then
      if entry.target == "turret" then return "wait", facing(api, name) end
      used[index] = true
      log("PvP steam probe skipped " .. entry.line .. " target unavailable")
      return "wait", facing(api, name)
    end
    local cost = support.stockItem and (state.doubleItemPending and 0 or support.doubleTP) or support.tpCost
    if cost and state.units[state.active].tp < cost then
      return "wait", facing(api, name)
    end
    if entry.via then
      if state.moved or not inRange(state, target, support, entry.via) then return "wait", facing(api, name) end
      if entry.trap then
        local trapPresent = false
        for _, object in pairs(state.fieldObjects or {}) do
          if object.kind == "trap" and object.cell == entry.via then trapPresent = true end
        end
        if not trapPresent then return "wait", facing(api, name) end
      end
      used[index] = true
      local x, y = entry.via:match("^(%d+):(%d+)$")
      local function preview(choose)
        AttachBattleCursorToActiveUnit()
        OnStartUnitAction()
        ClearActiveUnitMoveableInfo()
        UpdateMoveCellInfo()
        ChangeBattleUnitMoveMode()
        SetBattleCursorMoveLock(false)
        MoveBattleCursor(tonumber(x), tonumber(y))
        Wait(0.4)
        return api.withMovePreview(state, name, entry.via, choose)
      end
      preview(function() return "cancel_move_preview" end)
      local action, payload = preview(function() return cast(api, state, name, entry, support, target) end)
      if action == "move_cast" then
        log("PvP steam probe combined order " .. payload)
        return action, payload
      end
      log("PvP steam probe reject " .. entry.line .. " movement preview")
      return "wait", facing(api, name)
    end
    if not inRange(state, target, support) then
      if state.moved then return "wait", facing(api, name) end
      local cell = approach(state, target)
      if not cell then return "wait", facing(api, name) end
      log("PvP steam probe move " .. entry.line .. " "
        .. state.units[state.active].cell .. " -> " .. cell)
      return "move", cell
    end
    if entry.charged and not state.charges[entry.target] then return "wait", facing(api, name) end
    if entry.poisoned and not (state.statuses[entry.target] or {}).P then return "wait", facing(api, name) end
    if entry.buffed and not (state.buffDurations[entry.target] or ""):find("[1-9]") then
      return "wait", facing(api, name)
    end
    if support.rain and not (state.burning or ""):find("%d+:%d+") then
      return "wait", facing(api, name)
    end
    local copy = entry.skill == "BATTLE_ABILITY_COPY_ABILITY"
    if not copy then used[index] = true end
    log("PvP steam probe begin " .. entry.line .. " active=" .. tostring(state.active))
    local ok = cast(api, state, name, entry, support, target)
    if copy and ok then
      entry.copyRevision = state.revision
      entry.copyAttempts = (entry.copyAttempts or 0) + 1
      return nil
    end
    used[index] = true
    log("PvP steam probe " .. (ok and "ok" or "reject") .. " " .. entry.line)
    if not ok then return "wait", facing(api, name) end
    return nil
  end

  TSModInstallSteamProbe(probe)
  log("PvP steam skill probe ready seat=" .. tostring(setup.seat) .. " plan=" .. #plan)
end
