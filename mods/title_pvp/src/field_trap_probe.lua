-- Formal trap observation for the isolated field-object lab.
local fieldTrapProbe = {}
do
  local skills = {
    BATTLE_ABILITY_BOOBY_TRAP = "damage",
    BATTLE_ABILITY_SPRINGBOARD = "spring",
  }
  local kind = {[0] = "damage", [1] = "spring"}
  local installed = false
  local nativeCheck = CheckTrapOnMap

  function fieldTrapProbe.marker()
    return type(nativeCheck) == "function" and nativeCheck("@T:") == -27120
  end

  local function coordinate(value)
    return type(value) == "number" and value >= 0 and value <= 255 and value % 1 == 0
  end

  function fieldTrapProbe.read(x, y, owner)
    if not coordinate(x) or not coordinate(y) then return nil, "invalid-coordinate" end
    if owner ~= nil and (type(owner) ~= "string" or #owner > 64 or not owner:match("^[A-Za-z0-9_]+$")) then
      return nil, "invalid-owner"
    end
    if not fieldTrapProbe.marker() then return nil, "bridge-unavailable" end
    local payload = string.format("@T:%03d%03d", x, y)
    local value = nativeCheck(owner and payload .. ":" .. owner or payload)
    if value == -1 then return false, "absent" end
    if value == -3 then return nil, "manager-unavailable" end
    if value == -4 then return nil, "owner-mismatch" end
    if type(value) ~= "number" or value < 0 or value >= 33554432 or value % 1 ~= 0 then
      return nil, "invalid-result"
    end
    local trapKind = kind[value % 256]
    local direction = math.floor(value / 256) % 256
    if not trapKind or direction > 7 then return nil, "unknown-trap" end
    return {
      x = x, y = y, kind = trapKind, direction = direction,
      side = math.floor(value / 65536) % 256, owner = owner,
      triggered = value >= 16777216,
    }
  end

  function fieldTrapProbe.report(phase, x, y, owner)
    local entry, reason = fieldTrapProbe.read(x, y, owner)
    local prefix = "PvP trap read phase=" .. phase .. " cell=" .. tostring(x) .. ":" .. tostring(y)
    if entry then
      log(prefix .. " kind=" .. entry.kind .. " direction=" .. entry.direction .. " side=" .. entry.side
        .. " owner=" .. (entry.owner or "unchecked") .. " triggered=" .. tostring(entry.triggered))
    else
      log(prefix .. " result=" .. reason .. (owner and " expectedOwner=" .. tostring(owner) or ""))
    end
    return entry, reason
  end

  function fieldTrapProbe.install()
    if installed then return true end
    if not fieldTrapProbe.marker() then return false end
    installed = true
    local tracked = {}

    local function sample(phase)
      for _, cell in pairs(tracked) do
        local _, reason = fieldTrapProbe.report(phase, cell.x, cell.y, cell.owner)
        if reason == "absent" then tracked[cell.key] = nil end
      end
    end

    local originalSequence = BeginPlaySequenceForBattle
    if type(originalSequence) == "function" then
      function BeginPlaySequenceForBattle(actor, index, category, skill, ...)
        local expected = skills[skill]
        if not expected then return originalSequence(actor, index, category, skill, ...) end
        local target = GetAttackTargetCoordinate()
        if not target or not coordinate(target.X) or not coordinate(target.Y) then
          return originalSequence(actor, index, category, skill, ...)
        end
        local x, y = target.X, target.Y
        fieldTrapProbe.report("before-cast", x, y)
        local info = type(GetAbilityTrapInfo) == "function" and GetAbilityTrapInfo()
        if type(info) == "table" then
          log("PvP trap setup skill=" .. skill .. " preview=" .. tostring(info.directionTrapObjectName)
            .. " object=" .. tostring(info.spawnTrapObjectName)
            .. " activation=" .. tostring(info.trapActiveParamName)
            .. " ability=" .. tostring(info.abilityGopId))
        end
        local function placed(...)
          local key = x .. ":" .. y
          tracked[key] = {key = key, x = x, y = y, owner = actor}
          local entry = fieldTrapProbe.report("after-cast", x, y, actor)
          if entry and entry.kind ~= expected then
            log("PvP trap cast read kind-mismatch expected=" .. expected .. " actual=" .. entry.kind)
          end
          return ...
        end
        return placed(originalSequence(actor, index, category, skill, ...))
      end
    end

    local function observe(original, phase)
      if type(original) ~= "function" then return original end
      local function after(...)
        sample(phase)
        return ...
      end
      return function(...) return after(original(...)) end
    end

    local function actorCell(actor)
      local cell = type(GetActorMapGridLocation) == "function" and GetActorMapGridLocation(actor)
      return cell and cell.X ~= nil and cell.Y ~= nil and cell.X .. ":" .. cell.Y or "-"
    end

    local originalActivation = activationTrap
    if type(originalActivation) == "function" then
      function activationTrap(actor, ...)
        if not next(tracked) then return originalActivation(actor, ...) end
        local start = actorCell(actor)
        local function activated(result, ...)
          if result == 0 or result == 1 then
            log("PvP trap read victim=" .. tostring(actor) .. " result=" .. result
              .. " start=" .. start .. " end=" .. actorCell(actor))
            sample("after-activation")
          end
          return result, ...
        end
        return activated(originalActivation(actor, ...))
      end
    end

    local originalWaitPath = WaitActorPathMoving
    if type(originalWaitPath) == "function" then
      function WaitActorPathMoving(actor, ...)
        local function arrived(...)
          local trapMove = sys_info and SysInfo and sys_info[SysInfo.IS_MOVE_END_WITH_TRAP]
          if type(trapMove) == "number" and trapMove > 0 then
            log("PvP trap read interrupted-move actor=" .. tostring(actor)
              .. " stopped=" .. actorCell(actor) .. " flag=" .. trapMove)
          end
          sample("after-path")
          return ...
        end
        return arrived(originalWaitPath(actor, ...))
      end
    end
    CheckTrapKnockBackDamageAtGimmick = observe(CheckTrapKnockBackDamageAtGimmick, "after-knockback")
    OnEndActiveUnitTurn = observe(OnEndActiveUnitTurn, "after-handoff")
    OnPreStartActiveUnitCommandSelect = observe(OnPreStartActiveUnitCommandSelect, "after-turn-start")
    log("PvP trap read probe ready")
    return true
  end
end

if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.effects-probe") == "trace" and not fieldTrapProbe.install() then
  log("PvP trap read probe unavailable")
end
