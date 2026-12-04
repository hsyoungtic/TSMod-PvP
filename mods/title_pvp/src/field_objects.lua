-- Adapter operations use stable room IDs and must be safe to retry.
-- read() returns a complete table keyed by ID, or nil while native readback is unavailable.
local fieldObjects = {}
do
  local maxObjects = 32
  local function row(id, object)
    return string.format("%s:%s:%s:%s:%s:%d:%d:%d", id, object.kind, object.template,
      object.source, object.cell, object.facing, object.hp, object.turns)
      .. (object.endpoint and ":" .. object.endpoint or "")
      .. (object.turretYaw and ":y" .. object.turretYaw or "")
  end

  local blocking = {wall = true, turret = true, decoy = true}
  local extraTemplates = {
    ladder = {BATTLE_LADDER = true, BATTLE_LADDER_2 = true},
    turret = {UNIT_MASTER_OBJ_TURRET = true},
    decoy = {UNIT_MASTER_CH_P100 = true},
  }

  local function validCell(cell, board)
    local x, y = cell:match("^(%d+):(%d+)$")
    return x and #x <= 4 and #y <= 4 and board[cell]
  end

  function fieldObjects.decode(text, board)
    local objects, cells, ladders, count, hasDecoy = {}, {}, {}, 0, false
    if text == "-" then return objects end
    for entry in (text .. ";"):gmatch("([^;]*);") do
      local id, kind, template, source, cell, facing, hp, turns, suffix =
        entry:match("^([A-Za-z0-9_]+):([a-z]+):([A-Z0-9_]+):([12]%-[1-9]):(%d+:%d+):([0-7]):(%d+):(%d+)(.*)$")
      count = count + 1
      local templates = extraTemplates[kind]
      if not id or #id > 24 or #template > 48 or count > maxObjects
          or (not templates and kind ~= "wall" and kind ~= "trap") or not validCell(cell, board)
          or #hp > 4 or #turns > 3 or objects[id] or (kind ~= "ladder" and cells[cell])
          or (templates and (not templates[template] or tonumber(turns) ~= 0)) then return nil end
      local endpoint, turretYaw
      if kind == "ladder" then
        endpoint = suffix:match("^:(%d+:%d+)$")
        if not endpoint or not validCell(endpoint, board) or endpoint == cell
            or tonumber(hp) ~= 0 or facing ~= "0" or ladders[template] then return nil end
        ladders[template] = true
      else
        if kind == "turret" and suffix ~= "" then
          local yaw = suffix:match("^:y(%d+)$")
          if not yaw or #yaw > 5 or tonumber(yaw) > 36000 then return nil end
          turretYaw = tonumber(yaw)
        elseif suffix ~= "" then return nil end
        if (blocking[kind] and kind ~= "wall" and tonumber(hp) == 0)
            or (kind == "decoy" and hasDecoy) then return nil end
        if kind == "decoy" then hasDecoy = true end
        cells[cell] = true
      end
      objects[id] = {kind = kind, template = template, source = source, cell = cell,
        facing = tonumber(facing), hp = tonumber(hp), turns = tonumber(turns), endpoint = endpoint, turretYaw = turretYaw}
    end
    return objects
  end

  function fieldObjects.receipt(adapter, board, ...)
    local current = adapter and adapter.read(...)
    if type(current) ~= "table" then return nil end
    local rows = {}
    for id, object in pairs(current) do
      local ok, entry = pcall(row, id, object)
      if not ok then return nil end
      rows[#rows + 1] = entry
    end
    table.sort(rows)
    local text = #rows == 0 and "-" or table.concat(rows, ";")
    if fieldObjects.decode(text, board) then return "@OBJ:" .. text end
  end

  function fieldObjects.observeGimmicks()
    if type(GetMapGimmickNameListAll) ~= "function" or type(GetUnitGopId) ~= "function" then return nil end
    local names = GetMapGimmickNameListAll()
    if type(names) ~= "table" then return nil end
    local objects = {}
    for _, name in pairs(names) do
      if name ~= "GHOST_TRAP" then
        local cell = GetActorMapGridLocation(name)
        if not cell or cell.X == nil or cell.Y == nil then return nil end
        local status = GetUnitStatus(name)
        objects[name] = string.format("%s %s:%s facing=%s hp=%s", tostring(GetUnitGopId(name)),
          tostring(cell.X), tostring(cell.Y), tostring(GetActorDirectionOnMap(name)), tostring(status and status.Hp))
      end
    end
    return objects
  end

  -- A stock decoy is a targetable battle actor outside the normal roster.
  local decoyName = "UNIT_MASTER_CH_P100"
  local decoyParam = "BATTLE_UNITPARAM_CH_P100"
  local decoy = {}
  fieldObjects.decoyReplica = decoy

  function decoy.read(allowDefeated)
    local regular = GetUnitNameListAll()
    local extended = GetUnitNameListAllIncludeDecoyAndTurret()
    if type(regular) ~= "table" or type(extended) ~= "table" then return nil end
    for _, name in pairs(regular) do
      if name == decoyName then return nil end
    end
    local registered = false
    for _, name in pairs(extended) do
      if name == decoyName then registered = true end
    end
    local valid = IsValidActor(decoyName)
    if not registered and not valid then return false end
    if not registered or not valid or GetUnitGopId(decoyName) ~= decoyName then return nil end
    if IsBattleUnitDead(decoyName) then
      if allowDefeated then return false end
      return nil
    end
    local cell, stats = GetActorMapGridLocation(decoyName), GetUnitStatus(decoyName)
    local facing, team = GetActorDirectionOnMap(decoyName), GetTeamId(decoyName)
    if not cell or not stats or type(stats.Hp) ~= "number" or stats.Hp <= 0
        or type(facing) ~= "number" or (team ~= ETeamIdTEAM_A and team ~= ETeamIdTEAM_B)
        or GetActorNameOnMapGrid(cell.X, cell.Y) ~= decoyName then return nil end
    return {x = cell.X, y = cell.Y, facing = facing, team = team, hp = stats.Hp}
  end

  function decoy.spawn(x, y, facing)
    if decoy.read() ~= false or GetActorNameOnMapGrid(x, y) then return false end
    SpawnUnit(decoyName, decoyName, decoyParam, x, y, facing, 0, 0)
    return true
  end

  function decoy.initialize(x, y, level, team)
    if (team ~= ETeamIdTEAM_A and team ~= ETeamIdTEAM_B)
        or GetActorNameOnMapGrid(x, y) ~= decoyName or not IsValidActor(decoyName) then return false end
    LevelUpToTargetLevel(decoyName, level)
    if GetTeamId(decoyName) ~= team then ChangeUnitFriendlyType(decoyName, team == ETeamIdTEAM_A) end
    return true
  end

  function decoy.bindTeamAt(cell, team)
    if team ~= ETeamIdTEAM_A and team ~= ETeamIdTEAM_B then return false end
    local current = decoy.read(true)
    if not current or current.x .. ":" .. current.y ~= cell then return false end
    if current.team ~= team then
      log("Steam PvP decoy native team at " .. cell .. " " .. current.team .. " -> " .. team)
      ChangeUnitFriendlyType(decoyName, team == ETeamIdTEAM_A)
    end
    return GetTeamId(decoyName) == team
  end

  function decoy.isSwapTarget(objects, source, cell, team)
    local current = decoy.read(true)
    if not current or current.team ~= team or current.x .. ":" .. current.y ~= cell then return false end
    local defenders = GetDefenderInfo()
    if not defenders or not defenders[1] or defenders[1].Id ~= decoyName then return false end
    for _, object in pairs(objects or {}) do
      if object.kind == "decoy" and object.source == source and object.cell == cell then return true end
    end
    return false
  end

  function decoy.move(x, y, facing)
    local current = decoy.read()
    if not current then return false end
    if x == current.x and y == current.y and facing == current.facing then return true end
    local occupant = GetActorNameOnMapGrid(x, y)
    if occupant and occupant ~= decoyName then return false end
    local position = GetActorMapGridLocation(decoyName)
    position.X, position.Y = x, y
    SetActorMapGridLocation(decoyName, position, facing, 0, 0)
    return true
  end

  function decoy.remove()
    if IsValidActor(decoyName) then DestroyActor(decoyName) end
  end

  function fieldObjects.decoyAuthority()
    local id, source, serial = nil, nil, 0
    return {read = function(_, spawnSource)
      local current = decoy.read(true)
      if current == nil then return nil end
      if current == false then
        id, source = nil, nil
        return {}
      end
      local owner = spawnSource or source
      if not owner then return nil end
      local team = owner:sub(1, 1) == "1" and ETeamIdTEAM_A or ETeamIdTEAM_B
      if current.team ~= team then return nil end
      if spawnSource then
        serial = serial + 1
        id, source = "D" .. serial, owner
      end
      return {[id] = {kind = "decoy", template = decoyName, source = source,
        cell = current.x .. ":" .. current.y, facing = current.facing, hp = current.hp, turns = 0}}
    end}
  end

  local wallTemplate = "UNIT_MASTER_OBJ_ICE_ROCK"
  local wallParam = "BATTLE_UNITPARAM_OBJECT_ICE_ROCK"

  function fieldObjects.wallAuthority()
    local tracked, serial = {}, 0
    local function read(source)
      local names = GetMapGimmickNameListAll()
      if type(names) ~= "table" then return nil end
      local nextTracked, current = {}, {}
      for _, name in pairs(names) do
        if name == wallTemplate or name:match("^" .. wallTemplate .. "%d+$") then
          local stats = GetUnitStatus(name)
          if not stats or type(stats.Hp) ~= "number" then return nil end
          if stats.Hp > 0 then
            local grid = GetActorMapGridLocation(name)
            local facing = GetActorDirectionOnMap(name)
            if not grid or type(grid.X) ~= "number" or type(grid.Y) ~= "number"
                or type(facing) ~= "number" or GetActorNameOnMapGrid(grid.X, grid.Y) ~= name then return nil end
            local cell = grid.X .. ":" .. grid.Y
            local entry = tracked[name]
            if not entry or entry.cell ~= cell then
              if not source then return nil end
              serial = serial + 1
              entry = {id = "W" .. serial, source = source, cell = cell}
            end
            nextTracked[name] = entry
            current[entry.id] = {kind = "wall", template = wallTemplate, source = entry.source,
              cell = cell, facing = facing, hp = stats.Hp, turns = 0}
          end
        end
      end
      tracked = nextTracked
      return current
    end
    return {read = read}
  end

  -- The isolated probe checks that SpawnUnit populates both native indexes.
  function fieldObjects.wallMirror()
    local tracked = {}
    local function wallCell(cell)
      local x, y = cell:match("^(%d+):(%d+)$")
      return tonumber(x), tonumber(y)
    end

    local function read()
      local names = GetMapGimmickNameListAll()
      if type(names) ~= "table" then return nil end
      local registered, current = {}, {}
      for _, name in pairs(names) do registered[name] = true end
      for id, object in pairs(tracked) do
        local name = "TSMOD_WALL_" .. id
        local x, y = wallCell(object.cell)
        local occupant = GetActorNameOnMapGrid(x, y)
        if IsValidActor(name) then
          local grid, stats = GetActorMapGridLocation(name), GetUnitStatus(name)
          if not registered[name] or not grid or grid.X ~= x or grid.Y ~= y or occupant ~= name
              or not stats or type(stats.Hp) ~= "number" then return nil end
          current[id] = {kind = "wall", template = wallTemplate, source = object.source,
            cell = object.cell, facing = GetActorDirectionOnMap(name), hp = stats.Hp, turns = 0}
        elseif registered[name] or occupant == name then
          return nil
        else
          tracked[id] = nil
        end
      end
      return current
    end

    return {read = read, replaceFacing = true,
      create = function(id, object)
        if object.kind ~= "wall" or object.template ~= wallTemplate or object.hp <= 0 or object.turns ~= 0 then return end
        local x, y = wallCell(object.cell)
        local name = "TSMOD_WALL_" .. id
        if tracked[id] or IsValidActor(name) or GetActorNameOnMapGrid(x, y) then return end
        tracked[id] = object
        SpawnUnit(name, wallTemplate, wallParam, x, y, object.facing, 0, 0)
      end,
      update = function(id, object)
        local name = "TSMOD_WALL_" .. id
        local stats = GetUnitStatus(name)
        if stats and stats.Hp ~= object.hp and object.hp > 0 then AddHP(name, object.hp - stats.Hp) end
      end,
      remove = function(id) DestroyActor("TSMOD_WALL_" .. id) end}
  end

  function fieldObjects.align(adapter, desired, removeOnly)
    if not adapter then return false end
    local current = adapter.read()
    if type(current) ~= "table" then return false end
    local aligned, replaced = true, {}
    for id, object in pairs(current) do
      local expected = desired[id]
      if not expected or expected.kind ~= object.kind or expected.template ~= object.template
          or expected.source ~= object.source or (not adapter.move and expected.cell ~= object.cell)
          or expected.endpoint ~= object.endpoint
          or adapter.replaceFacing and expected.facing ~= object.facing then
        adapter.remove(id, object)
        replaced[id] = true
        aligned = false
      end
    end
    if removeOnly then return aligned end
    for id, object in pairs(desired) do
      if not current[id] then
        adapter.create(id, object)
        aligned = false
      elseif not replaced[id] and adapter.move and current[id].cell ~= object.cell then
        adapter.move(id, object)
        aligned = false
      elseif not replaced[id] and (current[id].facing ~= object.facing
          or current[id].hp ~= object.hp or current[id].turns ~= object.turns
          or current[id].turretYaw ~= object.turretYaw) then
        adapter.update(id, object)
        aligned = false
      end
    end
    -- Mutator return values only acknowledge the request. The next native read proves alignment.
    return aligned
  end

  function fieldObjects.decoyMirror(resolveSource)
    local id, source, initializing, removing
    local function read()
      local current = decoy.read()
      if current == nil then return nil end
      if current == false then
        if initializing then return nil end
        id, source, removing = nil, nil, false
        return {}
      end
      if not id or removing then return nil end
      local level, team = resolveSource(source)
      if not level or team == nil then return nil end
      if initializing then
        if not decoy.initialize(current.x, current.y, level, team) then return nil end
        initializing = false
        current = decoy.read()
        if not current then return nil end
      end
      if current.team ~= team then return nil end
      return {[id] = {kind = "decoy", template = decoyName, source = source,
        cell = current.x .. ":" .. current.y, facing = current.facing, hp = current.hp, turns = 0}}
    end

    local function move(_, object)
      local x, y = object.cell:match("^(%d+):(%d+)$")
      return decoy.move(tonumber(x), tonumber(y), object.facing)
    end

    return {
      read = read,
      move = move,
      create = function(key, object)
        if object.kind ~= "decoy" or object.template ~= decoyName or id then return end
        local level, team = resolveSource(object.source)
        if not level or team == nil then return end
        local x, y = object.cell:match("^(%d+):(%d+)$")
        if decoy.spawn(tonumber(x), tonumber(y), object.facing) then
          id, source, initializing = key, object.source, true
        end
      end,
      update = function(key, object)
        local current = decoy.read()
        if not current or key ~= id then return end
        if current.hp ~= object.hp then AddHP(decoyName, object.hp - current.hp) end
        if current.facing ~= object.facing then move(key, object) end
      end,
      remove = function(key)
        if key ~= id then return end
        decoy.remove()
        initializing, removing = false, true
      end,
    }
  end

  function fieldObjects.combine(adapters)
    return {read = function(...)
      local current = {}
      for kind, adapter in pairs(adapters) do
        local objects = adapter.read(...)
        if type(objects) ~= "table" then return nil end
        for id, object in pairs(objects) do
          if current[id] or object.kind ~= kind then return nil end
          current[id] = object
        end
      end
      return current
    end}
  end

  function fieldObjects.alignByKind(adapters, desired, removeOnly)
    local groups = {}
    for kind in pairs(adapters) do groups[kind] = {} end
    for id, object in pairs(desired) do
      local group = groups[object.kind]
      if not group then return false end
      group[id] = object
    end
    local aligned = true
    for kind, adapter in pairs(adapters) do
      if not fieldObjects.align(adapter, groups[kind], removeOnly) then aligned = false end
    end
    return aligned
  end
end
