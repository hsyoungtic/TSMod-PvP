-- Observe the stock turret manager through the isolated effects bridge.
local fieldTurretReadProbe = {}
do
  local installed = false
  local nativeCheck = CheckAndActivationTrapOnMap
  local errors = {
    [-1] = "absent",
    [-2] = "invalid-query",
    [-3] = "manager-unavailable",
    [-4] = "invalid-registry",
    [-5] = "grid-unavailable",
  }

  function fieldTurretReadProbe.marker()
    return type(nativeCheck) == "function" and nativeCheck("@U:") == -27121
  end

  local function read(query, max)
    local result = nativeCheck("@U:" .. query)
    if type(result) == "number" and result >= 0 and (not max or result <= max) and result % 1 == 0 then
      return result
    end
    return nil, errors[result] or "invalid-result"
  end

  local function readDirection(slot)
    local raw = nativeCheck("@U:D" .. slot)
    if type(raw) ~= "number" or raw % 1 ~= 0 or raw < -2147483648 or raw > 2147483647 then return nil end
    -- The integer binding transports the signed bits of a native float.
    local sign = raw < 0 and -1 or 1
    local bits = raw % 2147483648
    local exponent, fraction = math.floor(bits / 8388608), bits % 8388608
    if exponent == 255 then return nil end
    if exponent == 0 then return sign * fraction * 2 ^ -149 end
    return sign * (1 + fraction / 8388608) * 2 ^ (exponent - 127)
  end

  function fieldTurretReadProbe.read()
    if not fieldTurretReadProbe.marker() then return nil, "bridge-unavailable" end
    local count, reason = read("C", 64)
    if not count then return nil, reason end

    local entries = {}
    for index = 0, count - 1 do
      local slot = string.format("%02d", index)
      local id, identityError = read("I" .. slot)
      if not id then
        entries[#entries + 1] = {slot = index, error = identityError}
      else
        local grid, gridError = read("P" .. slot, 65535)
        entries[#entries + 1] = {
          slot = index, id = id,
          x = grid and grid % 256 or nil,
          y = grid and math.floor(grid / 256) or nil,
          gridError = gridError,
          direction = readDirection(slot),
          attacks = read("A" .. slot),
          sequences = read("S" .. slot),
        }
      end
    end
    return entries
  end

  local function snapshot()
    local entries, reason = fieldTurretReadProbe.read()
    if not entries then return "result=" .. reason end
    local details = {}
    for _, entry in ipairs(entries) do
      if entry.id then
        local cell = entry.x and entry.x .. ":" .. entry.y or entry.gridError
        details[#details + 1] = string.format("slot=%d id=%d cell=%s directionDeg=%s attacks=%s sequences=%s",
          entry.slot, entry.id, cell, tostring(entry.direction), tostring(entry.attacks), tostring(entry.sequences))
      else
        details[#details + 1] = string.format("slot=%d result=%s", entry.slot, entry.error)
      end
    end
    return string.format("slots=%d actors=[%s]", #entries, table.concat(details, ","))
  end

  function fieldTurretReadProbe.install()
    if installed then return true end
    if not fieldTurretReadProbe.marker() then return false end
    installed = true
    local tracking = false
    local interrupt

    local function logSnapshot(phase, details)
      log("PvP turret read phase=" .. phase .. " " .. details)
    end

    local originalSequence = BeginPlaySequenceForBattle
    if type(originalSequence) == "function" then
      function BeginPlaySequenceForBattle(actor, index, category, skill, ...)
        if skill ~= "BATTLE_ABILITY_TURRET" then
          return originalSequence(actor, index, category, skill, ...)
        end
        tracking = true
        logSnapshot("before-cast", "actor=" .. tostring(actor) .. " " .. snapshot())
        local function after(...)
          logSnapshot("after-cast", "actor=" .. tostring(actor) .. " " .. snapshot())
          return ...
        end
        return after(originalSequence(actor, index, category, skill, ...))
      end
    end

    local function sample(phase)
      local details = snapshot()
      if details == interrupt.last then return end
      interrupt.last = details
      logSnapshot(phase, "active=" .. tostring(interrupt.active) .. " " .. details)
    end

    local originalAutoAttack = AutoAttackImpl
    if type(originalAutoAttack) == "function" then
      function AutoAttackImpl(active, ...)
        if not tracking then return originalAutoAttack(active, ...) end
        local previous = interrupt
        interrupt = {active = active, last = snapshot()}
        local function after(...)
          sample("after-interrupt")
          interrupt = previous
          return ...
        end
        return after(originalAutoAttack(active, ...))
      end
    end

    local originalActive = GetSequenceCurrentActiveUnit
    if type(originalActive) == "function" then
      function GetSequenceCurrentActiveUnit(...)
        local function after(...)
          if interrupt then sample("active-sequence") end
          return ...
        end
        return after(originalActive(...))
      end
    end

    local originalDamage = DamageUnitsTrigger
    if type(originalDamage) == "function" then
      function DamageUnitsTrigger(...)
        local function after(...)
          if interrupt then sample("after-damage-trigger") end
          return ...
        end
        return after(originalDamage(...))
      end
    end

    log("PvP turret read probe ready")
    return true
  end
end

if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.effects-probe") == "trace" and not fieldTurretReadProbe.install() then
  log("PvP turret read probe unavailable")
end
