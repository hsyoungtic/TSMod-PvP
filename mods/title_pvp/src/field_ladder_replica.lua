-- Apply a ladder snapshot on an isolated peer and confirm both native links.
local fieldLadderReplica = {}
do
  local nativeCount = GetStatusEffectCount
  local kinds = {BATTLE_LADDER = 1, BATTLE_LADDER_2 = 2}
  local templates = {"BATTLE_LADDER", "BATTLE_LADDER_2"}
  local unusable = false

  function fieldLadderReplica.available()
    return not unusable and type(nativeCount) == "function" and nativeCount("@L?") == -27132
  end

  local function cell(raw)
    if type(raw) ~= "string" then return end
    local x, y = raw:match("^(%d%d?%d?):(%d%d?%d?)$")
    return tonumber(x), tonumber(y)
  end

  local function query(operation, object, actor)
    if type(object) ~= "table" then return end
    local kind = kinds[object.template]
    local x0, y0 = cell(object.cell)
    local x1, y1 = cell(object.endpoint)
    if not kind or not x0 or not x1 or math.abs(x0 - x1) + math.abs(y0 - y1) ~= 1 then return end
    local command = string.format("@L%s%d%03d%03d%03d%03d", operation, kind, x0, y0, x1, y1)
    if operation == "+" then
      if type(actor) ~= "string" or #actor > 64 or not actor:match("^[a-zA-Z0-9_]+$") then return end
      command = command .. ":" .. actor
    end
    local result = nativeCount(command)
    if result == -20005 then unusable = true end
    return result
  end

  local function integer(number, min, max)
    return type(number) == "number" and number >= min and number <= max and number % 1 == 0
  end

  function fieldLadderReplica.read()
    if not fieldLadderReplica.available() then return nil end
    local registries = fieldLadderReadProbe.read()
    if not registries then return nil end
    local objects = {}
    for kind, template in ipairs(templates) do
      local registry = registries[kind]
      if registry.count == 1 then
        local record = registry.entries[1]
        if not record or record.T ~= kind or record["2"] ~= 0 or record["5"] ~= 0
            or not integer(record["0"], 0, 999) or not integer(record["1"], 0, 999)
            or not integer(record["3"], 0, 999) or not integer(record["4"], 0, 999)
            or not integer(record["8"], 1, 2147483647) or not integer(record["9"], 1, 2147483647)
            or not integer(record.I, 0, 2147483647) or not integer(record.O, 0, 2147483647) then return nil end
        local object = {kind = "ladder", template = template,
          cell = string.format("%d:%d", record["0"], record["1"]),
          endpoint = string.format("%d:%d", record["3"], record["4"]),
          identity = record.I .. ":" .. record.O, facing = 0, hp = 0, turns = 0}
        if query("?", object) ~= 1 then return nil end
        objects[template] = object
      elseif registry.count ~= 0 then
        return nil
      end
    end
    return objects
  end

  function fieldLadderReplica.create(object, actor)
    return fieldLadderReplica.available() and query("+", object, actor) == 1
  end

  function fieldLadderReplica.remove(object)
    if not fieldLadderReplica.available() then return false end
    local result = query("-", object)
    return result == 0 or result == 1
  end

  function fieldLadderReplica.authority()
    local tracked, serial = {}, 0
    return {read = function(cast)
      local actual = fieldLadderReplica.read()
      if not actual then return nil end
      if cast then
        local placed = actual[cast.template]
        if not placed or placed.cell ~= cast.origin or placed.endpoint ~= cast.cell then return nil end
      end
      local current, nextTracked, nextSerial = {}, {}, serial
      for template, object in pairs(actual) do
        local entry = tracked[template]
        if cast and template == cast.template then
          nextSerial = nextSerial + 1
          entry = {id = "L" .. nextSerial, source = cast.source, identity = object.identity}
        elseif not entry or entry.identity ~= object.identity then
          return nil
        end
        object.source = entry.source
        current[entry.id], nextTracked[template] = object, entry
      end
      tracked, serial = nextTracked, nextSerial
      return current
    end}
  end

  function fieldLadderReplica.mirror(resolveSource)
    local tracked = {}
    return {
      read = function()
        local actual = fieldLadderReplica.read()
        if not actual then return nil end
        local current = {}
        for template, object in pairs(actual) do
          local entry = tracked[template]
          if not entry then return nil end
          object.source = entry.source
          current[entry.id] = object
        end
        for template in pairs(tracked) do
          if not actual[template] then tracked[template] = nil end
        end
        return current
      end,
      create = function(id, object)
        if not tracked[object.template] and fieldLadderReplica.create(object, resolveSource(object.source)) then
          tracked[object.template] = {id = id, source = object.source}
        end
      end,
      remove = function(_, object) fieldLadderReplica.remove(object) end,
      update = function() end,
    }
  end
end
