if setup and setup.steam and TSModTitlePvPActive then
  local stateFile = "TSMod_TitlePvP.steam-state"
  local commandFile = "TSMod_TitlePvP.steam-command"
  -- Build-only hook for the scripted dual-end probe. Production builds and
  -- normal matches never install it, so order() keeps handling real input.
  local steamProbeOrder
  local steamProbeApi
  local mimic = {copy = "BATTLE_ABILITY_COPY_ABILITY",
    installed = {}}
  function mimic.eligible(source, skill)
    return steamActors[source] and originalCopyFlags and originalCopyFlags[skill] == true
  end
  function mimic.chargeCommand(actor, charge)
    if charge.source then return originalCopySkills and originalCopySkills[charge.skill] end
    return (steamActors[actor].nativeSkills or {})[charge.skill]
  end
  local steamProbeAuto = false
  function TSModInstallSteamProbe(callback) steamProbeOrder = callback; steamProbeAuto = true end
  local objectAdapters, objectReader
  local observedObjects
  local chargeObservation = {events = {}, recorded = {}, mirroredRevision = 0, displayed = {}}
  local guestHandoff = {}
  if setup.seat == 2 then
    local nativeTurnStartInterrupt = CheckAndGoInterruptActionByActiveUnitTurnStart
    function CheckAndGoInterruptActionByActiveUnitTurnStart(...)
      -- The replicas must not trigger traps or automatic attacks when the display clock selects a unit.
      if not TSModTitlePvPActive then return nativeTurnStartInterrupt(...) end
    end
  end
  local wallCells, releasedWallCells = {}, {}
  local refreshWallMoveRange = false
  local function fieldObjectAdapters()
    if not objectAdapters then
      objectAdapters = {wall = setup.seat == 1 and fieldObjects.wallAuthority() or fieldObjects.wallMirror()}
      if setup.seat == 1 then
        objectAdapters.decoy = fieldObjects.decoyAuthority()
      else
        objectAdapters.decoy = fieldObjects.decoyMirror(function(source)
          local side, slot = source:match("^([12])%-(%d+)$")
          local fighter = side and setup.teams[tonumber(side)][tonumber(slot)]
          if not fighter then return end
          return fighter.level, tonumber(side) == setup.seat and ETeamIdTEAM_A or ETeamIdTEAM_B
        end)
      end
      local function resolveSource(source)
        local actor = steamActors[source]
        if not actor then return end
        return actor.name, tonumber(source:sub(1, 1)) == setup.seat and ETeamIdTEAM_A or ETeamIdTEAM_B
      end
      if fieldLadderReplica and fieldLadderReplica.available() then
        objectAdapters.ladder = setup.seat == 1 and fieldLadderReplica.authority() or fieldLadderReplica.mirror(resolveSource)
      end
      if fieldTrapReplica and fieldTrapReplica.available(setup.seat == 2) then
        objectAdapters.trap = setup.seat == 1 and fieldTrapReplica.authority(setup.map.battlefield, resolveSource)
          or fieldTrapReplica.mirror(resolveSource)
      end
      if fieldTurretReplica and fieldTurretReplica.available(setup.seat == 2) then
        objectAdapters.turret = setup.seat == 1 and fieldTurretReplica.authority(resolveSource)
          or fieldTurretReplica.mirror(resolveSource)
      end
      for _, kind in ipairs({"ladder", "trap", "turret"}) do
        local adapter = objectAdapters[kind]
        if adapter and setup.seat == 1 then
          local read = adapter.read
          adapter.read = function(_, _, cast)
            return read(cast and cast.kind == kind and cast or nil)
          end
        end
      end
      objectReader = fieldObjects.combine(objectAdapters)
    end
    return objectAdapters, objectReader
  end
  local sequence = 0
  local observed = nil
  local focusedActor
  local lastAnnouncement = false
  local playedEffect
  local attackClipProbe = {}
  local freezeAttempts, fireAttempts = {}, {}
  local meltAttempts, appliedMelt = {}, {}
  local verifiedSnowClear = {}
  local appliedBulwark = {}
  local nativeBulwarkReceipts = {}
  local bulwarkAttack = "BATTLE_ATTACKPARAM_ABILITY_DEFFENCE_MEASURE"
  local removeBuffAttack = "BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL"
  local engineAdvancedRevision = nil
  local executedRemoteRevision = nil
  local nativeTurnBar = false
  local guestBarRevision, guestBarRetryRevision
  local spectator = false
  local restoreSelectionCamera = true
  local guestOrder
  local directions = {"north", "east", "south", "west"}
  local legacyStatusKinds = {"P", "B", "S"}
  local legacyStatusSlots = {P = true, B = true, S = true}
  local statusKinds = {"P", "B", "S", "R", "I", "V", "F", "A", "E", "Y", "J", "L", "H", "N", "U", "O", "Q", "g", "i", "k", "z", "c", "d"}
  local windStatus = 43 -- EStatusEffect::CHANGE_WIND has no vanilla Lua constant.
  local rain = {status = 42} -- EStatusEffect::CHANGE_WEATHER
  local countedStatusKinds = {H = true, N = true, U = true, O = true}
  local statusSlotSelectors = {P = "B", B = "D", S = "C", R = "^", I = "H", V = "G", F = "V", A = "A", E = "E", Y = "N", J = "I", L = "b", H = "K", N = "M", U = "p", O = "]", Q = "F", g = "_", i = "L", k = "c", z = "i", c = "d", d = "l"}
  local statusRows = {P = {"POISON", "POISON_P019"}, B = {"BLIND"}, S = {"SLEEP"},
                      R = {"REGENE"}, I = {"IMMOVABLE"}, V = {"STEALTH"}, F = {"ABSORB_FIRE"},
                      A = {"PARALYSIS", "PARALYSIS_1T"}, E = {"SILENCE"}, Y = {"AMBUSH_BY_BOW"}, J = {"COUNTER_FIRE"},
                      L = {"DELAY_DAMAGE_1T"}, H = {"INVINCIBLE_COUNT"}, N = {"REFLECT_ICE"},
                      U = {"INVINCIBLE_COUNT_REFLECT_ICE"}, O = {"AUTO_REVIVE"}, Q = {"ANGRY", "ANGRY_1T"},
                      g = {"TEMPTATION", "TEMPTATION_1T"}, i = {"INVINCIBLE_TURN_1"},
                      k = {"CHANGE_AROUND_UNIT_PARAM"}, z = {"STOP"},
                      c = {"COVER"}, d = {"COVER_MASTER"}}
  local statusRowCodes = {POISON = "P", BLIND = "B", SLEEP = "S", POISON_P019 = "M", REGENE = "R",
                          IMMOVABLE = "I", STEALTH = "V", ABSORB_FIRE = "F", PARALYSIS = "A", SILENCE = "E", AMBUSH_BY_BOW = "Y",
                          COUNTER_FIRE = "J", DELAY_DAMAGE_1T = "L", INVINCIBLE_COUNT = "H",
                          REFLECT_ICE = "N", INVINCIBLE_COUNT_REFLECT_ICE = "U", AUTO_REVIVE = "O", PARALYSIS_1T = "W",
                          ANGRY = "Q", ANGRY_1T = "q", TEMPTATION = "g", TEMPTATION_1T = "c",
                          INVINCIBLE_TURN_1 = "i",
                          CHANGE_AROUND_UNIT_PARAM = "o", STOP = "s", COVER = "e", COVER_MASTER = "m"}
  local statusSlotByRow = {P = "P", B = "B", S = "S", M = "P", R = "R", I = "I", V = "V", F = "F", A = "A", E = "E", Y = "Y", J = "J", L = "L", H = "H", N = "N", U = "U", O = "O", W = "A", Q = "Q", q = "Q", g = "g", c = "g", i = "i", o = "k", s = "z", e = "c", m = "d"}
  local statusVisualsByCode = {}
  for row, cue in pairs(nativeStatusVisuals or {}) do
    local code = statusRowCodes[row]
    if code then statusVisualsByCode[code] = cue end
  end
  local oneTurnStatusRows = {W = true, c = true, q = true, i = true}
  local knownStatusRows = {}
  local statusAttacks = {
    P = {P = "POISON_THROW", G = "POISON_DANCE", M = "AUTO_POSION"},
    B = {B = "BLIND_ARROW", D = "DARKNESS_ARROW"},
    S = {S = "SLEEPY_DAGGER", T = "TRANQUILIZER", K = "BREAK_SKULL"},
    R = {R = "REGEN"},
    I = {}, V = {}, F = {}, A = {X = "SPARK", Z = "LIGHTNING", a = "ANGRY_SKY"}, E = {}, Y = {}, J = {}, L = {}, H = {}, N = {}, U = {}, O = {}, Q = {}, g = {},
    k = {o = "GUARDIAN"}, z = {}, i = {}, c = {e = "COVER_P001", h = "COVER"}, d = {},
  }
  local function validStatusAttack(kind, attack, row)
    local attacks = statusAttacks[kind]
    if not attacks then return false end
    if attack == "0" then return kind ~= "c" end
    if attack == "a" then return kind == "A" and row == "W" end
    return not oneTurnStatusRows[row] and attacks[attack] ~= nil
  end
  local knownStatusAttacks = {}
  local observedStatusSlots = {}
  local inventoryOpen = false

  local function inventoryCount(team, item, desired)
    local query = desired and string.format("@IW%d%02d:%s", team, desired, item)
      or string.format("@IR%d:%s", team, item)
    return GetStatusEffectCount(query)
  end

  local function syncInventory(state)
    if not state.inventory then return true end
    if not inventoryOpen then
      if type(GetStatusEffectCount) ~= "function" or GetStatusEffectCount("@I+") ~= -1 then return false end
      inventoryOpen = true
      TSModTitlePvPInventoryOpen = true
    end
    local aligned = true
    for seat, items in pairs(state.inventory) do
      local team = seat == setup.seat and 0 or 1
      for item, count in pairs(items) do
        local actual = inventoryCount(team, item)
        if actual ~= count and (setup.seat == 2 or state.active == "0-0") then
          actual = inventoryCount(team, item, count)
        end
        if actual ~= count or inventoryCount(team, item) ~= count then
          aligned = false
        elseif not observed or not observed.inventory or observed.inventory[seat][item] ~= count then
          log("Steam PvP inventory readback seat=" .. seat .. " team=" .. team .. " " .. item .. "=" .. count)
        end
      end
    end
    return aligned
  end

  local function statusRowName(name, kind, prefix)
    local index = GetStatusEffectCount(prefix .. "1:" .. name)
    local number = GetStatusEffectCount(prefix .. "2:" .. name)
    if type(index) == "number" and index > 0 and type(number) == "number" and number >= 0 then
      for _, row in ipairs(statusRows[kind]) do
        local identity = knownStatusRows[row]
        if not identity then
          local stockName = ":BATTLE_STATUSEFFECT_" .. row
          local rowIndex = GetStatusEffectCount("@F1" .. stockName)
          local rowNumber = GetStatusEffectCount("@F2" .. stockName)
          if type(rowIndex) == "number" and rowIndex > 0 and type(rowNumber) == "number" and rowNumber >= 0 then
            identity = {rowIndex, rowNumber}
            knownStatusRows[row] = identity
          end
        end
        if identity and identity[1] == index and identity[2] == number then return row end
      end
    end
    return "unmapped(" .. tostring(index) .. "/" .. tostring(number) .. ")"
  end

  local function statusSource(name, selector)
    for key, actor in pairs(steamActors) do
      local match = GetStatusEffectCount("@Q" .. selector .. ":" .. name .. ":" .. actor.name)
      if match == 1 then return key end
      if match == 2 then return "expired" end
      if match ~= 0 then return "unavailable" end
    end
    return "unmapped"
  end

  local function statusAttack(name, kind, selector, row)
    local index = GetStatusEffectCount("@A" .. selector .. "1:" .. name)
    local number = GetStatusEffectCount("@A" .. selector .. "2:" .. name)
    if index == 0 and number == 0 then return "0" end
    for code, attack in pairs(statusAttacks[kind]) do
      local identity = knownStatusAttacks[code]
      if not identity then
        local stockName = ":BATTLE_ABILITY_" .. attack
        local attackIndex = GetStatusEffectCount("@N1" .. stockName)
        local attackNumber = GetStatusEffectCount("@N2" .. stockName)
        if type(attackIndex) == "number" and attackIndex > 0 and type(attackNumber) == "number" and attackNumber >= 0 then
          identity = {attackIndex, attackNumber}
          knownStatusAttacks[code] = identity
        end
      end
      if identity and identity[1] == index and identity[2] == number
          and validStatusAttack(kind, code, statusRowCodes[row]) then return code end
    end
    local identity = tostring(index) .. "/" .. tostring(number)
    if kind ~= "c" and kind ~= "d" and statusSlotByRow[statusRowCodes[row]] == kind
        and type(index) == "number" and index > 0 and type(number) == "number" and number >= 0 then
      -- The guest can rebuild a standalone slot from its row, count and source.
      -- Cover instead needs the attack identity to rebuild its native pair.
      return "0", identity
    end
    return "unmapped(" .. identity .. ")"
  end

  local function readStatusDuration(name, kind)
    local selector = statusSlotSelectors[kind]
    local prefix = "@L" .. selector
    local actor = ":" .. name
    local actual = GetStatusEffectCount(prefix .. "0" .. actor)
    local turns = actual
    if legacyStatusSlots[kind] then turns = GetStatusEffectCount("@" .. kind .. ":" .. name) end
    local row, source, attack, nativeAttack = "-", "-", "-", nil
    if type(actual) == "number" and actual > 0 then
      row = statusRowName(name, kind, prefix)
      source = statusSource(name, selector)
      if GetStatusEffectCount("@Q:") == -1 then attack, nativeAttack = statusAttack(name, kind, selector, row) end
    end
    local sample = "turns=" .. tostring(actual) .. " legacy=" .. tostring(turns) .. " row=" .. row .. " source=" .. source
    if attack ~= "-" then sample = sample .. " attack=" .. attack end
    if nativeAttack then sample = sample .. " native_attack=" .. nativeAttack end
    local key = name .. ":" .. kind
    local previous = observedStatusSlots[key]
    if previous ~= sample then
      observedStatusSlots[key] = sample
      if previous or actual ~= 0 or turns ~= 0 then
        log("Steam PvP native status slot " .. key .. " " .. sample)
      end
    end
    return turns, row, source, actual, attack
  end

  local function hideVanillaTurnBar()
    if not nativeTurnBar and BATTLE_STATUS_AT_BAR and IsOpen(BATTLE_STATUS_AT_BAR) then
      CloseMenu(BATTLE_STATUS_AT_BAR, "")
    end
  end

  local function openBattleMenus()
    OpenMenuBattleAll()
    hideVanillaTurnBar()
  end

  local function coordinate(cell)
    if cell and type(cell.X) == "number" and type(cell.Y) == "number"
        and cell.X >= 0 and cell.Y >= 0 then
      return string.format("%d:%d", cell.X, cell.Y)
    end
  end

  local function directionName(name)
    local current = GetActorDirectionOnMap(name)
    for _, direction in ipairs(directions) do
      if current ~= nil and current == _G["CHAR_DIR_" .. direction:upper()] then return direction end
    end
  end

  local function syncNativeStats(actor, unit, overhealBridge, revision, initial)
    if not setup.nativeAttack or unit.hp == 0 then return true end
    local status = GetUnitStatus(actor.name)
    local changed = false
    if not initial and status and type(status.Hp) == "number" and status.Hp > 0 and status.Hp ~= unit.hp then
      if overhealBridge and setup.seat == 2 and unit.maxHp and unit.hp > unit.maxHp then
        AddHP(actor.name, 65536 + unit.hp)
        log("Steam PvP overheal mirror " .. actor.name .. " expected=" .. unit.hp
          .. " applied=" .. tostring((GetUnitStatus(actor.name) or {}).Hp))
      else
        AddHP(actor.name, unit.hp - status.Hp)
      end
      changed = true
    end
    if status and type(status.Tp) == "number" and type(AddTP) == "function" and status.Tp ~= unit.tp then
      AddTP(actor.name, unit.tp - status.Tp)
      changed = true
    end
    if changed then status = GetUnitStatus(actor.name) end
    local aligned = status ~= nil and (initial and type(status.Hp) == "number" and status.Hp > 0
      or status.Hp == unit.hp) and status.Tp == unit.tp
    if not aligned and revision and actor.statsMismatchRevision ~= revision then
      actor.statsMismatchRevision = revision
      log("Steam PvP stats pending " .. actor.name .. " rev=" .. revision
        .. " hp=" .. tostring(status and status.Hp) .. "/" .. unit.hp
        .. " tp=" .. tostring(status and status.Tp) .. "/" .. unit.tp)
    end
    return aligned
  end

  local function syncPlacement(actor, unit, revision, temporaryCell)
    local position = GetActorMapGridLocation(actor.name)
    local currentCell = coordinate(position)
    local facing = _G["CHAR_DIR_" .. unit.facing:upper()]
    if not currentCell then return false end
    local desired = temporaryCell or unit.cell
    if currentCell ~= desired or (facing and GetActorDirectionOnMap(actor.name) ~= facing) then
      local x, y = desired:match("^(%d+):(%d+)$")
      position.X, position.Y = tonumber(x), tonumber(y)
      SetActorMapGridLocation(actor.name, position, facing or GetActorDirectionOnMap(actor.name), 0, 0)
      local actual = coordinate(GetActorMapGridLocation(actor.name))
      if currentCell ~= desired or actual ~= desired then
        log("Steam PvP grid " .. actor.name .. " rev=" .. revision .. " local=" .. currentCell
          .. " expected=" .. desired .. " applied=" .. tostring(actual))
      end
      return actual == desired and (not facing or GetActorDirectionOnMap(actor.name) == facing)
    end
    return true
  end

  local function snapshot()
    local file = io.open(stateFile, "rb")
    if not file then return nil end
    local raw = file:read(16385)
    file:close()
    if not raw or #raw > 16384 then return nil end
    local header, ready, reachable, units, turns, completed, frozen, bulwark, remote, visual =
      raw:match("^([^|]+)|([^|]+)|([^|]+)|([^|]+)|([^|]+)|([^|]+)|([^|]+)|([^|]+)|([^|]+)|([^\r\n]+)")
    if not header then return nil end
    local doubleItemPending = visual:sub(-5) == "|DI:1"
    if doubleItemPending then visual = visual:sub(1, -6) end
    local visualWithoutWeather, weather = visual:match("^(.-)|WX:([0-6-])$")
    if visualWithoutWeather then
      visual = visualWithoutWeather
    elseif visual:find("|WX:", 1, true) then
      return nil
    end
    local visualWithoutWind, wind = visual:match("^(.-)|WN:([0-3-])$")
    if visualWithoutWind then
      visual = visualWithoutWind
    elseif visual:find("|WN:", 1, true) then
      return nil
    end
    local visualWithoutFunds, hostFunds, guestFunds = visual:match("^(.-)|G:(%d+):(%d+)$")
    if visualWithoutFunds then
      visual = visualWithoutFunds
      hostFunds, guestFunds = tonumber(hostFunds), tonumber(guestFunds)
      if hostFunds > 100000 or guestFunds > 100000 then return nil end
    elseif visual:find("|G:", 1, true) then
      return nil
    end
    local visualWithoutMimic, mimicText = visual:match("^(.-)|MC:([A-Z0-9_:;%-]+)$")
    visual = visualWithoutMimic or visual
    local visualWithoutOffer, offerSource, offerSkill = visual:match("^(.-)|MO:([12]%-[1-9]):([A-Z0-9_%-]+)$")
    visual = visualWithoutOffer or visual
    local visualWithoutCharge, pendingCharges, chargeEvents = visual:match("^(.-)|CH:([^/]+)/([^|]+)$")
    visual = visualWithoutCharge or visual
    local visualWithoutPreCT, preCTTurn, preCTRevision, preCTWords =
      visual:match("^(.-)|PC:(%d+):(%d+):([0-9a-f;]+)$")
    visual = visualWithoutPreCT or visual
    local visualWithoutCT, ctRevision, chargeWords = visual:match("^(.-)|CT:(%d+):([0-9a-fxy;]+)$")
    visual = visualWithoutCT or visual
    local statusText, inventoryText, objectsText
    visual, statusText = visual:match("^([^|]+)|?(.*)$")
    if not visual then return nil end
    statusText, inventoryText = statusText:match("^([^|]*)|?(.*)$")
    inventoryText, objectsText = inventoryText:match("^([^|]*)|?(.*)$")
    if statusText == "_" then statusText = "" end
    if inventoryText == "_" then inventoryText = "" end
    local session, revision, ack, failed, winner, active, seconds, moved, undoMove, actionsLeft, freeUsed,
      schedule, iceTest, hostActions, engineOrder, heartbeat, optionalTargets, terrainBridge, overhealBridge = header:match(
        "^(%x+) (%d+) (%d+) ([01]) ([0123]) ([012]%-[0-9]) (%d+) ([01]) ([01]) (%d+) ([01]) ([%-0-3]+) ([01]) ([01]) ([01]) (%d+)( ?[01]?)( ?[01]?)( ?1?)$")
    if session ~= setup.steam then return nil end
    if os.difftime(os.time(), tonumber(heartbeat)) > 12 then return nil end
    local burning, snowMelt, expiredFire, reactions
    frozen, burning, snowMelt, expiredFire, reactions =
      frozen:match("^([^/]+)/?([^/]*)/?([^/]*)/?([^/]*)/?([^/]*)$")
    if not frozen then return nil end
    local result = {revision = tonumber(revision), ack = tonumber(ack), failed = failed == "1",
      winner = tonumber(winner), active = active, seconds = tonumber(seconds),
      moved = moved == "1", undoMove = undoMove == "1", actionsLeft = tonumber(actionsLeft),
      doubleItemPending = doubleItemPending, freeActionUsed = freeUsed == "1", schedule = tonumber(schedule), iceTest = iceTest == "1",
      frozen = frozen, burning = burning, snowMelt = snowMelt, expiredFire = expiredFire, reactions = reactions,
      terrainBridge = terrainBridge == " 1",
      overhealBridge = overhealBridge == " 1",
      statusBridge = statusText ~= "", statuses = {},
      hostActions = hostActions == "1", engineOrder = engineOrder == "1", optionalTargets = optionalTargets == " 1",
      remote = remote ~= "-" and remote or nil,
      ctRevision = tonumber(ctRevision), chargeWords = chargeWords,
      preCTTurn = tonumber(preCTTurn), preCTRevision = tonumber(preCTRevision), preCTWords = preCTWords,
      charges = {}, chargeEvents = chargeEvents,
      battleFunds = hostFunds and {hostFunds, guestFunds} or nil,
      windSync = wind ~= nil, wind = tonumber(wind),
      rainSync = weather ~= nil, weather = tonumber(weather),
      ready = ready, reach = {}, units = {}, turns = {}, completed = {}, bulwark = {}, visual = visual}
    if offerSource then
      if not steamActors[offerSource] or (offerSkill ~= "-" and not mimic.eligible(offerSource, offerSkill)) then
        return nil
      end
      result.mimicOffer = {source = offerSource, skill = offerSkill ~= "-" and offerSkill or nil}
    end
    result.mimicCopies = {}
    for row in (mimicText or ""):gmatch("[^;]+") do
      local actor, source, skill = row:match("^([12]%-[1-9]):([12]%-[1-9]):([A-Z0-9_]+)$")
      if not actor or not steamActors[actor] or not mimic.eligible(source, skill)
          or result.mimicCopies[actor] then return nil end
      result.mimicCopies[actor] = {source = source, skill = skill}
    end
    if objectsText ~= "" then
      result.fieldObjects = fieldObjects.decode(objectsText, setup.map.battlefield)
      if not result.fieldObjects then return nil end
    end
    if inventoryText ~= "" then
      result.inventory = {{}, {}}
      for entry in inventoryText:gmatch("[^;]+") do
        if entry ~= "-" then
          local owner, item, count = entry:match("^([12]):(ITEM_[A-Z0-9_]+):(%d%d?)$")
          owner = tonumber(owner)
          if not owner or #item > 64 or result.inventory[owner][item] then return nil end
          result.inventory[owner][item] = tonumber(count)
        end
      end
    end
    result.buffRead = bulwark:sub(1, 1) == "V"
    result.buffDurations = {}
    if result.buffRead then
      for key, durations in bulwark:gmatch("([12]%-[1-9]):(%d+)") do
        if not steamActors[key] or result.buffDurations[key] or #durations ~= #nativeBuffIds then return nil end
        result.buffDurations[key] = durations
      end
    end
    for cell in reachable:gmatch("%d+:%d+") do result.reach[#result.reach + 1] = cell end
    for key, cell, hp, maxHp, tp, skill, facing in units:gmatch("([12]%-[1-9]),(%d+:%d+),(%d+),(%d+),(%d+),([01]),([a-z]+)") do
      if not steamActors[key] then return nil end
      result.units[key] = {cell = cell, hp = tonumber(hp), maxHp = tonumber(maxHp),
        tp = tonumber(tp), skill = skill == "1", facing = facing}
    end
    for key in pairs(steamActors) do if not result.units[key] then return nil end end
    if pendingCharges and pendingCharges ~= "-" then
      for entry in pendingCharges:gmatch("[^;]+") do
        local key, revision, skill, cell, source = entry:match(
          "^([12]%-[1-9]):(%d+):([A-Z0-9_]+):(%d+:%d+):([12]%-[1-9])$")
        if not key then key, revision, skill, cell = entry:match("^([12]%-[1-9]):(%d+):([A-Z0-9_]+):(%d+:%d+)$") end
        if not key or not result.units[key] or result.units[key].hp <= 0 or result.charges[key]
            or tonumber(revision) > result.revision or (source and not mimic.eligible(source, skill)) then return nil end
        result.charges[key] = {revision = tonumber(revision), skill = skill, cell = cell, source = source}
      end
    end
    if result.buffRead and active ~= "0-0" then
      for key, unit in pairs(result.units) do
        if (unit.hp > 0) ~= (result.buffDurations[key] ~= nil) then return nil end
      end
    end
    if statusText ~= "-" then
      for status in statusText:gmatch("[^;]+") do
        local key, kind, turns, source, origin, row = status:match(
          "^([12]%-[1-9]):([A-Za-z]):([1-9][0-9]?):([0-9%-]+):([0A-Za-z]):?([A-Za-z]?)$")
        if not key or not result.units[key] or result.units[key].hp == 0 or source ~= "-" and not steamActors[source]
            or not validStatusAttack(kind, origin, row) or row ~= "" and statusSlotByRow[row] ~= kind
            or (kind ~= "c" and #turns ~= 1) or (kind == "d" and tonumber(turns) > 2)
            or (kind == "c" and (source == "-" or source == key or result.units[source].hp <= 0))
            or countedStatusKinds[kind] and turns ~= "1"
            or oneTurnStatusRows[row] and turns ~= "1"
            or row == "" and (not legacyStatusSlots[kind] or source == "-" or origin == "0" or origin == "D" or origin == "M") then return nil end
        result.statuses[key] = result.statuses[key] or {}
        if result.statuses[key][kind] then return nil end
        result.statuses[key][kind] = {turns = tonumber(turns), source = source, origin = origin, row = row ~= "" and row or nil}
      end
    end
    for key in turns:gmatch("[12]%-[1-9]") do
      if not result.units[key] or result.units[key].hp <= 0 then return nil end
      result.turns[#result.turns + 1] = key
    end
    for key in completed:gmatch("[12]%-[1-9]") do
      if not result.units[key] then return nil end
      result.completed[#result.completed + 1] = key
    end
    for key, cast, turnsLeft in bulwark:gmatch("([12]%-[1-9]):(%d+):(%d+)") do
      if not result.units[key] or result.units[key].hp <= 0 then return nil end
      result.bulwark[key] = {cast = tonumber(cast), turns = tonumber(turnsLeft)}
    end
    return result
  end

  local function syncBulwark(state)
    if state.buffRead then return end
    if state.hostActions and setup.seat == 1 then return end
    if not state.iceTest or type(AddBuffDebuffToUnit) ~= "function" then return end
    for key, actor in pairs(steamActors) do
      local effect = state.bulwark[key]
      local applied = appliedBulwark[key]
      local previous = observed and observed.bulwark[key]
      if state.units[key].hp <= 0 then
        appliedBulwark[key] = nil
        nativeBulwarkReceipts[key] = nil
      elseif effect and applied ~= effect.cast then
        if nativeBulwarkReceipts[key] == effect.cast then
          log("Steam PvP Bulwark native " .. key .. " cast=" .. effect.cast)
        else
          AddBuffDebuffToUnit(actor.name, bulwarkAttack)
          log("Steam PvP Bulwark apply " .. key .. " cast=" .. effect.cast .. " turns=" .. effect.turns)
        end
        appliedBulwark[key] = effect.cast
      elseif effect and previous and previous.turns ~= effect.turns then
        log("Steam PvP Bulwark countdown " .. key .. " cast=" .. effect.cast .. " turns=" .. effect.turns)
      elseif not effect and applied then
        -- The effects lab enables Bulwark as the only synchronized positive buff.
        AddBuffDebuffToUnit(actor.name, removeBuffAttack)
        appliedBulwark[key] = nil
        nativeBulwarkReceipts[key] = nil
        log("Steam PvP Bulwark clear " .. key .. " cast=" .. applied)
      end
    end
  end

  local function announceHP(state)
    if not observed then return end
    local lines = {}
    for key, unit in pairs(state.units) do
      local old = observed.units[key].hp
      if old ~= unit.hp then
        lines[#lines + 1] = string.format("Unit %s   HP %d -> %d / %d", key, old, unit.hp, unit.maxHp)
      end
    end
    if #lines == 0 then return end
    table.sort(lines)
    log("Steam PvP: " .. table.concat(lines, "; "))
  end

  local function buffTarget(name, effect)
    return ":" .. name .. ":" .. effect
  end

  local function buffTurns(name)
    local turns = {}
    for index, effect in ipairs(nativeBuffIds) do
      local value = GetTeamId("@V" .. buffTarget(name, effect))
      if type(value) ~= "number" or value < 0 or value > 9 then return nil end
      turns[index] = value
    end
    return table.concat(turns)
  end

  local function buffReceipt(units)
    local entries = {}
    for key, unit in pairs(units) do
      if unit.hp > 0 then
        local turns = buffTurns(steamActors[key].name)
        if not turns then return nil end
        entries[#entries + 1] = key .. ":" .. turns
      end
    end
    table.sort(entries)
    return "@V:" .. (#entries > 0 and table.concat(entries, ";") or "-")
  end

  local function syncBuffDurations(state)
    if not state.buffRead or setup.seat == 1 then return true end
    local aligned = true
    for key, durations in pairs(state.buffDurations) do
      local actor = steamActors[key]
      local changed = false
      for index, effect in ipairs(nativeBuffIds) do
        local target = buffTarget(actor.name, effect)
        local turns = tonumber(durations:sub(index, index))
        if GetTeamId("@V" .. target) ~= turns then
          changed = true
          local readback = GetTeamId("@W" .. turns .. target)
          log("Steam PvP buff mirror " .. key .. " " .. effect .. " expected=" .. turns
            .. " applied=" .. tostring(readback) .. " rev=" .. state.revision)
        end
      end
      if changed then
        for index, effect in ipairs(nativeBuffIds) do
          if GetTeamId("@V" .. buffTarget(actor.name, effect)) ~= tonumber(durations:sub(index, index)) then
            aligned = false
          end
        end
      end
    end
    return aligned
  end

  local lastBuffProbe = {}
  local function observeBuffDurations(state)
    if not state.iceTest or type(GetTeamId) ~= "function" or GetTeamId("@V:") ~= -1 then return end
    for key, unit in pairs(state.units) do
      if unit.hp > 0 then
        local name = steamActors[key].name
        local query = "@V:" .. name .. ":BATTLE_BUFFEFFECT_B_"
        local def = GetTeamId(query .. "DEF_UP_II_M")
        local mdf = GetTeamId(query .. "MDF_UP_II_M")
        local strongDef = GetTeamId(query .. "DEF_UP_III_S")
        local strongMdf = GetTeamId(query .. "MDF_UP_III_S")
        local result = string.format("%d,%d,%d,%d", def, mdf, strongDef, strongMdf)
        if lastBuffProbe[key] ~= result then
          lastBuffProbe[key] = result
          log("Steam PvP Bulwark engine durations " .. key .. " rev=" .. state.revision
            .. " base=" .. def .. "," .. mdf .. " upgraded=" .. strongDef .. "," .. strongMdf)
        end
      end
    end
  end

  local function runHitPoseProbe(state)
    local probe = attackClipProbe.pendingHit
    if not probe or os.clock() < probe.due then return end
    attackClipProbe.pendingHit = nil
    local actor, unit = steamActors[probe.key], state.units[probe.key]
    if state.winner and state.winner ~= 0 or state.remote or state.revision - probe.mark > 2
        or not actor or actor.dead or not unit or unit.hp ~= probe.hp or unit.cell ~= probe.cell
        or not IsValidActor(actor.name) or coordinate(GetActorMapGridLocation(actor.name)) ~= probe.cell then
      log("Animation research guest phase=hit_pose_skipped committed_rev=" .. probe.mark)
      return
    end
    log("Animation research guest phase=hit_pose_start committed_rev=" .. probe.mark
      .. " target=" .. probe.key .. " elapsed_ms=" .. math.floor((os.clock() - probe.started) * 1000))
    local ok, returned = pcall(SetActorAnimationEx, actor.name, AnimationType.Damage,
      EFlipbookPlayTypeAutoResetIdle, 0)
    local read, info = false, nil
    if ok and type(GetActorAnimationInfo) == "function" then read, info = pcall(GetActorAnimationInfo, actor.name) end
    log("Animation research guest phase=hit_pose_returned committed_rev=" .. probe.mark
      .. " ok=" .. tostring(ok) .. " returned=" .. tostring(returned)
      .. " actual_type=" .. tostring(read and type(info) == "table" and info.AnimationType))
  end

  local function replayVisuals(state)
    if type(state.visual) ~= "string" then return end
    local prior = attackClipProbe.previous
    if animationAttackProbe and animationAttackProbe.hit then attackClipProbe.previous = state end
    if not playedEffect then
      playedEffect = state.revision
      return
    end
    local function liveActor(current, key, cell)
      local actor, unit = steamActors[key], current.units[key]
      if actor and unit and unit.hp > 0 and not actor.dead and IsValidActor(actor.name)
          and (not cell or unit.cell == cell and coordinate(GetActorMapGridLocation(actor.name)) == cell) then
        return actor.name
      end
    end
    for event in state.visual:gmatch("[^;]+") do
      local mark, caster, skill, cell, source, ground, targets =
        event:match("^(%d+),([12]%-[1-9]),([%w_]+),(%d+:%d+),([%d%-]+),([01]),(.+)$")
      mark = tonumber(mark)
      if mark and mark > playedEffect and mark <= state.revision and state.revision - mark <= 2 then
        playedEffect = mark
        local actor = steamActors[caster]
        local command = actor and (actor.nativeSkills or {})[skill]
        if source ~= "-" then
          local origin = steamActors[source]
          command = origin and mimic.eligible(source, skill)
            and ((origin.nativeSkills or {})[skill] or (originalCopySkills or {})[skill])
        end
        local cue = type(command) == "table" and command.visual
          or source == "-" and actor and (actor.legacyVisuals or {})[skill]
        local known = type(command) == "table" or cue
        if known and setup.map.battlefield[cell] then
          local tryHit = false
          local parameter, attackOrigin, affected = targets:match("^([%w_]+)/(%d+:%d+)!(.+)$")
          targets = affected or targets
          if skill == animationNameProbe and source == "-" and setup.seat == 2 and not state.remote
              and state.active == caster and type(SetCharacterAbilityName) == "function"
              and type(OpenMenu) == "function" then
            local name = liveActor(state, caster, attackOrigin)
            if name then
              local abilityCategory, abilityNameMenu = 1, 17
              local wrote, result = pcall(SetCharacterAbilityName, "", abilityCategory, skill, 0, "", true)
              local opened, returned = false, nil
              if wrote and result ~= false then opened, returned = pcall(OpenMenu, abilityNameMenu, name, 1.0) end
              local read, isOpen = false, nil
              if opened and type(IsOpen) == "function" then read, isOpen = pcall(IsOpen, abilityNameMenu) end
              log("Animation research guest phase=ability_name_returned committed_rev=" .. mark
                .. " skill=" .. skill .. " set_ok=" .. tostring(wrote) .. " set_returned=" .. tostring(result)
                .. " open_ok=" .. tostring(opened) .. " open_returned=" .. tostring(returned)
                .. " read_ok=" .. tostring(read) .. " is_open=" .. tostring(isOpen))
            end
          end
          local nativeClip = parameter and nativeAttackClips and nativeAttackClips[parameter]
          if nativeClip and setup.seat == 2 and source == "-"
              and not (animationAttackProbe and animationAttackProbe.skill)
              and not state.remote and (state.active == caster or state.schedule ~= nil
                or not state.active or state.active:sub(1, 1) ~= "2") then
            local name = liveActor(state, caster, attackOrigin)
            if name and type(SetActorAnimationAttack) == "function"
                and type(EFlipbookPlayTypeAutoResetIdle) == "number" then
              local ok, returned = pcall(SetActorAnimationAttack, name, nativeClip, EFlipbookPlayTypeAutoResetIdle, 0)
              log("Steam PvP attack clip rev=" .. mark .. " actor=" .. caster .. " skill=" .. skill
                .. " clip=" .. nativeClip .. " played=" .. tostring(ok and returned == true))
            end
          end
          if animationAttackProbe and skill == animationAttackProbe.skill and not attackClipProbe.tried
              and setup.seat == 2 and source == "-" and type(command) == "table"
              and state.active == caster and state.revision - mark <= 1 then
            local unit = state.units[caster]
            local name = unit and liveActor(state, caster, unit.cell)
            local clip = animationAttackProbe.clips[command.parameter]
            if name and clip and type(SetActorAnimationAttack) == "function"
                and type(EFlipbookPlayTypeAutoResetIdle) == "number" then
              attackClipProbe.tried = true
              log("Animation research guest phase=attack_clip_start committed_rev=" .. mark
                .. " skill=" .. skill .. " caster=" .. caster .. " clip=" .. clip)
              local ok, returned = pcall(SetActorAnimationAttack, name, clip, EFlipbookPlayTypeAutoResetIdle, 0)
              log("Animation research guest phase=attack_clip_returned committed_rev=" .. mark
                .. " ok=" .. tostring(ok) .. " returned=" .. tostring(returned))
              if ok and type(GetActorAnimationInfo) == "function" then
                local read, info = pcall(GetActorAnimationInfo, name)
                log("Animation research guest phase=attack_clip_readback committed_rev=" .. mark
                  .. " actual=" .. tostring(read and type(info) == "table" and info.AnimationGopId))
              end
              tryHit = ok and returned == true and animationAttackProbe.hit and prior
                and prior.active == caster and mark > prior.revision and mark - prior.revision <= 2
            end
          end
          local index, launchCell, targetRows = targets:match("^(%d+)/(%d+:%d+)/(.+)$")
          targets = targetRows or targets
          local function renderCues(current)
            local played, sounded = 0, false
            for target in targets:gmatch("[^,]+") do
              local key, position, impact, rows = target:match("^([12]%-[1-9]):(%d+:%d+):([01]):([A-Za-z%-]+)$")
              local name = key and liveActor(current, key, position)
              if name then
                if animationEffectProbe and animationEffectProbe.effect
                    and source == "-" and parameter == animationEffectProbe.parameter
                    and setup.seat == 2 and not current.remote and impact == "1" and position == cell
                    and type(SpawnEffect) == "function" then
                  local effect = animationEffectProbe.effect
                  local ok, returned = pcall(SpawnEffect, name, effect, ACTOR_POSITION_FOOT, 0, 0, 0, 1)
                  log("Animation research guest phase=sequence_effect_returned committed_rev=" .. mark
                    .. " sequence=" .. animationEffectProbe.sequence .. " effect=" .. effect
                    .. " target=" .. key .. " cell=" .. position .. " ok=" .. tostring(ok)
                    .. " returned=" .. tostring(returned))
                end
                local old = tryHit and prior.units[key]
                if impact == "1" and key ~= caster and old and old.cell == position and current.units[key].hp < old.hp
                    and type(SetActorAnimationEx) == "function" and type(AnimationType) == "table"
                    and AnimationType.Damage == 11 then
                  tryHit = false
                  local started = os.clock()
                  attackClipProbe.pendingHit = {key=key, hp=current.units[key].hp, cell=position, mark=mark,
                    started=started, due=started + (animationAttackProbe.hitDelay or 0)}
                end
                local effect = impact == "1" and cue and cue.effect
                local sound = impact == "1" and cue and cue.sound
                for code in rows:gmatch("%a") do
                  local status = statusVisualsByCode[code]
                  if status then
                    effect, sound = effect or status.effect, sound or status.sound
                  end
                end
                if effect and pcall(SpawnEffect, name, effect, ACTOR_POSITION_FOOT, 0, 0, 0, 1) then
                  played = played + 1
                end
                if sound and not sounded then sounded = pcall(PlaySE2D, sound, name) end
              end
            end
            if ground == "1" and not sounded and cue and cue.landSound then
              local name = liveActor(current, caster)
              if name then sounded = pcall(PlaySE2D, cue.landSound, name) end
            end
            log("Steam PvP instant visual rev=" .. mark .. " skill=" .. skill .. " cell=" .. cell
              .. " effects=" .. played .. " sound=" .. tostring(sounded))
            if animationResearch then
              log("Animation research guest phase=cue committed_rev=" .. mark .. " aligned_rev=" .. current.revision
                .. " skill=" .. skill .. " caster=" .. caster .. " cell=" .. cell .. " targets=" .. targets)
            end
          end
          if not (projectileReplay and setup.seat == 2 and index and type(command) == "table"
              and projectileReplay.launch(command, launchCell, cell, tonumber(index), mark, renderCues)) then
            renderCues(state)
          end
        end
      end
    end
    runHitPoseProbe(state)
    if projectileReplay then projectileReplay.update(state) end
  end

  local function syncExchangedCells(state, decoyAdapter)
    if not state.hostActions or setup.seat ~= 2 then return true end
    local current, reserved = {}, {}
    for key, unit in pairs(state.units) do
      if unit.hp > 0 then
        local cell = coordinate(GetActorMapGridLocation(steamActors[key].name))
        if cell then current[cell] = key end
        reserved[unit.cell] = true
      end
    end
    for _, object in pairs(state.fieldObjects or {}) do reserved[object.cell] = true end
    local function spareCell()
      for name, map in pairs(maps) do
        if map == setup.map then
          for _, zone in ipairs(validDeployment[name]) do
            for cell in pairs(zone) do
              if not current[cell] and not reserved[cell] then
                local x, y = cell:match("^(%d+):(%d+)$")
                local occupant = GetActorNameOnMapGrid(tonumber(x), tonumber(y))
                if not occupant or occupant == "" then return cell end
              end
            end
          end
        end
      end
    end
    if decoyAdapter then
      local decoys = decoyAdapter.read()
      if not decoys then return false end
      for id, object in pairs(decoys) do
        local desired = state.fieldObjects[id]
        if desired and desired.cell ~= object.cell then
          for _, unit in pairs(state.units) do
            if unit.hp > 0 and unit.cell == object.cell then
              local staging = spareCell()
              if not staging then return false end
              decoyAdapter.move(id, {cell = staging, facing = object.facing})
              local readback = decoyAdapter.read()
              if not readback or not readback[id] or readback[id].cell ~= staging then return false end
              break
            end
          end
        end
      end
    end
    for cell, key in pairs(current) do
      local desired = state.units[key].cell
      local other = current[desired]
      if other and key < other and state.units[other].cell == cell then
        local spare = spareCell()
        if spare and syncPlacement(steamActors[key], state.units[key], state.revision, spare)
            and syncPlacement(steamActors[other], state.units[other], state.revision) then
          syncPlacement(steamActors[key], state.units[key], state.revision)
        end
      end
    end
    return true
  end

  local function syncTerrain(cells, revision, attempts, read, apply, label)
    local aligned = true
    for x, y in (cells or ""):gmatch("(%d+):(%d+)") do
      local cell = x .. ":" .. y
      x, y = tonumber(x), tonumber(y)
      local present = type(read) == "function" and read(x, y) == true
      if not present and type(read) == "function" and type(apply) == "function"
          and attempts[cell] ~= revision then
        attempts[cell] = revision
        apply(x, y)
        present = read(x, y) == true
        log("Steam PvP " .. label .. " mirror " .. cell .. " applied=" .. tostring(present))
      end
      if not present then aligned = false end
    end
    return aligned
  end


  local function coverSlot(key, kind, expected)
    local turns, row, source, _, origin = readStatusDuration(steamActors[key].name, kind)
    if type(turns) ~= "number" then return -1, false end
    if not expected then return turns, turns == 0 end
    local expectedSource = expected.source == "-" and "expired" or expected.source
    return turns, statusRowCodes[row] == expected.row and source == expectedSource and origin == expected.origin
  end

  local blockedCoverRevision
  local function syncCover(state)
    if setup.seat ~= 2 or not state.statusBridge or GetStatusEffectCount("@Q:") ~= -1 then return true end
    local covers, masters = {}, {}
    for key, effects in pairs(state.statuses) do
      if effects.c then covers[key] = effects.c end
      if effects.d then masters[key] = effects.d end
    end
    for target, cover in pairs(covers) do
      local master = masters[cover.source]
      if not master or master.source ~= target then return false end
    end
    for caster, master in pairs(masters) do
      local cover = covers[master.source]
      if not cover or cover.source ~= caster then return false end
    end
    local canWrite = blockedCoverRevision ~= state.revision
    if canWrite then
      -- Remove stale pairs before installing replacements. Each native removal may clear both sides.
      for key, unit in pairs(state.units) do
        if unit.hp > 0 then
          local turns, identity = coverSlot(key, "c", covers[key])
          if turns > 0 and not identity then AddBuffDebuffToUnit(steamActors[key].name, "@e0:") end
        end
      end
      for key, unit in pairs(state.units) do
        if unit.hp > 0 and not masters[key] then
          local turns = coverSlot(key, "d")
          if turns > 0 then AddBuffDebuffToUnit(steamActors[key].name, "@m0:") end
        end
      end
      for key, cover in pairs(covers) do
        local turns, identity = coverSlot(key, "c", cover)
        local masterTurns = coverSlot(cover.source, "d", masters[cover.source])
        if turns ~= cover.turns or not identity or masterTurns == 0 then
          if turns > 0 then AddBuffDebuffToUnit(steamActors[key].name, "@e0:") end
          AddBuffDebuffToUnit(steamActors[key].name, "@" .. cover.origin .. cover.turns .. ":" .. steamActors[cover.source].name)
          local readback = coverSlot(key, "c", cover)
          log("Steam PvP Cover mirror " .. key .. " source=" .. cover.source
            .. " expected=" .. cover.turns .. " applied=" .. tostring(readback))
        end
      end
      for key, master in pairs(masters) do
        local turns, identity = coverSlot(key, "d", master)
        if identity and turns ~= master.turns then
          AddBuffDebuffToUnit(steamActors[key].name, "@m" .. master.turns .. ":" .. steamActors[master.source].name)
        end
      end
    end
    for key, unit in pairs(state.units) do
      if unit.hp > 0 then
        local coverTurns, coverIdentity = coverSlot(key, "c", covers[key])
        local masterTurns, masterIdentity = coverSlot(key, "d", masters[key])
        if not coverIdentity or coverTurns ~= (covers[key] and covers[key].turns or 0)
            or not masterIdentity or masterTurns ~= (masters[key] and masters[key].turns or 0) then
          if canWrite then
            blockedCoverRevision = state.revision
            log("Steam PvP Cover readback blocked rev=" .. state.revision .. " unit=" .. key
              .. " cover=" .. coverTurns .. "/" .. tostring(coverIdentity)
              .. " master=" .. masterTurns .. "/" .. tostring(masterIdentity))
          end
          return false
        end
      end
    end
    blockedCoverRevision = nil
    return true
  end

  function rain.align(state, prepare)
    if setup.seat ~= 2 or state.weather == nil or rain.alignedRevision == state.revision then return true end
    if not state.terrainBridge or type(IsFreezing) ~= "function" or IsFreezing(40000, 2) ~= true
        or type(GetWeatherType) ~= "function" or type(SetWeatherType) ~= "function" then return false end
    if prepare and GetWeatherType() ~= state.weather then SetWeatherType(state.weather, true) end
    if GetWeatherType() ~= state.weather then return false end
    local water = {}
    for x, y in (state.snowMelt or ""):gmatch("(%d+):(%d+):%d+") do water[x .. ":" .. y] = true end
    for x, y in (state.reactions or ""):gmatch("W(%d+):(%d+)") do water[x .. ":" .. y] = true end
    local count = 0
    for cell in pairs(setup.map.battlefield) do
      local x, y = cell:match("^(%d+):(%d+)$")
      x, y = tonumber(x), tonumber(y)
      local wet = IsFreezing(20000 + x, y)
      if prepare then
        if wet == true and not water[cell] then
          IsFreezing(70000 + x, y)
          wet = IsFreezing(20000 + x, y)
        end
        if wet == nil or wet == true and not water[cell] then return false end
      elseif wet ~= (water[cell] == true) then
        return false
      elseif wet then
        count = count + 1
      end
    end
    if not prepare then
      rain.alignedRevision = state.revision
      if rain.loggedWeather ~= state.weather then
        rain.loggedWeather = state.weather
        log("Steam PvP weather mirror expected=" .. state.weather .. " applied=" .. GetWeatherType()
          .. " water=" .. count .. " rev=" .. state.revision)
      end
    end
    return true
  end

  local function render(state, advancingGuestScheduler)
    hideVanillaTurnBar()
    if setup.seat == 1 and nativeTurnBar and state.active ~= "0-0" and state.schedule == nil
        and (not observed or observed.revision ~= state.revision) then
      if BATTLE_STATUS_AT_BAR and not IsOpen(BATTLE_STATUS_AT_BAR) then OpenMenu(BATTLE_STATUS_AT_BAR, "") end
      ResetAtBar()
    end
    local aligned = syncInventory(state)
    if not rain.align(state, true) then return false end
    if state.iceTest and not (state.hostActions and setup.seat == 1) then
      for x, y in (state.expiredFire or ""):gmatch("(%d+):(%d+)") do
        x, y = tonumber(x), tonumber(y)
        if IsBurning(x, y) == true then
          local cleared = state.terrainBridge and IsFreezing(40000, 1) == true
            and IsFreezing(50000 + x, y) == true and IsBurning(x, y) == false
          log("Steam PvP fire expiry mirror " .. x .. ":" .. y .. " applied=" .. tostring(cleared))
          if not cleared then aligned = false end
        end
      end
      for kind, x, y in (state.reactions or ""):gmatch("([IDWN])(%d+):(%d+)") do
        x, y = tonumber(x), tonumber(y)
        local capable = state.terrainBridge and IsFreezing(40000, 2) == true
        if kind == "I" and capable and IsFreezing(x, y) == true then
          capable = IsFreezing(60000 + x, y) == true and IsFreezing(x, y) == false
          log("Steam PvP ice clear mirror " .. x .. ":" .. y .. " applied=" .. tostring(capable))
        elseif kind == "D" and capable and IsFreezing(20000 + x, y) == true then
          capable = IsFreezing(70000 + x, y) == true and IsFreezing(20000 + x, y) == false
          log("Steam PvP puddle clear mirror " .. x .. ":" .. y .. " applied=" .. tostring(capable))
        elseif kind == "N" then
          capable = capable and IsFreezing(40000, 3) == true
          if capable then
            local cell = x .. ":" .. y
            local snow = IsFreezing(10000 + x, y)
            if snow == true then
              IsFreezing(80000 + x, y)
              snow = IsFreezing(10000 + x, y)
            end
            capable = snow == false
            if capable ~= verifiedSnowClear[cell] then
              log("Steam PvP snow clear mirror " .. cell .. " applied=" .. tostring(capable))
              verifiedSnowClear[cell] = capable
            end
          end
        elseif kind == "W" and capable and IsFreezing(20000 + x, y) == false then
          if type(StartPuddle) == "function" then StartPuddle(x, y) end
          capable = IsFreezing(20000 + x, y) == true
          log("Steam PvP puddle mirror " .. x .. ":" .. y .. " applied=" .. tostring(capable))
        end
        if not capable then aligned = false end
      end
      local iceAligned = syncTerrain(state.frozen, state.revision, freezeAttempts, IsFreezing, StartFreeze, "ice")
      local fireAligned = syncTerrain(state.burning, state.revision, fireAttempts, IsBurning, StartFire, "fire")
      aligned = aligned and iceAligned and fireAligned
      for x, y, receipt in (state.snowMelt or ""):gmatch("(%d+):(%d+):(%d+)") do
        local cell = x .. ":" .. y
        if appliedMelt[cell] ~= receipt then
          x, y = tonumber(x), tonumber(y)
          local available = type(IsFreezing) == "function" and IsFreezing(40000, 0) == true
          local function melted()
            return available and IsFreezing(10000 + x, y) == false and IsFreezing(20000 + x, y) == true
          end
          if not melted() and available and meltAttempts[cell] ~= receipt then
            meltAttempts[cell] = receipt
            IsFreezing(30000 + x, y)
          end
          if melted() then
            appliedMelt[cell] = receipt
            log("Steam PvP snow melt mirror " .. cell .. " applied=true receipt=" .. receipt)
          else
            aligned = false
          end
        end
      end
    end
    if not rain.align(state, false) then aligned = false end
    local guestObjects, guestObjectReader
    if setup.seat == 2 and state.fieldObjects then guestObjects, guestObjectReader = fieldObjectAdapters() end
    if guestObjects and not fieldObjects.alignByKind(guestObjects, state.fieldObjects, true) then
      -- A removed object may occupy the authoritative destination of a unit.
      return false
    end
    if not syncExchangedCells(state, guestObjects and guestObjects.decoy) then return false end
    for key, unit in pairs(state.units) do
      local actor = steamActors[key]
      if unit.hp == 0 then
        if not actor.dead and actor.name ~= sys_info[SysInfo.BATTLE_ACTIVE_UNIT] then
          DestroyActor(actor.name)
          actor.dead = true
        end
      else
        local initial = state.hostActions and state.active == "0-0" and state.winner == 0
        if not syncNativeStats(actor, unit, state.overhealBridge, state.revision, initial) then aligned = false end
        if not syncPlacement(actor, unit, state.revision) then aligned = false end
        if state.statusBridge and setup.seat == 2 then
          local effects = state.statuses[key] or {}
          local exactStatus = GetStatusEffectCount("@Q:") == -1
          for _, kind in ipairs(exactStatus and statusKinds or legacyStatusKinds) do
            if kind ~= "c" and kind ~= "d" then
              -- The guest scheduler may visit a unit before the host grants its turn.
              -- Delayed Damage must only fire in the host engine.
              local effect = effects[kind]
              if kind == "L" and state.hostActions then effect = nil end
              local turns = effect and effect.turns or 0
              local function matches()
                local actual, row, source, exactTurns, attack = readStatusDuration(actor.name, kind)
                if effect and effect.row then
                  local expectedSource = effect.source == "-" and "expired" or effect.source
                  return exactTurns == turns and statusRowCodes[row] == effect.row and source == expectedSource
                    and attack == effect.origin, exactTurns
                end
                if not effect and exactStatus then
                  return exactTurns == 0 and actual == 0, exactTurns
                end
                return actual == turns, actual
              end
              if not matches() then
                local sourceActor = effect and steamActors[effect.source]
                local source = sourceActor and sourceActor.name or ""
                local origin = effect and effect.origin or statusRowCodes[statusRows[kind][1]]
                if effect and (origin == "0" or not effect.row) then
                  source = "!" .. source
                  if origin == "0" then origin = kind == "P" and kind or effect.row or kind end
                end
                if effect and effect.row and kind == "P" then
                  source = (effect.row == "M" and "+" or "-") .. source
                end
                AddBuffDebuffToUnit(actor.name, "@" .. origin .. turns .. ":" .. source)
                local confirmed, readback = matches()
                log("Steam PvP status mirror " .. key .. " " .. kind .. " expected=" .. turns
                  .. " applied=" .. tostring(readback))
                if not confirmed then aligned = false end
              end
            end
          end
        end
      end
    end
    if not advancingGuestScheduler and not syncCover(state) then aligned = false end
    local objectsAligned = not guestObjects or fieldObjects.alignByKind(guestObjects, state.fieldObjects)
    if not objectsAligned then
      aligned = false
    elseif state.fieldObjects then
      if guestObjectReader then
        local receipt = fieldObjects.receipt(guestObjectReader, setup.map.battlefield)
        if receipt and receipt ~= observedObjects then
          log("Steam PvP ice walls read back rev=" .. state.revision .. " " .. receipt)
          observedObjects = receipt
        end
      end
      local cells = {}
      for _, object in pairs(state.fieldObjects) do
        if object.kind == "wall" then
          cells[object.cell] = true
          releasedWallCells[object.cell] = nil
          if not wallCells[object.cell] then refreshWallMoveRange = true end
        end
      end
      for cell in pairs(wallCells) do
        if not cells[cell] then
          releasedWallCells[cell] = true
          refreshWallMoveRange = true
        end
      end
      wallCells = cells
    end
    syncBulwark(state)
    if not syncBuffDurations(state) then aligned = false end
    if setup.seat == 2 and state.wind ~= nil then
      if type(GetWindType) ~= "function" or type(SetWindType) ~= "function" then
        aligned = false
      elseif GetWindType() ~= state.wind then
        SetWindType(state.wind, true)
        local applied = GetWindType()
        if applied ~= state.wind then aligned = false end
        log("Steam PvP wind mirror expected=" .. state.wind .. " applied=" .. tostring(applied)
          .. " rev=" .. state.revision)
      end
    end
    observeBuffDurations(state)
    if not observed or observed.seconds ~= state.seconds then SetBattleTurnCount(state.seconds) end
    announceHP(state)
    if setup.seat == 2 and aligned then chargeObservation.mirrorAnimation(state) end
    if setup.seat == 2 and aligned and state.chargeEvents and state.revision > chargeObservation.mirroredRevision then
      for revision, outcome, key, registered in state.chargeEvents:gmatch("(%d+):([SRC]):([12]%-[1-9]):(%d+)") do
        if tonumber(revision) > chargeObservation.mirroredRevision then
          log("Steam PvP charge mirrored " .. outcome .. " " .. key .. " registration=" .. registered .. " rev=" .. revision)
        end
      end
      chargeObservation.mirroredRevision = state.revision
    end
    if setup.seat == 2 and #state.turns > 1 then
      local preview = table.concat(state.turns, ";")
      if not observed or preview ~= table.concat(observed.turns, ";") then
        log("Steam PvP turn preview rev=" .. state.revision .. " " .. preview)
      end
    end
    observed = state
    return aligned
  end

  local function message(text)
    SetActionInputMode(INPUT_MODE_GAME_UI)
    DoMessageDialogChoice(text, "OK", "Back")
    SetActionInputMode(INPUT_MODE_NO_INPUT)
  end

  local function writeOrder(state, action, target)
    local latest = snapshot()
    if not latest or latest.revision ~= state.revision then return nil end
    sequence = math.max(sequence, latest.ack) + 1
    local file = io.open(commandFile, "wb")
    if not file then return nil end
    local written = file:write(setup.steam, " ", sequence, " ", state.revision, " ", action,
      " ", target or "none", "\n")
    local closed = file:close()
    if not written or not closed then return nil end
    return sequence
  end

  local function send(state, action, target)
    local submitted = writeOrder(state, action, target)
    if not submitted then return false end
    SetActionInputMode(INPUT_MODE_NO_INPUT)
    for _ = 1, 80 do
      local nextState = snapshot()
      if nextState and nextState.ack >= submitted then return not nextState.failed, nextState end
      Wait(0.1)
    end
    return false
  end

  local function cellKey()
    return coordinate(GetBattleCursorMapCoordinate())
  end

  local function awaitInput(state, deadline, captureCell, observeMove)
    local previousCell, previousMove
    while g_GameEnd == 0 do
      hideVanillaTurnBar()
      if deadline and os.time() >= deadline then return nil end
      local latest = snapshot()
      if not latest or latest.revision ~= state.revision then return nil end
      if not captureCell and not observeMove then runHitPoseProbe(latest) end
      if projectileReplay then projectileReplay.update(latest) end
      local cursor = captureCell and cellKey()
      if captureCell and state.iceTest and cursor ~= previousCell then
        log("Steam PvP target cursor actor=" .. state.active .. " rev=" .. state.revision
          .. " previous=" .. tostring(previousCell) .. " current=" .. tostring(cursor))
        previousCell = cursor
      end
      if observeMove then
        local pos = GetBattleCursorMapCoordinate()
        if pos and type(pos.Z) == "number" and pos.X >= 0 and pos.X <= 255 and pos.Y >= 0 and pos.Y <= 255 then
          local cell = string.format("%d:%d:%d", pos.X, pos.Y, pos.Z)
          local sample = cell .. " flag=" .. tostring(IsFreezing(91000 + pos.X, 256 * pos.Z + pos.Y))
          if sample ~= previousMove then
            log("Steam PvP native MOVABLE actor=" .. state.active .. " rev=" .. state.revision .. " cursor=" .. sample)
            previousMove = sample
          end
        end
      end
      local value = PeekMessage()
      if value then return value, cursor end
      if CheckMainMenu() then return "PVP_MENU" end
      Wait(0.05)
    end
  end

  local function pauseOrder(state)
    ClearCellInfo()
    local nextState = snapshot() or state
    local lines = {"PvP turn order"}
    for index, key in ipairs(nextState.turns) do
      local actor = steamActors[key]
      lines[#lines + 1] = (index == 1 and "Now  " or tostring(index - 1) .. "      ")
        .. key .. "  " .. (actor.displayName or actor.name)
    end
    if nextState.engineOrder then
      if nextState.schedule ~= nil then lines[#lines + 1] = "Waiting for the next unit" end
      local ended = {}
      for _, key in ipairs(nextState.completed) do
        local actor = steamActors[key]
        ended[#ended + 1] = actor.displayName or actor.name
      end
      if #ended > 0 then lines[#lines + 1] = "Completed: " .. table.concat(ended, " → ") end
    end
    SetActionInputMode(INPUT_MODE_GAME_UI)
    if DoMessageDialogChoice(table.concat(lines, "\n"), "Resume", "Withdraw") == 1
        and DoMessageDialogChoice("Withdraw from this match?", "Withdraw", "Back") == 0 then
      return "withdraw"
    end
  end

  local function cancelSelection()
    OnCancelClick()
    if IsInBattleUnitSelectActionTargetMode() then
      OnCloseBattleCommandMenu()
    end
    ClearCellInfo()
  end

  local function clearPlayerTurn(name)
    SetActionInputMode(INPUT_MODE_NO_INPUT)
    SetBattleCursorVisibility(false)
    SetBattleCursorMoveLock(true)
    PadClear()
    EndBattleSimulation()
    if name and name ~= "" then
      OnActionEndRemainingMoveAction()
      ResetCurrentAttackCommand(name)
    end
    OnCloseBattleCommandMenu()
    ClearActiveUnitMoveableInfo()
    ClearCellInfo()
    sys_info[SysInfo.MESSAGE_COMMAND] = ""
    SetSysGlobal(SysGlobal.BATTLE_UI_CAN_OPEN_UI_PLAYER, 0)
  end

  local function resumeSelectionCamera()
    if restoreSelectionCamera then
      restoreSelectionCamera = false
      BattleCameraControl:Init()
    end
  end

  local function focusTurn(state, aligned)
    if spectator or not aligned or state.winner ~= 0 or state.schedule ~= nil or state.remote
        or state.active == "0-0" or state.active == focusedActor then return end
    local actor = steamActors[state.active]
    local unit = state.units[state.active]
    focusedActor = state.active
    ChangeStageCameraToActor(actor.name, CAMERA_BLEND_CUBIC, 0.2, 0.4)
    restoreSelectionCamera = true
    log("Steam PvP focus turn " .. state.active .. " rev=" .. state.revision .. " cell=" .. unit.cell)
  end

  local function setSpectator(enabled)
    if enabled == spectator then return end
    spectator = enabled
    SetActionInputMode(INPUT_MODE_NO_INPUT)
    SetBattleCursorVisibility(false)
    SetBattleCursorMoveLock(true)
    PadClear()
    cancelSelection()
    if enabled then
      focusedActor = nil
      resumeSelectionCamera()
      SetBattleCursorMoveLock(false)
      SetBattleCursorVisibility(true)
      OnStartControlBattleCursor()
      openBattleMenus()
      RefreshBattleStatusTargetInfo()
      ClearActiveUnitMoveableInfo()
      SetActionInputMode(INPUT_MODE_GAME_PLAY)
    end
  end

  local function submitOrder(state, action, target)
    if setup.seat ~= 2 then return send(state, action, target) end
    if guestOrder then return false end
    local submitted = writeOrder(state, action, target)
    if not submitted then return false end
    guestOrder = {sequence = submitted, action = action, deadline = os.time() + 20}
    setSpectator(true)
    return true
  end

  local function waitingForGuestOrder(state)
    if not guestOrder then return false end
    if state.ack < guestOrder.sequence then return true end
    if not state.failed and (state.remote or state.schedule ~= nil) then return true end
    if state.failed then log("Steam PvP guest order rejected: " .. guestOrder.action) end
    guestOrder = nil
    return false
  end

  local function inspectUnit(state, actor)
    SetRequestUnitDetailInfo(true)
    if not GetRequestUnitDetailInfo() then return end
    local oldMode = SetActionInputMode(INPUT_MODE_GAME_UI)
    local guide = GetCommonButtonGuideId()
    SetCommonButtonGuideId("COMMON_BTNGUIDE_BATTLE_MENU_DETAIL")
    _retry(SYS_CreateBattleUnitDetail, actor.name)
    while g_GameEnd == 0 do
      local latest = snapshot()
      if not latest or latest.revision ~= state.revision then break end
      if SYS_BattleUnitDetailInputPad() then
        UpdateUnitDetailCommonBtnGuide("COMMON_BTNGUIDE_BATTLE_MENU_DETAIL")
        if CheckUnitDetailActiveFlag() ~= true then break end
      end
      Wait(0.05)
    end
    RequestBattleUnitDetailPlayCloseAnimation()
    PadClear()
    _retry(SYS_DestroyBattleUnitDetail)
    SetRequestUnitDetailInfo(false)
    SetCommonButtonGuideId(guide)
    SetActionInputMode(oldMode)
  end

  local function takeSpectatorEvent()
    local event = PeekMessage()
    if not event or event == "MENU_UNIT_DETAIL" then return event end
    -- Release any position reserved by native selection before applying a snapshot.
    cancelSelection()
    ClearActiveUnitMoveableInfo()
    if event == "SELECT_FRIEND_COORDINATE" or event == "SELECT_ENEMY_COORDINATE"
        or event == "SELECT_SELF_COORDINATE" then
      RefreshBattleStatusTargetInfo()
    end
  end

  local function spectateStep(state, readOnly, event)
    SetBattleCursorMoveLock(false)
    SetActionInputMode(INPUT_MODE_GAME_PLAY)
    -- Modal menus yield until the player closes them. Keep polling while syncing.
    if readOnly or not state then return end
    if event == "MENU_UNIT_DETAIL" then
      local cell = cellKey()
      for key, unit in pairs(state.units) do
        local actor = steamActors[key]
        if unit.hp > 0 and coordinate(GetActorMapGridLocation(actor.name)) == cell then
          inspectUnit(state, steamActors[key])
          break
        end
      end
    elseif CheckMainMenu() then
      local action = pauseOrder(state)
      if action then submitOrder(state, action) end
      SetActionInputMode(INPUT_MODE_GAME_PLAY)
    end
  end

  local function chooseFacing(state, name, deadline)
    local started = os.clock()
    local function isActiveActor()
      local active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
      if active == name then return true end
      log("Steam PvP facing cancelled rev=" .. tostring(state.revision)
        .. " expected=" .. name .. " active=" .. tostring(active))
      return false
    end
    if not isActiveActor() then return end
    SetBattleCursorMoveLock(true)
    OnActionEndRemainingMoveAction()
    ClearCellInfo()
    _retry(SYS_WaitRefreshDangerArea)
    local dangerRefresh = os.clock()
    if not isActiveActor() then return end
    resumeSelectionCamera()
    AttachBattleCursorToActiveUnit()
    local location = GetActorMapGridLocation(name)
    local facingCell = coordinate(location)
    if facingCell and cellKey() ~= facingCell then
      SetBattleCursorMoveLock(false)
      MoveBattleCursor(location.X, location.Y)
      SetBattleCursorMoveLock(true)
      WaitFrame(1)
    end
    if not facingCell or cellKey() ~= facingCell or not isActiveActor() then
      log("Steam PvP facing cancelled: cursor is not on " .. name .. " cell=" .. tostring(facingCell))
      return
    end
    sys_info[SysInfo.MESSAGE_COMMAND] = ""
    if ChangeBattleUnitRotateMode() ~= true then return directionName(name) end
    SetBattleCursorMoveLock(false)
    SetBattleCursorVisibility(true)
    SetActionInputMode(INPUT_MODE_GAME_PLAY)
    SetCommonButtonGuideId("COMMON_BTNGUIDE_BATTLE_DIRECTION")
    OnStartControlBattleCursor()
    openBattleMenus()
    log(string.format("Steam PvP facing ready rev=%s actor=%s cell=%s danger_ms=%.0f setup_ms=%.0f",
      tostring(state.revision), name, facingCell, (dangerRefresh - started) * 1000, (os.clock() - started) * 1000))
    local event = awaitInput(state, deadline)
    if not isActiveActor() then
      SetBattleCursorMoveLock(true)
      SetBattleCursorVisibility(false)
      return
    end
    if event == "UNIT_WORK_END" then
      SetSelectedDirection(name)
      SetBattleCursorMoveLock(true)
      SetBattleCursorVisibility(false)
      return directionName(name)
    end
    SetBattleCursorMoveLock(false)
    return nil, event
  end

  local function standby(state, name)
    local facing, event = chooseFacing(state, name)
    if facing then return "wait", facing end
    if event == "UNIT_WORK_CANCEL" and state.undoMove and state.actionsLeft == 0 then
      OnCancelClick()
      return "undo_move"
    end
  end

  local function nativeStats(name, allowRetired)
    local status = GetUnitStatus(name)
    if status and type(status.Hp) == "number" and type(status.Tp) == "number" then
      return math.max(0, math.floor(status.Hp)), math.max(0, math.floor(status.Tp))
    end
    if IsBattleUnitDead(name) or allowRetired and type(IsValidActor) == "function" and IsValidActor(name) == false then
      return 0, 0
    end
  end

  local function statusTurns(name, exact, previous)
    local turns, records, count = {}, {}, 0
    for index, kind in ipairs(exact and statusKinds or legacyStatusKinds) do
      local remaining, row, source, actual, attack = readStatusDuration(name, kind)
      local limit = kind == "c" and 99 or kind == "d" and 2 or 9
      if exact and (type(remaining) ~= "number" or actual ~= remaining or remaining < 0 or remaining > limit) then return nil end
      turns[index] = remaining
      if remaining > 0 then
        count = count + 1
        if exact then
          local code = statusRowCodes[row]
          -- Some native slots retain a source pointer after its actor has left the board.
          -- Cover and Cover Master still need a live, reciprocal link.
          if kind ~= "c" and kind ~= "d" and source ~= "expired" then
            local prior = previous and previous[kind]
            local priorSource = prior and prior.row == code and prior.origin == attack and prior.source
            local sourceActor = steamActors[source == "unmapped" and priorSource or source]
            if (source == "unmapped" and priorSource == "-")
                or sourceActor and (sourceActor.dead or nativeStats(sourceActor.name, true) == 0) then
              source = "expired"
            end
          end
          if not code or not validStatusAttack(kind, attack, code) or (source ~= "expired" and not steamActors[source]) then return nil end
          records[#records + 1] = kind .. remaining .. code .. attack .. (source == "expired" and "00" or source:gsub("-", ""))
        end
      end
    end
    if exact then return #records > 0 and table.concat(records, "-") or "-", count end
    return table.concat(turns, ":"), count
  end

  local function statusReceipt(entries, exact)
    table.sort(entries)
    return "@S:" .. (exact and "X;" or "") .. (#entries > 0 and table.concat(entries, ";") or "-")
  end

  local function fireExpiryReceipt(state)
    if not state.terrainBridge or type(IsBurning) ~= "function" then return "" end
    local expired = {}
    for x, y in (state.burning or ""):gmatch("(%d+):(%d+)") do
      if IsBurning(tonumber(x), tonumber(y)) == false then
        expired[#expired + 1] = x .. ":" .. y
      end
    end
    return #expired > 0 and "@F:" .. table.concat(expired, ";") or ""
  end

  local function reactionReceipt(state, footprint, snowMelt, clearedSnow)
    if not state.terrainBridge or IsFreezing(40000, 2) ~= true then
      if state.rainSync then return nil end
      return ""
    end
    local knownWater, candidates, updates = {}, {}, {}
    for _, cell in ipairs(clearedSnow or {}) do updates[#updates + 1] = "N" .. cell end
    for _, cell in ipairs(snowMelt or {}) do knownWater[cell] = true end
    for x, y in (state.snowMelt or ""):gmatch("(%d+):(%d+):%d+") do
      local cell = x .. ":" .. y
      knownWater[cell] = true
      if not state.rainSync and IsFreezing(20000 + tonumber(x), tonumber(y)) == false then updates[#updates + 1] = "D" .. cell end
    end
    for x, y in (state.frozen or ""):gmatch("(%d+):(%d+)") do
      local cell = x .. ":" .. y
      if IsFreezing(tonumber(x), tonumber(y)) == false then
        updates[#updates + 1] = "I" .. cell
        candidates[cell] = true
      end
    end
    for x, y in (state.burning or ""):gmatch("(%d+):(%d+)") do
      if IsBurning(tonumber(x), tonumber(y)) == false then candidates[x .. ":" .. y] = true end
    end
    for kind, x, y in (state.reactions or ""):gmatch("([IDW])(%d+):(%d+)") do
      if kind == "W" then
        local cell = x .. ":" .. y
        knownWater[cell] = true
        if not state.rainSync and IsFreezing(20000 + tonumber(x), tonumber(y)) == false then updates[#updates + 1] = "D" .. cell end
      end
    end
    for _, cell in ipairs(footprint or {}) do candidates[cell[1] .. ":" .. cell[2]] = true end
    if state.rainSync then candidates = setup.map.battlefield end
    for cell in pairs(candidates) do
      local x, y = cell:match("^(%d+):(%d+)$")
      local wet = IsFreezing(20000 + tonumber(x), tonumber(y))
      if not knownWater[cell] and wet == true then
        updates[#updates + 1] = "W" .. cell
      elseif state.rainSync and knownWater[cell] and wet == false then
        updates[#updates + 1] = "D" .. cell
      elseif state.rainSync and wet ~= false and wet ~= true then
        return nil
      end
    end
    table.sort(updates)
    return #updates > 0 and "@R:" .. table.concat(updates, ";") or ""
  end

  function chargeObservation.mirrorAnimation(state)
    local displayed = chargeObservation.displayed
    local pending = state.charges or {}
    for key, revision in pairs(displayed) do
      local unit = state.units[key]
      local actor = steamActors[key]
      if not unit or unit.hp == 0 or actor.dead then
        displayed[key] = nil
      elseif not pending[key] then
        ChangeIdleAnimation(actor.name, AnimationType.BattleIdle)
        displayed[key] = nil
        log("Steam PvP charge animation cleared " .. key .. " registration=" .. revision)
      end
    end
    for key, charge in pairs(pending) do
      local unit = state.units[key]
      local actor = steamActors[key]
      if unit and unit.hp > 0 and not actor.dead and displayed[key] ~= charge.revision then
        local skill = mimic.chargeCommand(key, charge)
        if skill and skill.chargeIdleAnimation then
          ChangeIdleAnimation(actor.name, skill.chargeIdleAnimation)
          displayed[key] = charge.revision
          log("Steam PvP charge animation started " .. key .. " " .. charge.skill
            .. " registration=" .. charge.revision .. " animation=" .. skill.chargeIdleAnimation)
        end
      end
    end
  end

  function chargeObservation.record(outcome, key, charge)
    local ledger = chargeObservation
    if ledger.recorded[key] == charge.revision then return end
    ledger.recorded[key] = charge.revision
    ledger.events[#ledger.events + 1] = {outcome = outcome, key = key, revision = charge.revision}
    log("Steam PvP charge " .. outcome .. " " .. key .. " " .. charge.skill .. " registration=" .. charge.revision)
  end

  function chargeObservation.collect(state, units, exclude)
    local ledger = chargeObservation
    local entries, pending = {}, {}
    for _, event in ipairs(ledger.events) do
      local charge = state.charges and state.charges[event.key]
      if charge and charge.revision == event.revision then
        pending[#pending + 1] = event
      else
        ledger.recorded[event.key] = nil
      end
    end
    ledger.events = pending
    local keys = {}
    for key in pairs(state.charges or {}) do keys[#keys + 1] = key end
    table.sort(keys)
    for _, key in ipairs(keys) do
      local charge = state.charges[key]
      if key ~= exclude and ledger.recorded[key] ~= charge.revision then
        local actor = steamActors[key]
        if actor.dead or units[key] and units[key].hp == 0
            or IsStatusEffectTriggered(actor.name, EStatusEffectCHARGE_TIME) == false then
          ledger.record("C", key, charge)
        end
      end
    end
    for _, event in ipairs(ledger.events) do
      entries[#entries + 1] = event.outcome .. event.key .. ":" .. event.revision
    end
    return entries
  end

  function chargeObservation.suffix(state, units, registration, interrupted)
    local entries = chargeObservation.collect(state, units)
    if registration then table.insert(entries, 1, "S" .. registration) end
    if interrupted then entries[#entries + 1] = "C" .. registration .. ":" .. (state.revision + 1) end
    return #entries > 0 and "@CH:" .. table.concat(entries, ";") or ""
  end

  function chargeObservation.fireReceipt(state)
    local footprint, fires, seen = {}, {}, {}
    for _, event in ipairs(chargeObservation.events) do
      local charge = state.charges and state.charges[event.key]
      if event.outcome == "R" and charge and charge.revision == event.revision then
        local support = mimic.chargeCommand(event.key, charge)
        if support and support.terrain == "fire_area" then
          local x, y = charge.cell:match("^(%d+):(%d+)$")
          x, y = tonumber(x), tonumber(y)
          local radius = support.terrainRadius
          for dx = -radius, radius do
            for dy = -(radius - math.abs(dx)), radius - math.abs(dx) do
              local cx, cy = x + dx, y + dy
              local cell = cx .. ":" .. cy
              if setup.map.battlefield[cell] and not seen[cell] then
                seen[cell] = true
                footprint[#footprint + 1] = {cx, cy}
                if IsBurning(cx, cy) == true then fires[#fires + 1] = cell end
              end
            end
          end
        end
      end
    end
    table.sort(fires)
    return footprint, #footprint > 0 and "@CB:" .. (#fires > 0 and table.concat(fires, ";") or "-") or ""
  end

  -- Both native_result and engine_next use the same optional receipt suffixes.
  local function nativeReceiptSuffix(state, units, statuses, footprint, snowMelt, clearedSnow, wallSource, decoySource, fieldCast)
    local reactions = reactionReceipt(state, footprint, snowMelt, clearedSnow)
    if not reactions then return nil end
    local suffix = fireExpiryReceipt(state) .. reactions
    if state.windSync then
      local wind = type(GetWindType) == "function" and GetWindType()
      if wind ~= 0 and wind ~= 1 and wind ~= 2 and wind ~= 3 then
        if not observed or observed.revision ~= state.revision then
          log("Steam PvP wind read failed value=" .. tostring(wind) .. " type=" .. type(wind))
        end
        return nil
      end
      suffix = suffix .. "@WN:" .. wind
      if wind ~= state.wind then log("Steam PvP wind authority " .. wind .. " rev=" .. state.revision) end
    end
    if state.rainSync then
      local weather = type(GetWeatherType) == "function" and GetWeatherType()
      if type(weather) ~= "number" or weather < 0 or weather > 6 or weather % 1 ~= 0 then
        log("Steam PvP weather read failed value=" .. tostring(weather) .. " type=" .. type(weather))
        return nil
      end
      suffix = suffix .. string.format("@WX:%d", weather)
      if weather ~= state.weather then log("Steam PvP weather authority " .. weather .. " rev=" .. state.revision) end
    end
    if state.statusBridge then suffix = suffix .. statusReceipt(statuses, GetStatusEffectCount("@Q:") == -1) end
    if state.buffRead then
      local buffs = buffReceipt(units)
      if not buffs then return nil end
      suffix = suffix .. buffs
    end
    if state.fieldObjects then
      local _, reader = fieldObjectAdapters()
      local objects = fieldObjects.receipt(reader, setup.map.battlefield, wallSource, decoySource, fieldCast)
      if not objects then return nil end
      if objects ~= observedObjects then
        log("Steam PvP ice walls authority rev=" .. state.revision .. " " .. objects)
        observedObjects = objects
      end
      suffix = suffix .. objects
    end
    return suffix
  end

  local function settleRemoteMove(state)
    local x, y, suffix = state.remote:match("^%l+_%l+@(%d+):(%d+)(.*)$")
    local facing = suffix and suffix:match("^@(%l+)$")
    if not x or suffix ~= "" and not facing then return send(state, "native_reject") end
    local cell = {x = tonumber(x), y = tonumber(y)}
    local before = {}
    for key, unit in pairs(state.units) do
      if unit.hp > 0 then
        local name = steamActors[key].name
        local hp, tp = nativeStats(name)
        local actual = coordinate(GetActorMapGridLocation(name))
        if hp ~= unit.hp or tp ~= unit.tp or actual ~= unit.cell then
          log("Steam PvP host move baseline mismatch actor=" .. key .. " rev=" .. state.revision
            .. " cell=" .. tostring(actual) .. "/" .. unit.cell .. " hp=" .. tostring(hp) .. "/" .. unit.hp
            .. " tp=" .. tostring(tp) .. "/" .. unit.tp)
          return send(state, "native_reject")
        end
        before[key] = {hp = hp, tp = tp}
      end
    end
    -- A prior movement may have been undone through the room snapshot.
    sys_info[SysInfo.MOVE_COMMAND_USED] = 0
    local moved, trap, interrupted = replayFieldMove(cell, true, true)
    if not moved then return send(state, "native_reject") end
    local outcome = trap > 0 and "trap" or interrupted and "interrupt" or "arrived"
    if outcome == "arrived" then
      local actor = steamActors[state.active]
      local actual = coordinate(GetActorMapGridLocation(actor.name))
      if actual ~= x .. ":" .. y
          or facing and not syncPlacement(actor, {cell = actual, facing = facing}, state.revision) then
        return send(state, "native_abort")
      end
    end
    local entries, units, statuses = {}, {}, {}
    for key, prior in pairs(before) do
      local name = steamActors[key].name
      local hp, tp = nativeStats(name, true)
      local cell = hp and hp > 0 and coordinate(GetActorMapGridLocation(name))
      local direction = hp and hp > 0 and directionName(name)
      if not hp or hp > 0 and (not cell or not direction) then return send(state, "native_abort") end
      if hp > 0 and state.statusBridge then
        local status = statusTurns(name, GetStatusEffectCount("@Q:") == -1, (state.statuses or {})[key])
        if not status then return send(state, "native_abort") end
        statuses[#statuses + 1] = key .. ":" .. status
      end
      units[key] = {hp = hp}
      entries[#entries + 1] = string.format("%s:%d:%d:%d:%d:%s:%s", key, prior.hp, hp, prior.tp, tp,
        cell or state.units[key].cell, direction or "none")
    end
    table.sort(entries)
    local receipt = nativeReceiptSuffix(state, units, statuses)
    if not receipt then return send(state, "native_abort") end
    receipt = receipt .. chargeObservation.suffix(state, units)
    local report = "none@" .. table.concat(entries, ";") .. receipt .. "@MV:" .. outcome
    log("Steam PvP native move result " .. report)
    if not send(state, "native_result", report) then return send(state, "native_abort") end
    return true
  end

  local function readNativeTurnSlots(units)
    local slots = {}
    for key, unit in pairs(units) do
      if unit.hp > 0 then
        local mask = GetStatusEffectCount("@AT:" .. steamActors[key].name)
        if type(mask) ~= "number" or mask < 0 or mask > 63 then return nil end
        for index = 1, 6 do
          if mask % 2 == 1 then
            if slots[index] then return nil end
            slots[index] = key
          end
          mask = math.floor(mask / 2)
        end
      end
    end
    return slots
  end

  local function nativeTurnPreviewReceipt(units, active)
    if setup.seat ~= 1 or type(GetStatusEffectCount) ~= "function" or GetStatusEffectCount("@AT:") ~= -1 then
      return nil
    end
    local slots = readNativeTurnSlots(units)
    if (not slots or slots[1] ~= active) and BATTLE_STATUS_AT_BAR
        and IsOpen(BATTLE_STATUS_AT_BAR) and not IsUpdating(BATTLE_STATUS_AT_BAR) then
      ResetAtBar()
      slots = readNativeTurnSlots(units)
    end
    if not slots or slots[1] ~= active then return "-" end
    local keys = {}
    for index = 2, 6 do
      if slots[index] then keys[#keys + 1] = slots[index] end
    end
    return #keys > 0 and table.concat(keys, ";") or "-"
  end

  local function ordinaryChargeState(name)
    local words = {}
    for index, prefix in ipairs({"@CT:", "@CR:", "@CD:"}) do
      local word = GetStatusEffectCount(prefix .. name)
      if word == -3 then return nil, "special" end
      if type(word) ~= "number" or word < 0 or word >= 0x7f800000 then return nil end
      words[index] = string.format("%08x", word)
    end
    return table.concat(words)
  end

  local function chargeRoster(units)
    local keys = {}
    for key, unit in pairs(units) do
      if unit.hp > 0 then keys[#keys + 1] = key end
    end
    table.sort(keys)
    return keys
  end

  local function samplePreTurnCharge(state, units)
    if setup.seat ~= 1 or not state.hostActions or not state.engineOrder or not units[state.active]
        or units[state.active].hp == 0 or next(state.charges or {})
        or type(GetStatusEffectCount) ~= "function" or GetStatusEffectCount("@CT:") ~= -1 then return end
    local words = {}
    for index, key in ipairs(chargeRoster(units)) do
      local word = ordinaryChargeState(steamActors[key].name)
      if not word then return end
      words[index] = word
    end
    return table.concat(words, ";")
  end

  local function applyGuestCharge(words, units, revision)
    local expected, corrections, roster = {}, {}, chargeRoster(units)
    for word in words:gmatch("[0-9a-fxy]+") do expected[#expected + 1] = word end
    if #expected ~= #roster then return nil, false end
    for index, key in ipairs(roster) do
      local name = steamActors[key].name
      if expected[index] ~= "x" and expected[index] ~= "y" then
        local actual = ordinaryChargeState(name)
        if not actual then
          log("Steam PvP guest CT baseline unavailable rev=" .. revision .. " unit=" .. key)
          return nil, true
        end
        if actual ~= expected[index] then
          corrections[#corrections + 1] = {name = name, target = expected[index], baseline = actual}
        end
      end
    end
    local function restoreCharge()
      local complete = true
      for _, entry in ipairs(corrections) do
        if ordinaryChargeState(entry.name) ~= entry.baseline then
          local restored = GetStatusEffectCount("@CW:" .. entry.baseline .. ":" .. entry.name) == 0
            and ordinaryChargeState(entry.name) == entry.baseline
          if not restored then
            complete = false
            log("Steam PvP guest CT rollback failed " .. entry.name)
          end
        end
      end
      GetStatusEffectCount("@CT!")
      return complete
    end
    for _, entry in ipairs(corrections) do
      if GetStatusEffectCount("@CW:" .. entry.target .. ":" .. entry.name) ~= 0 then
        log("Steam PvP guest CT write rejected rev=" .. revision .. " unit=" .. entry.name)
        return nil, restoreCharge()
      end
    end
    for index, key in ipairs(roster) do
      if expected[index] ~= "x" and expected[index] ~= "y"
          and ordinaryChargeState(steamActors[key].name) ~= expected[index] then
        log("Steam PvP guest CT readback mismatch rev=" .. revision .. " unit=" .. key)
        return nil, restoreCharge()
      end
    end
    if GetStatusEffectCount("@CT!") ~= 0 then
      log("Steam PvP guest CT cache unavailable rev=" .. revision)
      return nil, restoreCharge()
    end
    return restoreCharge, #corrections
  end

  local function syncGuestPreTurnCharge(state, nativeActor, aligned)
    if setup.seat ~= 2 or not aligned or state.winner ~= 0 or state.remote or state.active == "0-0"
        or steamActors[state.active].name ~= nativeActor then return end
    if not state.schedule and state.ctRevision then
      guestHandoff.ctTurn = state.ctRevision
    end
    if not state.preCTRevision or state.preCTTurn ~= guestHandoff.ctTurn or next(state.charges or {})
        or GetStatusEffectCount("@CT:") ~= -1 then return end
    if state.preCTRevision ~= guestHandoff.preCTAttempt then
      local applied, corrected = applyGuestCharge(state.preCTWords, state.units, state.preCTRevision)
      guestHandoff.preCTAttempt = state.preCTRevision
      if applied then
        guestHandoff.preCTApplied = state.preCTRevision
        log("Steam PvP guest pre-turn CT rev=" .. state.preCTRevision .. " actor=" .. state.active
          .. " corrected=" .. corrected)
      end
    end
    return guestHandoff.preCTApplied == state.preCTRevision
  end

  local function refreshGuestNativeBar(state, nativeActor, aligned)
    if setup.seat ~= 2 or (not state.ctRevision and not nativeTurnBar) then return end
    local actor = steamActors[state.active]
    if not aligned or not state.ctRevision or state.schedule or state.remote or not actor or actor.name ~= nativeActor
        or #state.turns < 2 or not BATTLE_STATUS_AT_BAR or GetStatusEffectCount("@CT:") ~= -1 then
      if nativeTurnBar then guestBarRevision = nil end
      nativeTurnBar = false
      hideVanillaTurnBar()
      return
    end
    if guestBarRevision == state.ctRevision and (not nativeTurnBar or IsOpen(BATTLE_STATUS_AT_BAR)) then return end
    if IsUpdating(BATTLE_STATUS_AT_BAR) then return end
    guestBarRevision = state.ctRevision
    nativeTurnBar = false
    local restoreCharge, corrected = applyGuestCharge(state.chargeWords, state.units, state.ctRevision)
    if not restoreCharge then
      if corrected and guestBarRetryRevision ~= state.ctRevision then
        guestBarRetryRevision = state.ctRevision
        guestBarRevision = nil
      end
      hideVanillaTurnBar()
      return
    end
    if not IsOpen(BATTLE_STATUS_AT_BAR) then OpenMenu(BATTLE_STATUS_AT_BAR, "") end
    ResetAtBar()
    local hostOrder = table.concat(state.turns, ";")
    local function readOrder()
      local slots, preview = readNativeTurnSlots(state.units), {}
      for index = 1, 6 do
        if slots and slots[index] then preview[#preview + 1] = slots[index] end
      end
      return preview[1] == state.active and table.concat(preview, ";") == hostOrder, preview
    end
    local matched, preview = readOrder()
    -- The first refresh can still expose the queue from before actor removal.
    if not matched and type(WaitFrame) == "function" then
      WaitFrame(1)
      if GetStatusEffectCount("@CT!") == 0 then
        ResetAtBar()
        matched, preview = readOrder()
      end
    end
    nativeTurnBar = matched
    if not nativeTurnBar then
      restoreCharge()
      hideVanillaTurnBar()
    end
    log("Steam PvP guest native bar rev=" .. state.ctRevision .. " ct=true queue=" .. tostring(nativeTurnBar)
      .. " corrected=" .. corrected .. " local=" .. table.concat(preview, ";")
      .. " host=" .. table.concat(state.turns, ";"))
  end

  local function reportEngineHandoff(state, actor)
    local entries, livingSides = {}, {}
    local liveUnits = {}
    local statuses = {}
    for key, unit in pairs(state.units) do
      if unit.hp > 0 then
        local entry = steamActors[key]
        local name = entry.name
        local hp, tp = 0, unit.tp
        if not entry.dead then hp, tp = nativeStats(name, true) end
        local cell = hp and hp > 0 and coordinate(GetActorMapGridLocation(name))
        local facing = hp and hp > 0 and directionName(name)
        if not hp or hp > 0 and (not cell or not facing) then
          log("Steam PvP engine handoff could not read " .. key .. " rev=" .. state.revision)
          return
        end
        if hp > 0 then livingSides[key:sub(1, 1)] = true end
        liveUnits[key] = {hp = hp}
        if state.statusBridge and hp > 0 then
          local status = statusTurns(name, GetStatusEffectCount("@Q:") == -1, (state.statuses or {})[key])
          if not status then
            log("Steam PvP engine handoff could not read statuses for " .. key)
            return
          end
          statuses[#statuses + 1] = key .. ":" .. status
        end
        entries[#entries + 1] = string.format("%s:%d:%d:%s:%s", key, hp, tp,
          cell or unit.cell, facing or "none")
      end
    end
    table.sort(entries)
    local terminal = not (livingSides["1"] and livingSides["2"])
    if actor == "0-0" and not terminal then return end
    local charges = chargeObservation.suffix(state, liveUnits)
    local footprint, fire = chargeObservation.fireReceipt(state)
    local suffix = nativeReceiptSuffix(state, liveUnits, statuses, footprint)
    if not suffix then
      log("Steam PvP could not read native receipts during handoff")
      return
    end
    suffix = suffix .. fire .. charges
    if not terminal then
      local preview = nativeTurnPreviewReceipt(liveUnits, actor)
      if preview then suffix = suffix .. "@AT:" .. preview end
      if preview and type(GetStatusEffectCount) == "function" and GetStatusEffectCount("@CT:") == -1 then
        local words = {}
        local roster = chargeRoster(liveUnits)
        for index, key in ipairs(roster) do
          local charge = (state.charges or {})[key]
          if charge and chargeObservation.recorded[key] ~= charge.revision then
            -- A registered charge uses an associated clock. Keep ordinary CT available for the rest of the roster.
            words[index] = "x"
          else
            local word, reason = ordinaryChargeState(steamActors[key].name)
            if reason == "special" and preview ~= "-" then
              word = "y"
              log("Steam PvP host CT special rev=" .. state.revision .. " unit=" .. key)
            end
            if not word then
              log("Steam PvP host CT unavailable rev=" .. state.revision .. " unit=" .. key)
              break
            end
            words[index] = word
          end
        end
        if #words == #roster then suffix = suffix .. "@CT:" .. table.concat(words, ";") end
      end
    end
    return actor .. "@" .. table.concat(entries, ";") .. suffix, terminal
  end

  local function reportTerminalHandoff(state)
    local payload, terminal = reportEngineHandoff(state, "0-0")
    if payload and terminal then
      log("Steam PvP engine terminal handoff " .. payload)
      return send(state, "engine_next", payload)
    end
  end

  local originalAIType, originalActiveUnitAI = GetAIType, OnActiveUnitAI
  if setup.seat == 1 and type(originalAIType) == "function" and type(originalActiveUnitAI) == "function" then
    local forcedState
    function GetAIType(name, ...)
      if TSModTitlePvPActive and name == sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
          and TSModPvpGetOwner(name) and type(GetStatusEffectCount) == "function" then
        local state = snapshot()
        if state and state.winner == 0 and state.hostActions and state.statusBridge and state.schedule ~= nil
            and GetStatusEffectCount("@Q:") == -1 then
          local angry = GetStatusEffectCount("@LF0:" .. name) > 0
          if angry or GetStatusEffectCount("@L_0:" .. name) > 0 then
            forcedState = state
            log("Steam PvP forced AI selected " .. name .. " rev=" .. state.revision
              .. (angry and " status=ANGRY" or " status=TEMPTATION"))
            return angry and EUnitAITypeANGRY or EUnitAITypeNORMAL
          end
        end
      end
      return originalAIType(name, ...)
    end

    function OnActiveUnitAI(...)
      local state = forcedState
      forcedState = nil
      if not state then return originalActiveUnitAI(...) end
      -- Read the decisions and results the stock AI loop already consumes.
      local getAction, decideTarget, checkAttack = GetAIAction, DecideAITarget, CheckAttackType
      local getDamage, getMiss = GetDamageInfo, GetMissDamageInfo
      GetAIAction = function(...)
        local action = getAction(...)
        if action then
          log("Steam PvP forced AI action rev=" .. state.revision .. " type=" .. tostring(action.Action)
            .. " command=" .. tostring(action.GopID) .. " parameter=" .. tostring(action.AttackParamGopID)
            .. " cell=" .. tostring(action.PosX) .. ":" .. tostring(action.PosY))
        end
        return action
      end
      DecideAITarget = function(...)
        local result = decideTarget(...)
        local command = GetCurrentAttackCommand()
        log("Steam PvP forced AI decision rev=" .. state.revision .. " result=" .. tostring(result)
          .. " parameter=" .. tostring(command and command.AttackParam)
          .. " reserved=" .. tostring(coordinate(GetAttackTargetCoordinate())))
        return result
      end
      CheckAttackType = function(...)
        local info = checkAttack(...)
        log("Steam PvP forced AI attack type rev=" .. state.revision .. " type=" .. tostring(info and info.Type))
        return info
      end
      local function resultProbe(label, read)
        return function(...)
          local result = read(...)
          for name in pairs(result or {}) do
            log("Steam PvP forced AI " .. label .. " rev=" .. state.revision .. " target=" .. tostring(name))
          end
          return result
        end
      end
      GetDamageInfo, GetMissDamageInfo = resultProbe("damage", getDamage), resultProbe("miss", getMiss)
      local result = originalActiveUnitAI(...)
      GetAIAction, DecideAITarget, CheckAttackType = getAction, decideTarget, checkAttack
      GetDamageInfo, GetMissDamageInfo = getDamage, getMiss
      forcedState = nil
      log("Steam PvP forced AI completed rev=" .. state.revision)
      reportTerminalHandoff(state)
      return result
    end
  end

  local function finishHostTurn(state, name)
    local moved = state.schedule % 2
    local acted = math.floor(state.schedule / 2)
    sys_info[SysInfo.MOVE_COMMAND_USED] = moved
    sys_info[SysInfo.SOMETHING_MOVED] = moved
    sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] = moved
    sys_info[SysInfo.ATTACK_COMMAND_USED] = acted
    sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = acted

    clearPlayerTurn(name)
    _retry(SYS_WaitRefreshDangerArea)
    if acted == 0 then
      SetActionInputMode(INPUT_MODE_ON_STAGE)
      OnStartUnitAction()
    end
    TriggerUnitSeriesTurnEndEvent(name)
    CheckAndGoInterruptActionByTurnEnd(name)
    CheckBattleEndAndWork()
    if g_GameEnd == 0 then
      if acted == 0 and g_PlayerActiveUnitAfterAction then g_PlayerActiveUnitAfterAction(name) end
      if g_TurnEndPlayerUnitFunction then g_TurnEndPlayerUnitFunction(name) end
      local nativeBehaviour = GetCurrentActionBehaviour
      GetCurrentActionBehaviour = function() return state.schedule end
      OnEndActiveUnitTurn()
      GetCurrentActionBehaviour = nativeBehaviour
    end
    SetCommonButtonGuideId("COMMON_BTNGUIDE_EMPTY")
    if state.hostActions then reportTerminalHandoff(state) end
  end

  local function prepareNativeTurn(entry)
    local name = entry.name
    if sys_info[SysInfo.BATTLE_STEP_FOR_SERIALIZE_COPY] ~= 0 then return false end
    sys_info[SysInfo.BATTLE_ABILITY_DOUBLE_ACTION_USING] = 0
    OnPreStartActiveUnitCommandSelect()
    if IsSkipTurn() then
      OnSkipTurn(name)
      sys_info[SysInfo.MOVE_COMMAND_USED] = 1
      sys_info[SysInfo.ATTACK_COMMAND_USED] = 1
      sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] = 1
      sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = 1
      if g_TurnEndPlayerUnitFunction then g_TurnEndPlayerUnitFunction(name) end
      return true
    end
    if IsBattleUnitDead(name) then
      Wait(1)
      IncrementDefeatUnitCountByOccupantType(name)
      DestroyActor(name)
      entry.dead = true
      ResetAtBar()
      return true
    end
    return false
  end

  local originalActiveAbility = OnActiveAbility
  if setup.seat == 1 and type(BeginDelayedAttack) == "function" and type(DeleteActiveAbility) == "function" then
    local originalBeginDelayedAttack, originalDeleteActiveAbility = BeginDelayedAttack, DeleteActiveAbility
    function BeginDelayedAttack(...)
      local context = chargeObservation.context
      local result = originalBeginDelayedAttack(...)
      if context and result then
        for key, charge in pairs(context.state.charges) do
          local actor = steamActors[key]
          local support = mimic.chargeCommand(key, charge)
          if actor.name == sys_info[SysInfo.BATTLE_ACTIVE_UNIT] and result.AbilityId == charge.skill
              and support and result.AttackId == support.parameter then
            chargeObservation.collect(context.state, context.state.units, key)
            context.key, context.charge, context.actor = key, charge, actor.name
            break
          end
        end
      end
      return result
    end
    function DeleteActiveAbility(actor, ...)
      local result = originalDeleteActiveAbility(actor, ...)
      local context = chargeObservation.context
      if context and actor == context.actor then
        chargeObservation.record("R", context.key, context.charge)
        context.actor = nil
      end
      return result
    end
  end
  if type(originalActiveAbility) == "function" then
    function OnActiveAbility(...)
      local state = setup.seat == 1 and snapshot()
      local previous = chargeObservation.context
      chargeObservation.context = state and state.hostActions and state.schedule ~= nil
        and state.charges and next(state.charges) and {state = state} or nil
      local result = originalActiveAbility(...)
      chargeObservation.context = previous
      if state and state.hostActions and state.schedule ~= nil then
        reportTerminalHandoff(state)
      end
      return result
    end
  end

  local function nativeMoney()
    local ok, balance = pcall(GetGameMoney)
    if ok and type(balance) == "number" and balance >= 0 and balance == math.floor(balance) then return balance end
  end

  local function setNativeMoney(balance)
    local current = nativeMoney()
    if current == nil then return false end
    if current ~= balance then pcall(AddGameMoney, balance - current) end
    return nativeMoney() == balance
  end

  local function restoreBattleFunds(scope)
    if not scope or scope.restored then return true end
    scope.restored = setNativeMoney(scope.saved)
    return scope.restored
  end

  local function withBattleFunds(fn, state, name, balance)
    if balance == nil then return fn(state, name) end
    local saved = nativeMoney()
    if saved == nil or type(AddGameMoney) ~= "function" then
      TSModTitlePvPFinish("Steam PvP: native battle money is unavailable")
      return
    end
    local scope = {saved = saved}
    if not setNativeMoney(balance) then
      restoreBattleFunds(scope)
      TSModTitlePvPFinish("Steam PvP: native battle money could not be configured")
      return
    end
    local action, target = fn(state, name, scope)
    if not restoreBattleFunds(scope) then
      TSModTitlePvPFinish("Steam PvP: native money could not be restored")
      return
    end
    return action, target
  end

  local function settleBattleFunds(scope, owner, before, cost, remoteResolved)
    local after = nativeMoney()
    local debit = "native"
    if owner == 2 and after == before and remoteResolved then
      -- The original sequence can resolve a team B action without touching the shared wallet.
      after = before - cost
      debit = "room"
    end
    local restored = restoreBattleFunds(scope)
    log("Steam PvP battle funds seat=" .. owner .. " before=" .. before
      .. " after=" .. tostring(after) .. " restored=" .. tostring(restored) .. " debit=" .. debit)
    if restored and after == before - cost then return after end
  end

  function mimic.command(state, key)
    local copy = (state.mimicCopies or {})[state.active]
    if not copy or copy.skill ~= key then return (steamActors[state.active].nativeSkills or {})[key] end
    return originalCopySkills and originalCopySkills[key]
  end

  function mimic.register(name, source, skill)
    local casterTeam, sourceTeam = GetTeamId(name), GetTeamId(source)
    local remote = casterTeam == ETeamIdTEAM_B
    local ok, result = pcall(function()
      -- The original player-side action runs with the caster on team A.
      if remote then
        ChangeUnitFriendlyType(name, true)
        ChangeUnitFriendlyType(source, false)
        if GetTeamId(name) ~= ETeamIdTEAM_A or GetTeamId(source) ~= ETeamIdTEAM_B then
          error("could not orient the native copy action")
        end
      end
      SetLastUseAbilityIdAtAIUnit(source, skill)
      return CallMimicAbility(name)
    end)
    if remote then
      ChangeUnitFriendlyType(source, sourceTeam == ETeamIdTEAM_A)
      ChangeUnitFriendlyType(name, false)
      if GetTeamId(name) ~= casterTeam or GetTeamId(source) ~= sourceTeam then return nil end
    end
    if not ok then
      log("Steam PvP native mimic failed " .. tostring(result))
      return nil
    end
    log("Steam PvP native mimic request " .. name .. " source=" .. source .. " skill=" .. skill
      .. " result=" .. tostring(result and result.IsSuccess)
      .. " owner=" .. tostring(result and result.AbilityOwnerUnitName)
      .. " ability=" .. tostring(result and result.LastUseAbilityName))
    if type(result) ~= "table" then return nil end
    if result.IsSuccess ~= "true" then return false end
    if result.AbilityOwnerUnitName ~= source or result.LastUseAbilityName ~= skill then return nil end
    ClearLastUseAbility(source)
    return true
  end

  local function executeNativeAttack(state, name, command, key, target, continues, support, remoteLease, destination,
                                     actionStarted, fundsScope)
    local function reject(reason)
      cancelSelection()
      if remoteLease then
        log("Steam PvP host remote rejected " .. reason)
        send(remoteLease, "native_reject")
      else
        if state.iceTest then log("Steam PvP native selection rejected " .. key .. ": " .. reason) end
        message("PvP: " .. reason)
      end
    end
    local fundsCost = type(support) == "table" and support.fundsCost or 0
    local fundsOwner, fundsBefore
    if fundsCost > 0 then
      fundsOwner = tonumber(state.active:sub(1, 1))
      fundsBefore = state.battleFunds and state.battleFunds[fundsOwner]
      if not fundsScope or not fundsBefore or fundsBefore < fundsCost or nativeMoney() ~= fundsBefore then
        return reject("battle funds are out of sync")
      end
    end
    local item = type(support) == "table" and support.item
    local itemBefore, itemTeam
    if item and item ~= "" then
      local owner = tonumber(state.active:sub(1, 1))
      itemTeam = owner == setup.seat and 0 or 1
      itemBefore = state.inventory and state.inventory[owner][item]
      if not inventoryOpen or not itemBefore or itemBefore < support.itemCount
          or inventoryCount(itemTeam, item) ~= itemBefore then
        return reject("battle inventory is out of sync")
      end
    end
    local extraSeries = type(support) == "table" and support.extraSeries
    local delayed = type(support) == "table" and support.delayed
    local terrain = type(support) == "table" and support.terrain
    if delayed and terrain and terrain ~= "" then
      if not state.terrainBridge or IsFreezing(40000, 2) ~= true then
        return reject("charged fire needs the native terrain bridge")
      end
      terrain = nil
    end
    local ice = terrain == "ice" or terrain == "ice_area" or terrain == "ice_line" or terrain == "ice_wall"
    local fire = terrain == "fire_area" or terrain == "fire_point" or terrain == "fire_front5" or terrain == "fire_line"
    if (terrain == "ice_tomb" or terrain == "ice_line" or terrain == "fire_line")
        and (not state.terrainBridge or IsFreezing(40000, 2) ~= true) then
      return reject("this skill needs the isolated terrain bridge")
    end
    local readTerrain, applyTerrain = IsFreezing, StartFreeze
    if fire then readTerrain, applyTerrain = IsBurning, StartFire end
    local bulwark = type(support) == "table" and support.bulwark
    local swap = type(support) == "table" and support.swap
    if delayed and not (state.hostActions and state.iceTest) then
      return reject("charged skills need host settlement and the effects test mode")
    end
    if delayed and (type(IsStatusEffectTriggered) ~= "function" or EStatusEffectCHARGE_TIME == nil
        or IsStatusEffectTriggered(name, EStatusEffectCHARGE_TIME) == true) then
      return reject("the engine cannot start a new charge")
    end
    local attackType = CheckAttackType(true)
    local expectedType = delayed and "Delay" or "Instant"
    local index = type(command.AttackParam) == "string" and command.AttackParam ~= ""
      and GetBattleSequenceIndex(command.AttackParam)
    if type(index) ~= "number" or (not swap and (not attackType or attackType.Type ~= expectedType)) then
      return reject("no valid native attack context")
    end
    local count = CheckTargetDefendersUnitAlive(name)
    if not delayed and count ~= -1 and (type(count) ~= "number" or count <= 0)
        and CheckApplicateAction(name) ~= true then
      return reject("the game could not resolve the selected target")
    end
    if (ice or fire) and (not state.iceTest or type(readTerrain) ~= "function" or type(applyTerrain) ~= "function") then
      return reject("this skill needs the terrain test mode and native terrain functions")
    end

    local trackCharge = state.statusBridge and type(IsStatusEffectTriggered) == "function"
      and EStatusEffectCHARGE_TIME ~= nil
    local before, seriesTarget, bulwarkTarget, exchangeTarget = {}, nil, nil, nil
    for id, unit in pairs(state.units) do
      if unit.hp > 0 then
        local actor = steamActors[id].name
        local actual = coordinate(GetActorMapGridLocation(actor))
        if actual ~= unit.cell then
          log("Steam PvP native grid mismatch before action " .. id .. " expected=" .. unit.cell
            .. " actual=" .. tostring(actual) .. " rev=" .. state.revision)
          return reject("position corrected. Select the target again.")
        end
        local hp, tp = nativeStats(actor)
        local statusCount = type(GetStatusEffectCount) == "function" and GetStatusEffectCount(actor)
        if not hp or hp == 0 then
          return reject("unit data is out of sync")
        end
        before[id] = {hp = hp, tp = tp, statusCount = statusCount}
        if state.windSync then
          before[id].wind = IsStatusEffectTriggered(actor, windStatus) == true
        end
        if state.rainSync then
          before[id].rain = IsStatusEffectTriggered(actor, rain.status) == true
        end
        if state.statusBridge then
          local _, mirroredCount = statusTurns(actor, GetStatusEffectCount("@Q:") == -1, (state.statuses or {})[id])
          if not mirroredCount then
            log("Steam PvP could not read statuses before action for " .. id)
            return reject("unit status is out of sync")
          end
          before[id].mirroredCount = mirroredCount
          if trackCharge then
            before[id].charging = IsStatusEffectTriggered(actor, EStatusEffectCHARGE_TIME) == true
          end
        end
        if swap and unit.cell == target and id ~= state.active then exchangeTarget = actor end
        if unit.cell == target and id ~= state.active and id:sub(1, 1) == state.active:sub(1, 1) then
          if extraSeries and not support.selfSeries then seriesTarget = id end
          if bulwark then bulwarkTarget = id end
        end
      end
    end
    if extraSeries and support.selfSeries and before[state.active] and target == state.units[state.active].cell then
      seriesTarget = state.active
    end
    if extraSeries and (not seriesTarget or type(IsStatusEffectTriggered) ~= "function"
        or EStatusEffectACT_TWICE == nil) then
      return reject("the engine could not resolve the extra action recipient")
    end
    if swap then
      local defenders = GetDefenderInfo()
      if not exchangeTarget or not defenders or not defenders[1] or defenders[1].Id ~= exchangeTarget
          or type(SwapUnitPosition) ~= "function" then
        return reject("the engine did not resolve the selected swap unit")
      end
    end
    local lease = remoteLease
    local terrainCells, snowBefore = {}, {}
    if ice or fire then
      local centerX, centerY = target:match("^(%d+):(%d+)$")
      centerX, centerY = tonumber(centerX), tonumber(centerY)
      local function add(x, y)
        if setup.map.battlefield[x .. ":" .. y] then terrainCells[#terrainCells + 1] = {x, y} end
      end
      if terrain == "fire_front5" or terrain == "ice_line" or terrain == "fire_line" or terrain == "ice_wall" then
        local fromX, fromY = state.units[state.active].cell:match("^(%d+):(%d+)$")
        fromX, fromY = tonumber(fromX), tonumber(fromY)
        local sameX, sameY = fromX == centerX, fromY == centerY
        if sameX == sameY then return reject("the line requires a cardinal target") end
        if terrain == "fire_front5" or terrain == "ice_wall" then
          local radius = terrain == "ice_wall" and 1 or 2
          for offset = -radius, radius do
            add(centerX + (sameX and offset or 0), centerY + (sameY and offset or 0))
          end
        else
          local dx = sameX and 0 or (centerX > fromX and 1 or -1)
          local dy = sameY and 0 or (centerY > fromY and 1 or -1)
          for distance = 1, support.terrainReach do
            add(fromX + distance * dx, fromY + distance * dy)
          end
        end
      else
        if terrain == "ice_area" or terrain == "fire_area" then
          local radius = support.terrainRadius or 1
          for dx = -radius, radius do
            local height = radius - math.abs(dx)
            for dy = -height, height do
              add(centerX + dx, centerY + dy)
            end
          end
        else
          add(centerX, centerY)
        end
      end
      if state.terrainBridge and type(IsFreezing) == "function"
          and IsFreezing(40000, fire and 0 or 3) == true then
        for _, cell in ipairs(terrainCells) do
          if IsFreezing(10000 + cell[1], cell[2]) == true then
            snowBefore[#snowBefore + 1] = cell
          end
        end
      end
    end
    if not lease then
      local accepted
      local order = key .. "@" .. target .. (destination and "@" .. destination or "")
      accepted, lease = send(state, "native_begin", order)
      if not accepted then return reject("native attack was not accepted") end
    end

    local executionTarget = coordinate(GetAttackTargetCoordinate())
    if executionTarget ~= target then
      log("Steam PvP native target changed before execution " .. key .. " rev=" .. lease.revision
        .. " expected=" .. target .. " reserved=" .. tostring(executionTarget))
      cancelSelection()
      send(lease, "native_reject")
      if not remoteLease then message("PvP: native target changed. Select the target again.") end
      return
    end

    log("Steam PvP native attack begin " .. name .. " " .. key .. " -> " .. target
      .. " sequence=" .. index .. " revision=" .. lease.revision)
    local started = os.time()
    InitMimicInfo()
    local copiedSource, copiedSkill
    if support.mimicCopy then
      if not IsAssignUnitSelect("FOR_ALL") then
        cancelSelection()
        send(lease, "native_reject")
        return
      end
      local offer = lease.mimicOffer
      if not offer or state.units[offer.source].cell ~= target then
        send(lease, "native_abort")
        return
      end
      copiedSource = offer.source
      local skill = offer.skill
      log("Steam PvP mimic source=" .. copiedSource .. " offer=" .. tostring(skill))
      if skill then
        local registered = mimic.register(name, steamActors[copiedSource].name, skill)
        if registered == nil then
          send(lease, "native_abort")
          return
        end
        if registered then copiedSkill = skill end
      end
    end
    if not actionStarted then OnStartUnitAction() end
    if remoteLease and support.mimicCopy then OnStartLastAction() end
    restoreSelectionCamera = true
    ReflectAttackerUnitReservedDirection(name)
    local attackFacing = directionName(name) or "none"
    local function traceAnimation(phase, detail)
      if not animationResearch or delayed then return end
      log("Animation research host phase=" .. phase .. " lease_rev=" .. lease.revision
        .. " skill=" .. key .. " parameter=" .. tostring(command.AttackParam)
        .. " caster=" .. state.active .. " cell=" .. target .. " facing=" .. attackFacing
        .. (detail and " " .. detail or ""))
    end
    SetBattleCursorVisibility(false)
    CloseMenuBattleAll()
    if swap then SwapUnitPosition(name, exchangeTarget) end
    local fieldCast = support.fieldTemplate and {kind = support.fieldObject, template = support.fieldTemplate,
      source = state.active, origin = state.units[state.active].cell, cell = target} or nil
    if delayed then
      sys_info[SysInfo.ATTACK_COMMAND_USED] = 1
      sys_info[SysInfo.BATTLE_UNIT_TURN_ACTED] = 1
      if GetBattleSequenceIndexCT(command.AttackParam) ~= SEQ_LS_END then
        BeginPlaySequenceCTForBattle(command.InfoGopId)
      end
      RegistDelayAbility(name)
      if IsStatusEffectTriggered(name, EStatusEffectCHARGE_TIME) ~= true then
        log("Steam PvP charge status missing after registration " .. name)
        send(lease, "native_abort")
        return
      end
      AttachBattleCursorToActiveUnit()
      sys_info[SysInfo.MOVE_COMMAND_USED] = 1
      sys_info[SysInfo.SOMETHING_MOVED] = 1
      sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] = 1
      log("Steam PvP registered delayed skill " .. key .. " rev=" .. lease.revision)
    else
      if support.stockItem then ConsumeItem(name, command.InfoGopId) end
      log("Steam PvP native sequence start")
      traceAnimation("sequence_start", "index=" .. tostring(index) .. " command=" .. tostring(command.InfoGopId))
      BeginPlaySequenceForBattle(name, index, command.Category, command.InfoGopId)
      traceAnimation("sequence_returned")
      log("Steam PvP native sequence returned")
      if support.stockItem and not state.doubleItemPending then
        AddTP(name, -support.doubleTP)
      end
    end
    if fieldCast and fieldCast.kind == "turret" then
      local turret = fieldObjectAdapters().turret
      local registered, reason
      for _ = 1, 15 do
        if not turret then break end
        registered, reason = turret.register(fieldCast)
        if registered then break end
        WaitFrame(1)
      end
      if not registered then
        log("Steam PvP turret camp registration failed at " .. target .. ": " .. (reason or "bridge unavailable"))
        send(lease, "native_abort")
        return
      end
    end
    if key == "BATTLE_ABILITY_DECOY" then
      local casterTeam = GetTeamId(name)
      local decoy = fieldObjects.decoyReplica
      local bound = decoy.bindTeamAt(target, casterTeam)
      for _ = 1, 15 do
        if bound then break end
        WaitFrame(1)
        bound = decoy.bindTeamAt(target, casterTeam)
      end
      if not bound then
        log("Steam PvP decoy not registered at " .. target .. " for native team " .. tostring(casterTeam))
        send(lease, "native_abort")
        return
      end
    end
    local fundsTargetResolved = false
    if not swap then
      if not delayed then
        _retry(SYS_WaitTrapActivationEffectExec)
        if state.hostActions then CheckTrapAndSlipAfterAction(name) end
        local damage = GetDamageInfo()
        DamageUnitsTrigger(name, damage)
        local misses = GetMissDamageInfo()
        if animationResearch then
          local hits, missesSeen = {}, {}
          for id in pairs(before) do
            local actor = steamActors[id].name
            if damage and damage[actor] ~= nil then hits[#hits + 1] = id end
            if misses and misses[actor] ~= nil then missesSeen[#missesSeen + 1] = id end
          end
          table.sort(hits)
          table.sort(missesSeen)
          traceAnimation("reaction_targets", "hits=" .. table.concat(hits, ",")
            .. " misses=" .. table.concat(missesSeen, ","))
        end
        if fundsBefore and remoteLease then
          local enemy = tostring(3 - fundsOwner)
          for id in pairs(before) do
            local actor = steamActors[id].name
            if id:sub(1, 1) == enemy
                and (damage and damage[actor] ~= nil or misses and misses[actor] ~= nil) then
              fundsTargetResolved = true
              break
            end
          end
        end
        if state.iceTest and type(support) == "table" and support.delaysTurn then
          for id, unit in pairs(state.units) do
            local targetName = steamActors[id].name
            local hit = damage and damage[targetName] ~= nil or false
            local missed = misses and misses[targetName] ~= nil or false
            if unit.hp > 0 and (unit.cell == target or hit or missed) then
              log("Steam PvP native delay outcome " .. key .. " actor=" .. state.active .. " target=" .. id
                .. " rev=" .. lease.revision .. " hit=" .. tostring(hit) .. " miss=" .. tostring(missed))
            end
          end
        end
        MissUnitsTrigger(name, misses)
        log("Steam PvP native damage triggers returned")
      end
      CheckAndGoInterruptActionByActionEnd(name)
      CheckAfterAttackSequenceTrigger()
    end
    TriggerUnitActionEndEvent(name)
    if g_PlayerActiveUnitAfterAction then g_PlayerActiveUnitAfterAction(name) end
    if swap or delayed then UpdateEvaluationInfo() end
    if not delayed then OnActionEndRemainingMoveAction() end
    ClearCellInfo()
    log("Steam PvP native end-of-action triggers returned")

    if seriesTarget and not IsStatusEffectTriggered(steamActors[seriesTarget].name, EStatusEffectACT_TWICE) then
      log("Steam PvP Twofold Turn status missing on " .. seriesTarget)
      send(lease, "native_abort")
      return
    end
    local after, livingSides, statuses = {}, {}, {}
    for id, previous in pairs(before) do
      local actor = steamActors[id].name
      local hp, tp = nativeStats(actor, true)
      local cell = hp and hp > 0 and coordinate(GetActorMapGridLocation(actor))
      local direction = hp and hp > 0 and directionName(actor) or "none"
      local count = hp and hp > 0 and previous.statusCount and GetStatusEffectCount(actor)
      local knownChange = (id == seriesTarget or delayed and id == state.active)
        and count and count == previous.statusCount + 1
      local weatherDelta = 0
      if count and state.windSync then
        local windy = IsStatusEffectTriggered(actor, windStatus) == true
        weatherDelta = (windy and 1 or 0) - (previous.wind and 1 or 0)
      end
      if count and state.rainSync then
        local rainy = IsStatusEffectTriggered(actor, rain.status) == true
        weatherDelta = weatherDelta + (rainy and 1 or 0) - (previous.rain and 1 or 0)
      end
      if count and (state.windSync or state.rainSync) then
        knownChange = knownChange or count == previous.statusCount + weatherDelta
      end
      if state.statusBridge and hp and hp > 0 then
        local turns, mirroredCount = statusTurns(actor, GetStatusEffectCount("@Q:") == -1, (state.statuses or {})[id])
        if not turns then
          log("Steam PvP could not read statuses after action for " .. id)
          send(lease, "native_abort")
          return
        end
        statuses[#statuses + 1] = id .. ":" .. turns
        local delta = mirroredCount - previous.mirroredCount + weatherDelta
        if trackCharge then
          local charging = IsStatusEffectTriggered(actor, EStatusEffectCHARGE_TIME) == true
          delta = delta + (charging and 1 or 0) - (previous.charging and 1 or 0)
        end
        knownChange = count and (count == previous.statusCount + delta
          or (id == seriesTarget or delayed and not trackCharge and id == state.active)
            and count == previous.statusCount + delta + 1)
      end
      if not hp or (hp > 0 and (not cell or direction == "none"
          or previous.statusCount and count ~= previous.statusCount and not knownChange)) then
        log("Steam PvP unsupported native state change on " .. id .. " count="
          .. tostring(previous.statusCount) .. "->" .. tostring(count)
          .. " cell=" .. tostring(cell) .. " direction=" .. tostring(direction))
        send(lease, "native_abort")
        return
      end
      if hp > 0 then livingSides[id:sub(1, 1)] = true end
      after[id] = {hp = hp, tp = tp, cell = cell or state.units[id].cell, direction = direction}
    end
    local attacker = after[state.active]
    local fundsAfter
    if fundsBefore then
      local tpSpent = before[state.active].tp - attacker.tp
      local remoteResolved = remoteLease and fundsTargetResolved and tpSpent == support.tpCost
      log("Steam PvP battle funds outcome seat=" .. fundsOwner .. " tp=" .. tpSpent
        .. " targetResolved=" .. tostring(fundsTargetResolved))
      fundsAfter = settleBattleFunds(fundsScope, fundsOwner, fundsBefore, fundsCost, remoteResolved)
      if not fundsAfter then
        send(lease, "native_abort")
        return
      end
    end
    if not delayed and not remoteLease and not continues and attacker.hp > 0 and livingSides["1"] and livingSides["2"] then
      local deadline = math.min(os.time() + 10, started + 35)
      if os.time() < deadline then
        log("Steam PvP native awaiting facing")
        attacker.direction = chooseFacing(lease, name, deadline) or attacker.direction
      end
    end
    local entries = {}
    for id, new in pairs(after) do
      local old = before[id]
      entries[#entries + 1] = string.format("%s:%d:%d:%d:%d:%s:%s", id, old.hp, new.hp,
        old.tp, new.tp, new.cell, new.direction)
    end
    table.sort(entries)
    local report = attackFacing .. "@" .. table.concat(entries, ";")
    local melted, clearedSnow = {}, {}
    if terrain == "ice" then
      local x, y = target:match("^(%d+):(%d+)$")
      report = report .. (IsFreezing(tonumber(x), tonumber(y)) == true and "@ice" or "@dry")
    elseif terrain == "ice_area" or terrain == "ice_line" or terrain == "ice_wall" or fire then
      local cells = {}
      for _, cell in ipairs(terrainCells) do
        local x, y = cell[1], cell[2]
        if readTerrain(x, y) == true then
          cells[#cells + 1] = x .. ":" .. y
        end
      end
      report = report .. "@" .. (#cells > 0 and table.concat(cells, ";") or "dry")
    end
    for _, cell in ipairs(snowBefore) do
      local x, y = cell[1], cell[2]
      if IsFreezing(10000 + x, y) == false then
        if fire then
          if IsFreezing(20000 + x, y) == true then melted[#melted + 1] = x .. ":" .. y end
        else
          clearedSnow[#clearedSnow + 1] = x .. ":" .. y
        end
      end
    end
    if #melted > 0 then report = report .. "@" .. table.concat(melted, ";") end
    local wallSource = key == "BATTLE_ABILITY_ICE_WALL" and state.active or nil
    local decoySource = key == "BATTLE_ABILITY_DECOY" and state.active or nil
    local suffix = nativeReceiptSuffix(state, after, statuses, terrainCells, melted, clearedSnow, wallSource, decoySource, fieldCast)
    if not suffix then
      log("Steam PvP could not read native receipts after " .. key)
      send(lease, "native_abort")
      return
    end
    report = report .. suffix
    if itemBefore then
      local itemAfter = inventoryCount(itemTeam, item)
      if itemAfter ~= itemBefore - support.itemCount then
        log("Steam PvP inventory consume mismatch " .. item .. " before=" .. itemBefore .. " after=" .. tostring(itemAfter))
        send(lease, "native_abort")
        return
      end
      report = report .. "@I:" .. item .. ":" .. itemBefore .. ":" .. itemAfter
    end
    if fundsAfter then
      report = report .. "@G:" .. fundsOwner .. ":" .. fundsBefore .. ":" .. fundsAfter
    end
    if support.mimicCopy then
      report = report .. "@MC:" .. (copiedSkill and copiedSource .. ":" .. copiedSkill or "-")
    end
    local interrupted = delayed and (attacker.hp == 0 or IsStatusEffectTriggered(name, EStatusEffectCHARGE_TIME) == false)
    report = report .. chargeObservation.suffix(state, after, delayed and state.active, interrupted)
    local preview = nativeTurnPreviewReceipt(after, state.active)
    if preview then
      local previous = table.concat(lease.turns, ";", 2)
      if preview ~= (previous ~= "" and previous or "-") then report = report .. "@AT:" .. preview end
    end
    if not delayed and projectileReplay and projectileAssets[command.AttackParam] and projectileVariants[index] then
      report = report .. "@PJ:" .. index
    end
    if not delayed and nativeAttackClips and nativeAttackClips[command.AttackParam] then
      report = report .. "@AC:" .. command.AttackParam
    end
    local preTurnCharge = not delayed and samplePreTurnCharge(state, after)
    if preTurnCharge then report = report .. "@PC:" .. preTurnCharge end
    log("Steam PvP native result " .. report)
    if bulwarkTarget and after[bulwarkTarget].hp > 0 then
      nativeBulwarkReceipts[bulwarkTarget] = lease.revision + 1
    end
    local accepted, acknowledged = send(lease, "native_result", report)
    if accepted and acknowledged then
      traceAnimation("committed", "ack_rev=" .. acknowledged.revision
        .. " units=" .. table.concat(entries, ";"))
    end
    if not accepted then
      send(lease, "native_abort")
      message("PvP: native result was not accepted")
    elseif continues and not delayed then
      cancelSelection()
      ClearActiveUnitMoveableInfo()
      if support.continues and sys_info[SysInfo.BATTLE_ACTIVE_UNIT] == name then
        sys_info[SysInfo.MOVE_COMMAND_USED] = state.moved and 1 or 0
        sys_info[SysInfo.ATTACK_COMMAND_USED] = 0
        SetNoActionFlag(state.moved == true)
        SetUsedNotEndAction(name, true)
        ResetCurrentAttackCommand(name)
        AttachBattleCursorToActiveUnit()
      end
    end
  end

  local function remoteConfirmation()
    for _ = 1, 40 do
      local event = PeekMessage()
      if event then return event end
      Wait(0.05)
    end
  end

  local function confirmTrapDirection(direction)
    GhostTrap:Spawn()
    ChangeAttackTargetRotateTrapMode()
    WaitFrame(1)
    local result = CheckTrapOnMap("@D:C" .. direction)
    local event = remoteConfirmation()
    local actual = CheckTrapOnMap("@D:R")
    GhostTrap:Destroy()
    log("Steam PvP trap direction " .. direction .. " event=" .. tostring(event) .. " read=" .. tostring(actual))
    return result == tonumber(direction) and event == "UNIT_WORK_END" and actual == result
  end

  local function confirmSecondaryDestination(destination)
    local x, y = destination:match("^(%d+):(%d+)$")
    if not x then return false end
    ChangeAttackTargetMoveMode()
    MoveBattleCursor(tonumber(x), tonumber(y))
    Wait(0.1)
    if cellKey() ~= destination then return false end
    DecideAITarget()
    return remoteConfirmation() == "UNIT_WORK_END"
  end

  local function runRemoteAttack(state, name, fundsScope)
    local key, x, y, dx, dy = state.remote:match("^([A-Za-z0-9_]+)@(%d+):(%d+)@(%d+):(%d+)$")
    local trapDirection
    if not key then key, x, y, trapDirection = state.remote:match("^([A-Za-z0-9_]+)@(%d+):(%d+)@d([0-7])$") end
    if not key then key, x, y = state.remote:match("^([A-Za-z0-9_]+)@(%d+):(%d+)$") end
    local support = mimic.command(state, key)
    local function abort(reason)
      log("Steam PvP host remote target rejected " .. reason .. " order=" .. state.remote)
      cancelSelection()
      send(state, "native_reject")
    end
    if type(support) ~= "table" or not support.remote or type(support.parameter) ~= "string" then
      return abort("catalog")
    end
    if support.nativeMoveTarget and not state.optionalTargets then
      return abort("native landing confirmation requires optional targeting mode")
    end
    if (dx ~= nil) ~= (support.secondary == "move") or dx and not state.optionalTargets then
      return abort("secondary target does not match catalog")
    end
    if (trapDirection ~= nil) ~= (support.fieldTemplate == "BATTLE_TRAP_SPRING") then
      return abort("trap direction does not match catalog")
    end
    local category = support.stockItem and ATK_CAT_ITEM or (key == "basic" and ATK_CAT_WEAPON or ATK_CAT_ABILITY)
    local commandId = support.commandId
    if type(category) ~= "number" or type(commandId) ~= "string" or commandId == "" then
      return abort("weapon or ability command ID")
    end
    SetActionInputMode(INPUT_MODE_ON_STAGE)
    SetBattleCursorMoveLock(false)
    SetUsedNotEndAction(name, state.freeActionUsed == true)
    OnStartUnitAction()
    AttachBattleCursorToActiveUnit()
    SetCurrentAttackCommand(name, "UNIT_ATTACK", category, commandId, "")
    ChangeBattleUnitAttackMode(category, commandId)
    MoveBattleCursor(tonumber(x), tonumber(y))
    Wait(0.4)
    local target = x .. ":" .. y
    local cursor = cellKey()
    if cursor ~= target then return abort("primary cursor=" .. tostring(cursor)) end
    local result = DecideAITarget()
    if not state.optionalTargets and result ~= 0 then return abort("DecideAITarget") end
    local confirmed = remoteConfirmation()
    local reserved = coordinate(GetAttackTargetCoordinate())
    local primaryConfirmed = dx and confirmed == "OPTIONAL_EFFECT_ATTACKTARGET_MOVE"
      or trapDirection and confirmed == "OPTIONAL_EFFECT_ATTACKTARGET_ROTATE"
      or not dx and not trapDirection and (confirmed == "UNIT_WORK_END" or confirmed == "NO_OPTIONAL_EFFECT")
    if not primaryConfirmed or reserved ~= target then
      local activeName = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
      local targetName = GetActorNameOnMapGrid(tonumber(x), tonumber(y))
      local selected = GetCurrentAttackCommand()
      if type(GetTeamId) == "function" and targetName then
        log("Steam PvP remote target context active=" .. tostring(activeName) .. " expected=" .. name
          .. " target=" .. targetName .. " teams=" .. tostring(GetTeamId(name)) .. "," .. tostring(GetTeamId(targetName))
          .. " command=" .. tostring(selected and selected.InfoGopId)
          .. " parameter=" .. tostring(selected and selected.AttackParam) .. " decision=" .. tostring(result))
      end
      return abort(tostring(confirmed) .. " reserved=" .. tostring(reserved))
    end
    local decoySwap = support.fieldObject == "decoy_swap"
    if decoySwap and GetTeamId(name) == ETeamIdTEAM_B then
      -- Stock FOR_DECOY selection only accepts native TEAM_A.
      if not fieldObjects.decoyReplica.isSwapTarget(state.fieldObjects, state.active, target, ETeamIdTEAM_B) then
        return abort("the confirmed decoy does not match the native registry and owner")
      end
    elseif (support.swap or decoySwap) and IsAssignUnitSelectAbility(commandId) ~= true then
      return abort("the engine rejected the swap target")
    end
    if trapDirection then
      if not confirmTrapDirection(trapDirection) then return abort("trap direction confirmation") end
    elseif dx then
      local destination = dx .. ":" .. dy
      if not confirmSecondaryDestination(destination) then return abort("secondary confirmation " .. destination) end
      log("Steam PvP host original secondary confirmed " .. target .. " -> " .. destination)
    end
    local selected = GetCurrentAttackCommand()
    if not selected or selected.Category ~= category or selected.AttackParam ~= support.parameter then
      return abort("engine attack parameter mismatch " .. tostring(selected and selected.AttackParam))
    end
    if not support.mimicCopy then OnStartLastAction() end
    log("Steam PvP host remote confirmed " .. state.remote .. " rev=" .. state.revision)
    local continues = not state.moved or state.actionsLeft > 1 or support.continues
      or support.stockItem and not state.doubleItemPending
    executeNativeAttack(state, name, selected, key, target, continues, support, state, nil, true, fundsScope)
  end

  function mimic.syncGuest(state, name)
    if setup.seat ~= 2 then return true end
    local copy = (state.mimicCopies or {})[state.active]
    local installed = mimic.installed[state.active]
    if not copy then
      if installed then
        RemoveMimicAbility(name, mimic.copy)
        mimic.installed[state.active] = nil
      end
      return true
    end
    local marker = copy.source .. ":" .. copy.skill
    if installed == marker then return true end
    local source = state.units[copy.source]
    if not source or source.hp <= 0 then return false end
    local x, y = source.cell:match("^(%d+):(%d+)$")
    SetActionInputMode(INPUT_MODE_ON_STAGE)
    SetBattleCursorMoveLock(false)
    OnStartUnitAction()
    AttachBattleCursorToActiveUnit()
    SetCurrentAttackCommand(name, "UNIT_ATTACK", ATK_CAT_ABILITY, mimic.copy, "")
    ChangeBattleUnitAttackMode(ATK_CAT_ABILITY, mimic.copy)
    MoveBattleCursor(tonumber(x), tonumber(y))
    Wait(0.4)
    DecideAITarget()
    local outcome = remoteConfirmation()
    local reserved = coordinate(GetAttackTargetCoordinate())
    local command = GetCurrentAttackCommand()
    local matched = (outcome == "UNIT_WORK_END" or outcome == "NO_OPTIONAL_EFFECT")
      and reserved == source.cell and command and command.InfoGopId == mimic.copy and IsAssignUnitSelect("FOR_ALL")
    local success
    if matched then
      -- The room has already accepted the copy. Only the local menu may retry.
      for _ = 1, 8 do
        success = mimic.register(name, steamActors[copy.source].name, copy.skill)
        if success ~= false then break end
      end
    end
    cancelSelection()
    ResetCurrentAttackCommand(name)
    OnActionEndRemainingMoveAction()
    log("Steam PvP copied command mirror " .. marker .. " applied=" .. tostring(success) .. " rev=" .. state.revision)
    if success then mimic.installed[state.active] = marker end
    return success
  end

  local function confirmedMoveCast(state, skill, target, destination)
    return "move_cast", state.previewCell .. "@" .. skill .. "@" .. target .. (destination and "@" .. destination or "")
  end

  local function selectNativeCommand(state, name, fundsScope)
    SetUsedNotEndAction(name, state.freeActionUsed == true)
    BattleActionPanelReset(name)
    if state.inventory then
      local _, tp = nativeStats(name)
      for item, expected in pairs(state.inventory[setup.seat]) do
        log("Steam PvP item command menu actor=" .. state.active .. " rev=" .. state.revision
          .. " tp=" .. tostring(tp) .. " " .. item .. "=" .. tostring(inventoryCount(0, item))
          .. " expected=" .. expected)
      end
    end
    if state.iceTest and type(IsAcquiredAbility) == "function" then
      local skill = name == "UNIT_MASTER_CH_P018" and "BATTLE_ABILITY_FIRE_MAGIC_P018"
        or name == "UNIT_MASTER_CH_P004" and "BATTLE_ABILITY_FIRE_MAGIC"
      if skill then
        local ok, acquired = pcall(IsAcquiredAbility, name, skill)
        log("Steam PvP command acquired actor=" .. state.active .. " rev=" .. state.revision
          .. " skill=" .. skill .. " query=" .. tostring(ok) .. " acquired=" .. tostring(acquired))
      end
    end
    local result
    if not state.doubleItemPending then result = OpenBattleCommandMenu(false) end
    local chosen = result == "UNIT_ATTACK" and TSModPvpSelectedAttack()
    local doubleItem = state.doubleItemPending or (chosen and chosen.InfoGopId == "BATTLE_ABILITY_DOUBLE_ITEM")
    if doubleItem then
      if not state.doubleItemPending and ((state.statuses or {})[state.active] or {}).E then
        message("PvP: abilities are unavailable while silenced")
        return nil
      end
      local skills = steamActors[state.active].nativeSkills
      local _, tp = nativeStats(name)
      local canSelect = false
      for item, count in pairs(state.inventory and state.inventory[setup.seat] or {}) do
        local itemSupport = skills[item]
        if count > 0 and itemSupport and itemSupport.stockItem and (state.doubleItemPending or tp >= itemSupport.doubleTP) then
          canSelect = true
          break
        end
      end
      if not canSelect then
        if state.doubleItemPending then return "end_double_item" end
        return nil
      end
      OnStartControlBattleCursor()
      SetBattleCursorVisibility(true)
      SetDoubleItemCommandMenu(state.doubleItemPending and 1 or 0)
      SetCommonButtonGuideId(state.doubleItemPending and "COMMON_BTNGUIDE_BATTLE_ITEM_2"
        or "COMMON_BTNGUIDE_BATTLE_ITEM_1")
      openBattleMenus()
      result = TSModPvpOpenDoubleItemMenu()
      EndDoubleItemCommandMenu()
      if result == "MENU_CANCEL" then
        cancelSelection()
        if state.doubleItemPending and OutputCommandEnd() == 0 then return "end_double_item" end
        return nil
      end
    end
    local endsTurn = result == "UNIT_STANDBY" or result == "UNIT_END"
    if result ~= "UNIT_ATTACK" then
      EndBattleSimulation()
      ResetCurrentAttackCommand(name)
      if not endsTurn then ClearCellInfo() end
    end
    if state.iceTest then
      local _, tp = nativeStats(name)
      log("Steam PvP command menu actor=" .. state.active .. " rev=" .. state.revision
        .. " tp=" .. tostring(tp) .. " result=" .. tostring(result))
    end
    if result == "MENU_CANCEL" and state.previewCell then return "cancel_move_preview" end
    if result == "MENU_CANCEL" and state.undoMove then
      OnCancelClick()
      log("Steam PvP undo move " .. state.active)
      return "undo_move"
    end
    if endsTurn then return standby(state, name) end
    if result ~= "UNIT_ATTACK" then return nil end
    local command = TSModPvpSelectedAttack()
    if not command or (command.Category == ATK_CAT_ITEM) ~= (doubleItem == true) then return nil end
    if doubleItem then
      local item = steamActors[state.active].nativeSkills[command.InfoGopId]
      if type(item) ~= "table" or not item.stockItem then return nil end
    end
    local isSkill = command.Category == ATK_CAT_ABILITY
    local key = (isSkill or doubleItem) and command.InfoGopId or "basic"
    local statuses = state.statuses and state.statuses[state.active]
    if isSkill and statuses and statuses.E then
      message("PvP: abilities are unavailable while silenced")
      return
    end
    local support = mimic.command(state, key)
    if state.iceTest then
      log("Steam PvP command selected " .. tostring(key) .. " attack=" .. tostring(command.AttackParam))
    end
    if setup.nativeAttack and (not support or type(support) == "string") then
      log("Steam PvP skill blocked " .. tostring(key) .. " attack=" .. tostring(command.AttackParam)
        .. " reasons=" .. (support or "not_in_catalog"))
      message("PvP: this skill needs battle state that is not synchronized yet")
      return
    end
    if type(support) == "table" and (support.fundsCost or 0) > 0 then
      if not fundsScope or not state.battleFunds or state.battleFunds[setup.seat] < support.fundsCost then
        message("PvP: this skill needs sufficient synchronized battle funds")
        return
      end
    end
    if type(support) == "table" and support.item and support.item ~= "" then
      local count = state.inventory and state.inventory[setup.seat][support.item]
      if not count or count < support.itemCount then
        message("PvP: this skill needs sufficient synchronized battle inventory")
        return
      end
    end
    if type(support) == "table" and support.terrain == "ice_wall" and (not state.fieldObjects or not state.terrainBridge) then
      message("PvP: ice walls need field object and terrain synchronization")
      return
    end
    if state.hostActions and setup.seat == 2 and (type(support) ~= "table" or not support.remote) then
      message("PvP: this command is not available for host execution yet")
      return
    end
    if type(support) == "table" and support.secondary == "move" and not state.optionalTargets then
      message("PvP: this command needs the optional targeting test mode")
      return
    end
    if type(support) == "table" and support.nativeMoveTarget and state.hostActions and setup.seat == 2
        and not state.optionalTargets then
      message("PvP: this command needs the optional targeting test mode")
      return
    end
    if type(support) == "table" and support.fieldObject and (not state.hostActions or not state.fieldObjects
        or support.fieldTemplate and not fieldObjectAdapters()[support.fieldObject]) then
      message("PvP: this field skill needs the native field bridge")
      return
    end
    if type(support) == "table" and support.swap and not state.hostActions then
      message("PvP: this command needs host-owned execution")
      return
    end
    if type(support) == "table" and ((support.cyclone and not state.hostActions)
        or (support.catapult and not (state.hostActions and state.statusBridge and state.buffRead))) then
      message("PvP: this command needs host-owned execution and its effect bridges")
      return
    end
    if type(support) == "table" and support.rewind and not (state.hostActions and state.statusBridge and state.buffRead) then
      message("PvP: rewind needs the exact status and buff bridges")
      return
    end
    if type(support) == "table" and support.wind and not state.windSync then
      message("PvP: this command needs native wind synchronization")
      return
    end
    if type(support) == "table" and support.rain and not state.rainSync then
      message("PvP: this command needs native rain and terrain synchronization")
      return
    end
    if type(support) == "table" and support.delaysTurn and not state.hostActions then
      message("PvP: this command needs host-owned turn order")
      return
    end
    if type(support) == "table" and support.delayed and not (state.hostActions and state.iceTest) then
      message("PvP: charged skills need host settlement and the effects test mode")
      return
    end
    if type(support) == "table" and support.overheal and not state.overhealBridge then
      message("PvP: overheal needs the isolated test bridge")
      return
    end
    if type(support) == "table" and support.status and support.status ~= "" and not state.statusBridge then
      message("PvP: this status needs the isolated test bridge")
      return
    end
    if type(support) == "table" and support.bulwark
        and (not state.iceTest or type(AddBuffDebuffToUnit) ~= "function") then
      message("PvP: Bulwark needs the effects test mode")
      return
    end
    if type(support) == "table" and support.buffSync and not state.buffRead then
      message("PvP: this buff needs the isolated buff bridge")
      return
    end
    local freeAction = type(support) == "table" and support.continues
    if setup.nativeAttack and (state.actionsLeft == 0 or freeAction and state.freeActionUsed) then
      message("PvP: this action has already been used this turn")
      return
    end
    PadClear()
    ChangeBattleUnitAttackMode(command.Category, command.InfoGopId)
    SetCommonButtonGuideId("COMMON_BTNGUIDE_BATTLE_TARGET")
    openBattleMenus()
    local outcome, selectedCell = awaitInput(state, nil, true)
    if state.iceTest and type(support) == "table" and support.terrain ~= "" then
      log("Steam PvP terrain selection " .. tostring(key) .. " result=" .. tostring(outcome))
    end
    if outcome == "PVP_MENU" then
      cancelSelection()
      return pauseOrder(state)
    end
    if outcome ~= "NO_OPTIONAL_EFFECT" and outcome ~= "OPTIONAL_EFFECT_ATTACKTARGET_ROTATE"
        and outcome ~= "OPTIONAL_EFFECT_ATTACKTARGET_MOVE" then
      cancelSelection()
      return nil
    end
    local cursor = cellKey()
    local reserved = coordinate(GetAttackTargetCoordinate())
    local target = selectedCell or cursor or reserved
    if setup.nativeAttack then
      if state.iceTest or not selectedCell or selectedCell ~= reserved then
        log("Steam PvP native target " .. key .. " actor=" .. state.active .. " rev=" .. state.revision
          .. " selected=" .. tostring(selectedCell) .. " cursor=" .. tostring(cursor)
          .. " reserved=" .. tostring(reserved))
      end
      if not selectedCell or selectedCell ~= reserved then
        cancelSelection()
        message("PvP: native target differs from the selected tile")
        return
      end
    end
    if type(support) == "table" and (support.swap or support.fieldObject == "decoy_swap")
        and IsAssignUnitSelectAbility(command.InfoGopId) ~= true then
      cancelSelection()
      return
    end
    if setup.nativeAttack then
      local confirmed = outcome == "NO_OPTIONAL_EFFECT"
      local destination
      if not confirmed then
        if outcome == "OPTIONAL_EFFECT_ATTACKTARGET_MOVE" then
          ChangeAttackTargetMoveMode()
          SetCommonButtonGuideId("COMMON_BTNGUIDE_BATTLE_LOCATION")
        elseif support.fieldTemplate == "BATTLE_TRAP_SPRING" then
          GhostTrap:Spawn()
          ChangeAttackTargetRotateTrapMode()
          SetCommonButtonGuideId("COMMON_BTNGUIDE_BATTLE_DIRECTION")
        else
          ChangeAttackTargetRotateMode()
          SetCommonButtonGuideId("COMMON_BTNGUIDE_BATTLE_DIRECTION")
        end
        openBattleMenus()
        local extra, selectedDestination = awaitInput(state, nil, true)
        if support.fieldTemplate == "BATTLE_TRAP_SPRING" then
          local direction = extra == "UNIT_WORK_END" and CheckTrapOnMap("@D:R")
          GhostTrap:Destroy()
          if type(direction) == "number" and direction >= 0 and direction <= 7 then destination = "d" .. direction end
        end
        log("Steam PvP skill selector " .. key .. " " .. outcome .. " -> " .. tostring(extra))
        confirmed = extra == "UNIT_WORK_END"
        if not confirmed then
          cancelSelection()
          if extra == "PVP_MENU" then return pauseOrder(state) end
          return
        end
        if state.optionalTargets and type(support) == "table" and support.secondary == "move"
            and outcome == "OPTIONAL_EFFECT_ATTACKTARGET_MOVE" then
          destination = selectedDestination
        end
      end
      if type(support) == "table" and support.secondary == "move" and not destination then
        cancelSelection()
        message("PvP: the game did not confirm a second destination")
        return
      end
      if support.fieldTemplate == "BATTLE_TRAP_SPRING" and not destination then
        cancelSelection()
        message("PvP: the game did not confirm a trap direction")
        return
      end
      if state.previewCell then
        if outcome == "NO_OPTIONAL_EFFECT" or destination then
          return confirmedMoveCast(state, key, reserved, destination)
        end
        return
      end
      if state.hostActions and setup.seat == 2 then
        cancelSelection()
        if not restoreBattleFunds(fundsScope) then return end
        local order = key .. "@" .. reserved .. (destination and "@" .. destination or "")
        if outcome ~= "NO_OPTIONAL_EFFECT" and not destination or not submitOrder(state, "native_begin", order) then
          message("PvP: host did not accept the skill order")
        end
        return
      end
      local continues = not state.moved or state.actionsLeft > 1 or freeAction
        or support.stockItem and not state.doubleItemPending
      executeNativeAttack(state, name, command, key, reserved, continues, support, nil, destination, nil, fundsScope)
      return
    end
    cancelSelection()
    if target and type(key) == "string" and key:match("^[%w_]+$") then
      log("Steam PvP target " .. key .. " cursor=" .. tostring(cursor) .. " engine=" .. tostring(reserved))
      return "cast", key .. "@" .. target
    end

  end

  local function compareMoveRange(state)
    local origin = state.units[state.active].cell
    local originX, originY = origin:match("^(%d+):(%d+)$")
    if not IsFreezing(91000 + tonumber(originX), tonumber(originY)) then
      log("Steam PvP native move range unavailable seat=" .. setup.seat .. " actor=" .. state.active
        .. " rev=" .. state.revision .. " origin=" .. origin)
      return
    end
    local occupied, room = {}, {}
    for _, unit in pairs(state.units) do
      if unit.hp > 0 then occupied[unit.cell] = true end
    end
    for _, cell in ipairs(state.reach) do room[cell] = true end
    local nativeOnly, roomOnly, count = {}, {}, 0
    for cell in pairs(setup.map.battlefield) do
      if not occupied[cell] then
        local x, y = cell:match("^(%d+):(%d+)$")
        local movable = IsFreezing(91000 + tonumber(x), tonumber(y))
        if movable then count = count + 1 end
        if movable and not room[cell] then nativeOnly[#nativeOnly + 1] = cell end
        if not movable and room[cell] then roomOnly[#roomOnly + 1] = cell end
      end
    end
    table.sort(nativeOnly)
    table.sort(roomOnly)
    log("Steam PvP native move range seat=" .. setup.seat .. " actor=" .. state.active .. " rev=" .. state.revision
      .. " native=" .. count .. " room=" .. #state.reach
      .. " nativeOnly=" .. table.concat(nativeOnly, ",") .. " roomOnly=" .. table.concat(roomOnly, ","))
  end

  local function withMovePreview(state, name, cell, choose)
    if cellKey() ~= cell then return end
    local origin = state.units[state.active].cell
    GhostPlayer:Init()
    GhostPlayer:Spwan()
    local action, target
    if coordinate(GetActorMapGridLocation(name)) == cell then
      state.previewCell = cell
      sys_info[SysInfo.MOVE_COMMAND_USED] = 1
      log("Steam PvP move preview actor=" .. state.active .. " origin=" .. origin .. " cell=" .. cell)
      action, target = choose()
    end
    GhostPlayer:Destroy()
    state.previewCell = nil
    sys_info[SysInfo.MOVE_COMMAND_USED] = 0
    cancelSelection()
    local restored = coordinate(GetActorMapGridLocation(name))
    log("Steam PvP move preview closed actor=" .. state.active .. " cell=" .. tostring(restored)
      .. " order=" .. tostring(action))
    if restored ~= origin then
      TSModTitlePvPFinish("Steam PvP: could not restore the movement preview")
      return
    end
    AttachBattleCursorToActiveUnit()
    local current = snapshot()
    if not current or current.revision ~= state.revision then return end
    if action == "wait" then return "move_wait", cell .. "@" .. target end
    if action ~= "cancel_move_preview" then return action, target end
  end

  local function order(state, name)
    if state.doubleItemPending then
      return selectNativeCommand(state, name)
    end
    local balance
    if state.battleFunds then
      local skills = steamActors[state.active].nativeSkills or {}
      for _, skill in pairs(skills) do
        if type(skill) == "table" and (skill.fundsCost or 0) > 0 then
          balance = state.battleFunds[setup.seat]
          break
        end
      end
    end
    SetBattleCursorMoveLock(true)
    resumeSelectionCamera()
    ClearCellInfo()
    AttachBattleCursorToActiveUnit()
    AttachActiveUnitPanel(name)
    SetSysGlobal(SysGlobal.BATTLE_UI_CAN_OPEN_UI_PLAYER, 1)
    if state.moved then
      SetBattleCursorMoveLock(false)
      SetBattleCursorVisibility(true)
      SetActionInputMode(INPUT_MODE_GAME_PLAY)
      if state.actionsLeft == 0 then return standby(state, name) end
      return withBattleFunds(selectNativeCommand, state, name, balance)
    end
    if state.hostActions then sys_info[SysInfo.MOVE_COMMAND_USED] = 0 end
    ClearActiveUnitMoveableInfo()
    UpdateMoveCellInfo()
    ChangeBattleUnitMoveMode()
    local observeMove = type(IsFreezing) == "function" and IsFreezing(90000, 0)
      and setup.map.level == "sq01_battle_01"
    if observeMove or refreshWallMoveRange then
      _retry(SYS_WaitRefreshDangerArea)
      local current = snapshot()
      if not current or current.revision ~= state.revision then return end
      refreshWallMoveRange = false
      if next(releasedWallCells) then
        local reachable = {}
        for _, cell in ipairs(state.reach) do reachable[cell] = true end
        for cell in pairs(releasedWallCells) do
          local x, y = cell:match("^(%d+):(%d+)$")
          local occupant = GetActorNameOnMapGrid(tonumber(x), tonumber(y))
          log("Steam PvP released wall cell " .. cell .. " actor=" .. state.active .. " rev=" .. state.revision
            .. " roomReachable=" .. tostring(reachable[cell] == true) .. " occupant=" .. tostring(occupant))
        end
        releasedWallCells = {}
      end
      if observeMove then compareMoveRange(state) end
    end
    SetBattleCursorMoveLock(false)
    SetBattleCursorVisibility(true)
    OnStartControlBattleCursor()
    SetCommonButtonGuideId(state.actionsLeft == 0 and "COMMON_BTNGUIDE_BATTLE_MOVE_AFTER_ACTION"
      or "COMMON_BTNGUIDE_BATTLE_MOVE")
    openBattleMenus()
    SetActionInputMode(INPUT_MODE_GAME_PLAY)
    local event = awaitInput(state, nil, false, observeMove)
    while event == "SELECT_FRIEND_COORDINATE" or event == "SELECT_ENEMY_COORDINATE" do
      OnCancelClick()
      RefreshBattleStatusTargetInfo()
      event = awaitInput(state, nil, false, observeMove)
    end
    if event == "PVP_MENU" then return pauseOrder(state) end
    if event == "UNIT_STANDBY" then return standby(state, name) end
    if event == "SELECT_SELF_COORDINATE" then
      if state.actionsLeft == 0 then return standby(state, name) end
      return withBattleFunds(selectNativeCommand, state, name, balance)
    end
    if event == "MENU_UNIT_DETAIL" then
      local cell = cellKey()
      for id, unit in pairs(state.units) do
        if unit.hp > 0 and unit.cell == cell then
          inspectUnit(state, steamActors[id])
          break
        end
      end
      cancelSelection()
      return
    end
    if event == "SELECT_FREE_COORDINATE" or event == "UNIT_DECIDEMOVE_AND_STANDBY" then
      local standBy = event == "UNIT_DECIDEMOVE_AND_STANDBY"
      if observeMove then
        local pos = GetBattleCursorMapCoordinate()
        if pos and type(pos.Z) == "number" and pos.X >= 0 and pos.X <= 255 and pos.Y >= 0 and pos.Y <= 255 then
          log(string.format("Steam PvP native MOVABLE actor=%s event=%s cursor=%d:%d:%d flag=%s",
            state.active, event, pos.X, pos.Y, pos.Z, tostring(IsFreezing(91000 + pos.X, 256 * pos.Z + pos.Y))))
        end
      end
      local cursor = cellKey()
      local reserved = standBy and coordinate(GetReservedMoveTargetCoordinate()) or nil
      local cell = reserved or cursor
      if cell and state.hostActions then
        return withMovePreview(state, name, cell, function()
          if standBy or state.actionsLeft == 0 then return standby(state, name) end
          repeat
            local action, target = withBattleFunds(selectNativeCommand, state, name, balance)
            if action then return action, target end
            Wait(0.1)
            local current = snapshot()
            if not current or current.revision ~= state.revision then return end
          until g_GameEnd ~= 0
        end)
      end
      cancelSelection()
      if not cell then return end
      if not state.hostActions then
        for id, unit in pairs(state.units) do
          if id ~= state.active and unit.hp > 0 and unit.cell == cell then return end
        end
        if not string.find(";" .. table.concat(state.reach, ";") .. ";", ";" .. cell .. ";", 1, true) then return end
      end
      log("Steam PvP move " .. cell .. (standBy and " + standby" or ""))
      if standBy then
        local facing = chooseFacing(state, name)
        if facing then return "move_wait", cell .. "@" .. facing end
        return
      end
      return "move", cell
    end
  end

  local function probeBattleInventory()
    if GetStatusEffectCount("@I:") ~= -1 then
      log("Steam PvP inventory probe unavailable")
      return false
    end
    local item = "ITEM_BATTLE_HEAL_HP_REGULAR"
    local function read(team)
      return GetStatusEffectCount("@IR" .. team .. ":" .. item)
    end
    local function write(team, count)
      return GetStatusEffectCount(string.format("@IW%d%02d:%s", team, count, item))
    end
    local first, second = read(0), read(1)
    if type(first) ~= "number" or first < 0 or first > 99
        or type(second) ~= "number" or second < 0 or second > 99 then
      log("Steam PvP inventory probe invalid baseline " .. tostring(first) .. "/" .. tostring(second))
      return false
    end
    local teamA = first == 1 and 2 or 1
    local teamB = second == 10 and 11 or 10
    local appliedA, appliedB = write(0, teamA), write(1, teamB)
    local repeated = write(0, teamA)
    local readA, readB = read(0), read(1)
    local resetA, resetB = write(0, first), write(1, second)
    local restoredA, restoredB = read(0), read(1)
    local passed = appliedA == teamA and appliedB == teamB and repeated == teamA
      and readA == teamA and readB == teamB and resetA == first and resetB == second
      and restoredA == first and restoredB == second
    log("Steam PvP inventory probe seat=" .. setup.seat .. " baseline=" .. first .. "/" .. second
      .. " writes=" .. tostring(appliedA) .. "/" .. tostring(appliedB) .. " repeat=" .. tostring(repeated)
      .. " read=" .. tostring(readA) .. "/" .. tostring(readB) .. " reset=" .. tostring(resetA) .. "/" .. tostring(resetB)
      .. " restored=" .. tostring(restoredA) .. "/" .. tostring(restoredB) .. " passed=" .. tostring(passed))
    return passed
  end

  local loggedBurnableTerrain = false
  local checkedInventory = false
  steamProbeApi = {order = order, submitOrder = submitOrder, execute = executeNativeAttack,
    withMovePreview = withMovePreview, confirmedMoveCast = confirmedMoveCast,
    confirmTrapDirection = confirmTrapDirection,
    confirmSecondaryDestination = confirmSecondaryDestination,
    support = mimic.command, actors = steamActors, cellKey = cellKey, coordinate = coordinate, directionName = directionName}
  function OnActiveUnitPlayer()
    local nativeActor = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
    clearPlayerTurn(nativeActor)
    if nativeActor and nativeActor ~= "" then
      TSModPvpInitializePlayerCommand(nativeActor)
      RefreshBattleStatusTargetInfo()
    end
    spectator = false
    SetSysGlobal(SysGlobal.BATTLE_UI_CAN_OPEN_UI_TURN_COUNT, 1)
    openBattleMenus()
    local started = os.time()
    local lastState = started
    local inventoryDeadline = nil
    local prepared, skipped = false, false
    local lobbyReadySent = false
    while g_GameEnd == 0 do
      local state = snapshot()
      if setup.seat == 2 and state then
        if guestHandoff.latestRevision and state.revision < guestHandoff.latestRevision then
          state = nil
        else
          guestHandoff.latestRevision = state.revision
        end
      end
      if state then
        lastState = os.time()
        if inventoryProbe and not checkedInventory then
          checkedInventory = true
          if not probeBattleInventory() then
            TSModTitlePvPFinish("Steam PvP: isolated battle inventory probe failed")
            break
          end
        end
        if state.iceTest and not loggedBurnableTerrain and type(IsBurnable) == "function" then
          loggedBurnableTerrain = true
          if Flag and Flag.IN_BATTLE_PREPARATION ~= nil then
            log("Steam PvP battle preparation flag " .. tostring(GetFlag(Flag.IN_BATTLE_PREPARATION)))
          end
          local burnable, snow = {}, {}
          local readSnow = state.terrainBridge and type(IsFreezing) == "function" and IsFreezing(40000, 0) == true
          for cell in pairs(setup.map.battlefield) do
            local x, y = cell:match("^(%d+):(%d+)$")
            if x and IsBurnable(tonumber(x), tonumber(y)) == true then
              burnable[#burnable + 1] = cell
            end
            if x and readSnow and IsFreezing(10000 + tonumber(x), tonumber(y)) == true then
              snow[#snow + 1] = cell
            end
          end
          table.sort(burnable)
          log("Steam PvP burnable terrain " .. (#burnable > 0 and table.concat(burnable, ";") or "none"))
          if readSnow then
            table.sort(snow)
            log("Steam PvP snow cover " .. (#snow > 0 and table.concat(snow, ";") or "none"))
          end
        end
        started = os.time()
        if setup.seat == 1 then nativeTurnBar = state.engineOrder end
        local ownSeat = tonumber(state.active:sub(1, 1)) == setup.seat
        local hostBusy = setup.seat == 1 and (state.schedule ~= nil or state.remote ~= nil)
        local pending = waitingForGuestOrder(state)
        local ready = state.ready:find(tostring(setup.seat), 1, true)
        -- Inventory initialization only has a deadline once both sides are ready.
        -- Waiting alone (or while the other side is still in the menu) must not time out.
        local bothReady = state.ready:find("1", 1, true) and state.ready:find("2", 1, true)
        if state.inventory and state.active == "0-0" and bothReady and not inventoryDeadline then
          inventoryDeadline = os.time() + 8
        end
        local waiting = state.winner == 0 and not hostBusy and (pending
          or state.active ~= "0-0" and (not ownSeat or state.schedule ~= nil or state.remote ~= nil)
          or state.active == "0-0" and (lobbyReadySent or ready ~= nil))
        local browseEvent
        if hostBusy or state.winner ~= 0 then
          setSpectator(false)
        elseif spectator then
          SetActionInputMode(INPUT_MODE_NO_INPUT)
          SetBattleCursorMoveLock(true)
          browseEvent = takeSpectatorEvent()
        end
        local takingHandoff = state.hostActions and setup.seat == 1 and state.schedule ~= nil
          and (state.schedule == -1 or engineAdvancedRevision == state.revision)
        -- Local turn advancement can expire Cover independently of the host.
        -- Restore the pair after the guest scheduler reaches the authoritative actor.
        local advancingGuestScheduler = setup.seat == 2 and ownSeat and state.schedule == nil
          and not state.remote and nativeActor ~= steamActors[state.active].name
        local aligned = takingHandoff or render(state, advancingGuestScheduler)
        if state.inventory and state.active == "0-0" and not aligned and inventoryDeadline
            and os.time() >= inventoryDeadline then
          TSModTitlePvPFinish("Steam PvP: initial battle synchronization timed out")
          break
        end
        if aligned and spectator and not waiting and state.winner == 0 then
          -- Cancelling the spectator's native selection can restore its reserved position.
          setSpectator(false)
          aligned = render(state, advancingGuestScheduler)
        end
        if setup.seat == 2 and ownSeat and aligned and not pending and not state.remote
            and nativeActor == steamActors[state.active].name and (state.mimicCopies or {})[state.active]
            and not mimic.syncGuest(state, nativeActor) then
          TSModTitlePvPFinish("Steam PvP: the copied command could not be mirrored")
          break
        end
        local syncing = not hostBusy and state.active ~= "0-0" and not aligned and state.winner == 0
        if state.winner == 0 and (advancingGuestScheduler or setup.seat == 2 and syncing) then
          local phase = syncing and "readback" or "scheduler"
          if not guestHandoff.started then
            guestHandoff.started, guestHandoff.revision = os.time(), state.revision
            log("Steam PvP guest recovery started rev=" .. state.revision .. " phase=" .. phase)
          elseif os.difftime(os.time(), guestHandoff.started) >= 30 then
            log("Steam PvP guest handoff timed out rev=" .. state.revision .. " from=" .. guestHandoff.revision
              .. " active=" .. state.active .. " local=" .. tostring(nativeActor) .. " phase=" .. phase)
            setSpectator(false)
            TSModTitlePvPFinish("Steam PvP: guest handoff synchronization timed out")
            break
          end
        elseif guestHandoff.started then
          if state.winner == 0 then
            log("Steam PvP guest recovery completed rev=" .. state.revision .. " from=" .. guestHandoff.revision)
          end
          guestHandoff.started, guestHandoff.revision = nil, nil
        end
        local preTurnAligned = syncGuestPreTurnCharge(state, nativeActor, aligned and not pending)
        refreshGuestNativeBar(state, nativeActor, aligned and not pending)
        if aligned and not takingHandoff then replayVisuals(state) end
        if state.winner ~= 0 then
          TSModTitlePvPFinish(state.winner == 3 and "Steam PvP: Draw"
            or state.winner == setup.seat and "Steam PvP: Victory" or "Steam PvP: Defeat")
          break
        end
        if pending and state.ack < guestOrder.sequence and os.time() >= guestOrder.deadline then
          setSpectator(false)
          TSModTitlePvPFinish("Steam PvP: command acknowledgement timed out")
          break
        end
        if preTurnAligned and state.schedule and state.schedule >= 0 then
          local latest = snapshot()
          if latest and latest.revision == state.revision then
            -- Clear the anchor before the scheduler can call back with the same actor.
            guestHandoff.ctTurn = nil
            clearPlayerTurn(nativeActor)
            UpdateChargeTime(nativeActor, state.schedule)
            CheckNextActiveUnit(0.2)
            return
          end
        end
        setSpectator(waiting or syncing)
        focusTurn(state, aligned and not pending)
        if state.active == "0-0" and not ready and not pending and aligned and not spectator then
          SetActionInputMode(INPUT_MODE_GAME_UI)
          if DoMessageDialogChoice("Steam PvP: Player " .. setup.seat, "Ready", "Exit") ~= 0 then
            TSModTitlePvPFinish("Steam PvP: Left the lobby")
            break
          end
          lobbyReadySent = submitOrder(state, "ready")
        elseif spectator then
          if not lastAnnouncement then
            lastAnnouncement = true
            log((pending or syncing) and "Steam PvP: waiting for synchronization" or "Steam PvP: waiting for other player")
          end
          spectateStep(state, pending or syncing or state.active == "0-0"
            or state.schedule ~= nil or state.remote ~= nil, browseEvent)
        elseif state.schedule ~= nil then
          if setup.seat == 1 then
            if state.schedule == -1 or engineAdvancedRevision == state.revision then
              for key, actor in pairs(steamActors) do
                if actor.name == nativeActor and state.units[key].hp > 0 then
                  local payload
                  if takingHandoff then
                    if not prepared then
                      prepared = true
                      skipped = prepareNativeTurn(actor)
                    end
                    local report, terminal = reportEngineHandoff(state, key)
                    if report and terminal then
                      payload = "0-0" .. report:sub(#key + 1)
                    elseif report and skipped then
                      clearPlayerTurn(nativeActor)
                      OnEndActiveUnitTurn()
                      reportTerminalHandoff(state)
                      return
                    else
                      payload = report
                    end
                  end
                  log("Steam PvP engine selected " .. key .. " rev=" .. state.revision)
                  if payload then
                    log("Steam PvP engine handoff " .. payload)
                    send(state, "engine_next", payload)
                  elseif not takingHandoff then
                    send(state, "engine_next", key)
                  end
                  break
                end
              end
            elseif steamActors[state.active].name == nativeActor then
              engineAdvancedRevision = state.revision
              log("Steam PvP engine advance " .. state.active .. " behaviour=" .. state.schedule)
              finishHostTurn(state, nativeActor)
              return
            end
          end
        elseif state.remote then
          if setup.seat == 1 and executedRemoteRevision ~= state.revision then
            if nativeActor == steamActors[state.active].name then
              executedRemoteRevision = state.revision
              local key = state.remote:match("^([A-Za-z0-9_]+)@")
              local support = mimic.command(state, key)
              local owner = tonumber(state.active:sub(1, 1))
              local balance = state.battleFunds and type(support) == "table" and (support.fundsCost or 0) > 0
                and state.battleFunds[owner] or nil
              if key == "field_move" then
                settleRemoteMove(state)
              else
                withBattleFunds(runRemoteAttack, state, nativeActor, balance)
              end
            else
              log("Steam PvP host remote active actor mismatch")
              send(state, "native_reject")
            end
          end
        elseif tonumber(state.active:sub(1, 1)) == setup.seat and aligned then
          lastAnnouncement = false
          local name = steamActors[state.active].name
          if nativeActor ~= name then
            guestHandoff.ctTurn = nil
            -- Keep the stock clock and next-unit selection without running the
            -- stock turn-end callbacks (auto-attacks, experience, battle end).
            log("Steam PvP scheduler rev=" .. state.revision .. " current=" .. tostring(nativeActor)
              .. " expected=" .. name)
            clearPlayerTurn(nativeActor)
            UpdateChargeTime(nativeActor, GetCurrentActionBehaviour())
            CheckNextActiveUnit(0.2)
            return
          end
          if not mimic.syncGuest(state, name) then
            TSModTitlePvPFinish("Steam PvP: the copied command could not be mirrored")
            break
          end
          local action, target
          if steamProbeOrder then
            action, target = steamProbeOrder(state, name, steamProbeApi)
          else
            action, target = order(state, name)
          end
          if action and not submitOrder(state, action, target) then message("Order rejected or turn expired") end
        elseif not lastAnnouncement then
          lastAnnouncement = true
          log("Steam PvP: waiting for other player")
        end
      else
        setSpectator(true)
        spectateStep(nil, true, takeSpectatorEvent())
        if os.difftime(os.time(), lastState) > 20 then
          setSpectator(false)
          TSModTitlePvPFinish("Steam PvP: bridge disconnected")
          break
        end
      end
      if not spectator then
        SetBattleCursorVisibility(false)
        SetActionInputMode(INPUT_MODE_NO_INPUT)
      end
      Wait(0.1)
    end
    while true do Wait(5) end
  end
end
