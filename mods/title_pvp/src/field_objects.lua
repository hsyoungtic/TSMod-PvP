-- Adapter operations use stable room IDs and must be safe to retry.
-- read() returns a complete table keyed by ID, or nil while native readback is unavailable.
local fieldObjects = {}
do
  local function row(id, object)
    return string.format("%s:%s:%s:%s:%s:%d:%d:%d", id, object.kind, object.template,
      object.source, object.cell, object.facing, object.hp, object.turns)
  end

  function fieldObjects.decode(text, board)
    local objects, cells, count = {}, {}, 0
    if text == "-" then return objects end
    for entry in (text .. ";"):gmatch("([^;]*);") do
      local id, kind, template, source, cell, facing, hp, turns =
        entry:match("^([A-Za-z0-9_]+):([a-z]+):([A-Z0-9_]+):([12]%-[1-4]):(%d+:%d+):([0-7]):(%d+):(%d+)$")
      count = count + 1
      if not id or #id > 24 or #template > 48 or count > 16
          or (kind ~= "wall" and kind ~= "trap") or not board[cell] or #hp > 4 or #turns > 3
          or objects[id] or cells[cell] then return nil end
      objects[id] = {kind = kind, template = template, source = source, cell = cell,
        facing = tonumber(facing), hp = tonumber(hp), turns = tonumber(turns)}
      cells[cell] = true
    end
    return objects
  end

  function fieldObjects.receipt(adapter, board, source)
    local current = adapter and adapter.read(source)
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
          or expected.source ~= object.source or expected.cell ~= object.cell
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
      elseif not replaced[id] and (current[id].facing ~= object.facing
          or current[id].hp ~= object.hp or current[id].turns ~= object.turns) then
        adapter.update(id, object)
        aligned = false
      end
    end
    -- Mutator return values only acknowledge the request. The next native read proves alignment.
    return aligned
  end
end
