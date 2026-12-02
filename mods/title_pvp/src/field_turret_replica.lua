local fieldTurretReplica = {}
do
  local nativeCheck = CheckAndActivationTrapOnMap
  local template = "UNIT_MASTER_OBJ_TURRET"
  local replica = "TSMOD_TURRET_MIRROR"

  function fieldTurretReplica.available(peer)
    return fieldTurretReadProbe.marker() and (not peer or nativeCheck("@U:W") == -27123)
  end

  local function read(peer)
    local entries = fieldTurretReadProbe.read()
    if not entries or #entries > 1 then return nil end
    if #entries == 0 then return false end
    local entry = entries[1]
    if not entry.id or not entry.x or not entry.y then return nil end
    local name = GetActorNameOnMapGrid(entry.x, entry.y)
    if not name or peer and name ~= replica then return nil end
    local hp = nativeCheck(string.format("@U:H%02d", entry.slot))
    if type(hp) ~= "number" or hp < 0 or hp > 9999 then return nil end
    if hp == 0 and not peer then return false end
    local facing = GetActorDirectionOnMap(name)
    if type(facing) ~= "number" or facing < 0 or facing > 7 then return nil end
    local angle = entry.direction
    if type(angle) ~= "number" then return nil end
    if angle < -180 or angle > 180 then angle = (angle + 180) % 360 - 180 end
    return {kind = "turret", template = template, cell = entry.x .. ":" .. entry.y,
      facing = facing, hp = hp, turns = 0, nativeId = entry.id,
      turretYaw = math.floor(angle * 100 + 0.5) + 18000}
  end

  function fieldTurretReplica.authority()
    local id, source, nativeId, serial = nil, nil, nil, 0
    return {read = function(cast)
      local current = read(false)
      if current == nil then return nil end
      if not current then
        if cast then return nil end
        id, source, nativeId = nil, nil, nil
        return {}
      end
      if cast then
        if current.cell ~= cast.cell or current.nativeId == nativeId then return nil end
        serial = serial + 1
        id, source, nativeId = "U" .. serial, cast.source, current.nativeId
      elseif current.nativeId ~= nativeId then
        return nil
      end
      current.source = source
      return {[id] = current}
    end}
  end

  function fieldTurretReplica.mirror()
    local id, source, spawning, removing
    return {
      read = function()
        local current = read(true)
        if current == nil then return nil end
        if not current then
          if spawning then
            spawning = false
            return nil
          end
          id, source, removing = nil, nil, false
          return {}
        end
        if not id or removing then return nil end
        spawning = false
        current.source = source
        return {[id] = current}
      end,
      create = function(key, object)
        local x, y = object.cell:match("^(%d+):(%d+)$")
        x, y = tonumber(x), tonumber(y)
        if not x or not y or GetActorNameOnMapGrid(x, y) or read(true) ~= false then return end
        id, source, spawning = key, object.source, true
        SpawnUnit(replica, template, "BATTLE_UNITPARAM_OBJECT_TURRET", x, y, object.facing, 0, 0)
      end,
      update = function(key, object)
        local current = read(true)
        if key ~= id or not current then return end
        if current.hp ~= object.hp then
          nativeCheck(string.format("@U:X%08d%04d", current.nativeId, object.hp))
        end
        if object.turretYaw and current.turretYaw ~= object.turretYaw then
          nativeCheck(string.format("@U:Y%08d%05d", current.nativeId, object.turretYaw))
        end
      end,
      remove = function(key, object)
        if key == id and nativeCheck(string.format("@U:R%08d", object.nativeId)) == -27124 then
          removing = true
        end
      end,
      replaceFacing = true,
    }
  end
end
