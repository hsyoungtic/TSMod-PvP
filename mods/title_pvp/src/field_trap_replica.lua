-- Observe the authoritative trap registry and reconcile the guest registry.
local fieldTrapReplica = {}
do
  local nativeCheck = CheckTrapOnMap
  local templates = {[0] = "BATTLE_TRAP_DAMAGE", [1] = "BATTLE_TRAP_SPRING"}
  local kinds = {BATTLE_TRAP_DAMAGE = 0, BATTLE_TRAP_SPRING = 1}

  function fieldTrapReplica.available(write)
    return type(nativeCheck) == "function" and nativeCheck(write and "@W:" or "@T:") == (write and -27121 or -27120)
  end

  local function cellKey(cell)
    if type(cell) ~= "string" then return end
    local x, y = cell:match("^(%d%d?%d?):(%d%d?%d?)$")
    x, y = tonumber(x), tonumber(y)
    if x and x <= 255 and y <= 255 then return string.format("%03d%03d", x, y) end
  end

  local function validActor(actor, side)
    return type(actor) == "string" and #actor <= 64 and actor:match("^[a-zA-Z0-9_]+$")
      and (side == 0 or side == 1)
  end

  local function read(cell, actor)
    local packed = nativeCheck("@T:" .. cell .. (actor and ":" .. actor or ""))
    if packed == -1 then return false end
    -- A marked trap is still being settled by the original battle engine.
    if type(packed) ~= "number" or packed < 0 or packed >= 16777216 or packed % 1 ~= 0 then return nil end
    local template = templates[packed % 256]
    local facing, side = math.floor(packed / 256) % 256, math.floor(packed / 65536)
    if not template or facing > 7 or side > 1 then return nil end
    return {template = template, facing = facing, side = side, packed = packed}
  end

  local function field(source, cell, actual)
    return {kind = "trap", template = actual.template, source = source, cell = cell,
      facing = actual.facing, hp = 0, turns = 0}
  end

  function fieldTrapReplica.authority(board, resolveSource)
    local tracked, serial = {}, 0
    local cells = {}
    for cell in pairs(board) do
      local key = cellKey(cell)
      if key then cells[cell] = key end
    end
    return {read = function(cast)
      if not fieldTrapReplica.available() then return nil end
      if cast and (type(cast) ~= "table" or not cells[cast.cell] or not kinds[cast.template] or not cast.source) then
        return nil
      end
      local nextTracked, current, nextSerial = {}, {}, serial
      for cell, key in pairs(cells) do
        local actual = read(key)
        local placed = cast and cast.cell == cell
        if actual == nil or (actual == false and placed) then return nil end
        if actual then
          local entry = tracked[cell]
          local source = placed and cast.source or (entry and entry.source)
          local template = placed and cast.template or (entry and entry.template)
          if not source or actual.template ~= template then return nil end
          local actor, side = resolveSource(source)
          if not validActor(actor, side) or actual.side ~= side then return nil end
          local owned = read(key, actor)
          if not owned or owned.packed ~= actual.packed then return nil end
          if not entry or entry.source ~= source or entry.template ~= template then
            nextSerial = nextSerial + 1
            entry = {id = "T" .. nextSerial, source = source, template = template}
          end
          nextTracked[cell] = entry
          current[entry.id] = field(source, cell, actual)
        end
      end
      tracked, serial = nextTracked, nextSerial
      return current
    end}
  end

  function fieldTrapReplica.mirror(resolveSource)
    local tracked = {}

    local function location(object)
      local cell = cellKey(object.cell)
      local actor, side = resolveSource(object.source)
      if cell and validActor(actor, side) then return cell, actor, side end
    end

    return {
      replaceFacing = true,
      read = function()
        if not fieldTrapReplica.available(true) then return nil end
        local current, nextTracked = {}, {}
        for id, object in pairs(tracked) do
          local cell, actor, side = location(object)
          if not cell then return nil end
          local actual = read(cell, actor)
          if actual == nil then return nil end
          if actual then
            if actual.side ~= side then return nil end
            current[id], nextTracked[id] = field(object.source, object.cell, actual), object
          end
        end
        tracked = nextTracked
        return current
      end,
      create = function(id, object)
        local kind, facing = kinds[object.template], object.facing
        if tracked[id] or object.kind ~= "trap" or not kind or object.hp ~= 0 or object.turns ~= 0
            or type(facing) ~= "number" or facing < 0 or facing > 7 or facing % 1 ~= 0
            or not fieldTrapReplica.available(true) then return false end
        local cell, actor, side = location(object)
        if not cell or nativeCheck(string.format("@W:+%s%d%d%d:%s", cell, kind, facing, side, actor)) ~= 1 then
          return false
        end
        tracked[id] = object
        return true
      end,
      remove = function(id)
        if not tracked[id] or not fieldTrapReplica.available(true) then return false end
        local cell, actor = location(tracked[id])
        return cell ~= nil and nativeCheck("@W:-" .. cell .. ":" .. actor) == 1
      end,
      update = function() return false end,
    }
  end
end
