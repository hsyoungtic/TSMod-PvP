-- Build-only scripted turn driver for the isolated dual-end title PvP lab.
-- Appended after steam_match.lua when the build uses --skill-probe. It stays
-- inert for normal builds because the marker file is absent.
-- Enable per runtime with "trace" in TSMod_TitlePvP.skill-probe and list the
-- local side's casts in TSMod_TitlePvP.skill-cast, one per line:
--   cast <side>-<slot> <SKILL_ID> <x>:<y>
-- The host executes the same native selection sequence the proven guest-order
-- replay uses; the guest submits a native_begin order to the host.
if setup and TSModTitlePvPActive and setup.steam
    and type(TSModInstallSteamProbe) == "function"
    and readLine("TSMod_TitlePvP.skill-probe") == "trace" then
  local stockDialog = DoMessageDialogChoice
  function DoMessageDialogChoice(text, yes, no)
    if type(text) == "string" and text:match("^Steam PvP: Player %d+$") then
      log("PvP steam probe auto ready " .. text)
      return 0
    end
    return stockDialog(text, yes, no)
  end
  local plan = {}
  do
    local file = io.open("TSMod_TitlePvP.skill-cast", "rb")
    if file then
      local data = file:read("*a")
      file:close()
      for line in tostring(data):gmatch("[^\r\n]+") do
        local side, slot, skill, x, y = line:match("^cast%s+(%d+)%-(%d+)%s+([%w_]+)%s+(%d+):(%d+)%s*$")
        if side then
          plan[#plan + 1] = {key = side .. "-" .. slot, skill = skill,
            x = tonumber(x), y = tonumber(y), line = line}
        end
      end
    end
  end
  local used = {}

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
    local actor = api.actors[state.active]
    local support = actor and (actor.nativeSkills or {})[entry.skill]
    if type(support) ~= "table" then return nil end
    if type(support.commandId) ~= "string" or type(support.parameter) ~= "string" then return nil end
    return support
  end

  -- Self-only skills (Sprint, Fortress) anchor on the caster's current tile so
  -- the plan does not have to repeat an exact cell after any handoff drift.
  local function targetOf(state, entry, support)
    if tonumber(support.maximum) == 0 then return state.units[state.active].cell end
    return entry.x .. ":" .. entry.y
  end

  local function inRange(state, target, support)
    local minimum = tonumber(support.minimum) or 0
    local maximum = tonumber(support.maximum) or 1
    local distance = manhattan(state.units[state.active].cell, target)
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
    if setup.seat == 2 and state.hostActions then
      log("PvP steam probe order " .. entry.line .. " active=" .. tostring(state.active))
      return api.submitOrder(state, "native_begin", entry.skill .. "@" .. target)
    end
    local category = entry.skill == "basic" and ATK_CAT_WEAPON or ATK_CAT_ABILITY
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
    if (outcome ~= "UNIT_WORK_END" and outcome ~= "NO_OPTIONAL_EFFECT")
        or reserved ~= target then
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
    OnStartLastAction()
    log("PvP steam probe native " .. entry.line .. " sequence="
      .. tostring(GetBattleSequenceIndex(support.parameter)))
    local continues = not state.moved or state.actionsLeft > 1 or support.continues
    -- No existing lease: executeNativeAttack sends native_begin itself. The
    -- probe flag in steam_match.lua suppresses the interactive facing prompt.
    api.execute(state, name, selected, entry.skill, target, continues, support, nil, nil, true)
    return true
  end

  local function facing(api, name) return api.directionName(name) or "north" end

  local function probe(state, name, api)
    local index, entry
    for candidate, planEntry in ipairs(plan) do
      if not used[candidate] and planEntry.key == state.active then
        index, entry = candidate, planEntry
        break
      end
    end
    if not entry then return "wait", facing(api, name) end
    local support = supportFor(api, state, entry)
    if not support then
      used[index] = true
      log("PvP steam probe skipped " .. entry.line .. " catalog")
      return "wait", facing(api, name)
    end
    local target = targetOf(state, entry, support)
    if support.tp and state.units[state.active].tp < support.tp then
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
    used[index] = true
    log("PvP steam probe begin " .. entry.line .. " active=" .. tostring(state.active))
    local ok = cast(api, state, name, entry, support, target)
    log("PvP steam probe " .. (ok and "ok" or "reject") .. " " .. entry.line)
    if not ok then return "wait", facing(api, name) end
    return nil
  end

  TSModInstallSteamProbe(probe)
  log("PvP steam skill probe ready seat=" .. tostring(setup.seat) .. " plan=" .. #plan)
end
