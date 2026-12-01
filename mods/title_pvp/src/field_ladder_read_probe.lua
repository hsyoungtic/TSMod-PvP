-- Observe stock ladder registrations in the isolated effects lab.
local fieldLadderReadProbe = {}
do
  local installed = false
  local nativeCount = GetStatusEffectCount
  local registryNames = {"type1", "type2", "deferred"}
  local ladderSkills = {BATTLE_ABILITY_LADDER = true, BATTLE_ABILITY_LADDER_2 = true}
  local fields = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "I", "O", "T"}
  local errors = {
    [-20001] = "absent", [-20002] = "invalid-query", [-20003] = "manager-unavailable",
    [-20004] = "invalid-registry",
  }

  function fieldLadderReadProbe.marker()
    return type(nativeCount) == "function" and nativeCount("@L:") == -27122
  end

  local function read(query, min, max)
    local result = nativeCount("@L:" .. query)
    if errors[result] then return errors[result] end
    if type(result) == "number" and result >= min and result <= max and result % 1 == 0 then
      return result
    end
    return "invalid-result"
  end

  function fieldLadderReadProbe.read()
    if not fieldLadderReadProbe.marker() then return nil, "bridge-unavailable" end
    local registries = {}
    for index, name in ipairs(registryNames) do
      local count = read(index .. "C", 0, 64)
      local registry = {name = name, count = count, entries = {}}
      registries[index] = registry
      if type(count) == "number" then
        for slot = 0, count - 1 do
          local stem = string.format("%d%02d", index, slot)
          local row = {slot = slot}
          registry.entries[#registry.entries + 1] = row
          for _, field in ipairs(fields) do
            row[field] = read(stem .. field, -2147483648, 2147483647)
          end
        end
      end
    end
    return registries
  end

  local function snapshot()
    local registries, reason = fieldLadderReadProbe.read()
    if not registries then return "result=" .. reason end
    local details = {}
    for _, registry in ipairs(registries) do
      local entries = {}
      for _, entry in ipairs(registry.entries) do
        entries[#entries + 1] = string.format(
          "slot=%d id=%s actor=%s type=%s endpoints=%s:%s:%s->%s:%s:%s heights=%s:%s warpIds=%s:%s",
          entry.slot, entry.I, entry.O, entry.T, entry["0"], entry["1"], entry["2"],
          entry["3"], entry["4"], entry["5"], entry["6"], entry["7"], entry["8"], entry["9"])
      end
      details[#details + 1] = string.format("%s=%s[%s]", registry.name, registry.count, table.concat(entries, ","))
    end
    return table.concat(details, " ")
  end

  function fieldLadderReadProbe.install()
    if installed then return true end
    if not fieldLadderReadProbe.marker() then return false end
    installed = true
    local lastSnapshot

    local function report(phase, context, force)
      local details = snapshot()
      if force or details ~= lastSnapshot then
        log("PvP ladder read phase=" .. phase .. context .. " " .. details)
        lastSnapshot = details
      end
    end

    local originalCast = BeginPlaySequenceForBattle
    if type(originalCast) == "function" then
      function BeginPlaySequenceForBattle(actor, sequence, category, skill, ...)
        if not ladderSkills[skill] then return originalCast(actor, sequence, category, skill, ...) end
        local context = " skill=" .. skill .. " actor=" .. tostring(actor)
        report("before-cast", context, true)
        local function after(...)
          report("after-cast", context, true)
          return ...
        end
        return after(originalCast(actor, sequence, category, skill, ...))
      end
    end

    local function observe(original, phase)
      if type(original) ~= "function" then return original end
      return function(...)
        local function after(...)
          if lastSnapshot then report(phase, "") end
          return ...
        end
        return after(original(...))
      end
    end
    TriggerUnitMoveEndEvent = observe(TriggerUnitMoveEndEvent, "after-move")
    CheckAndGoInterruptActionByTurnEnd = observe(CheckAndGoInterruptActionByTurnEnd, "turn-end")
    CheckAndGoInterruptActionByPreStartActiveUnit =
      observe(CheckAndGoInterruptActionByPreStartActiveUnit, "before-turn-input")

    log("PvP ladder read probe ready")
    return true
  end
end

if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.effects-probe") == "trace" and not fieldLadderReadProbe.install() then
  log("PvP ladder read probe unavailable")
end
