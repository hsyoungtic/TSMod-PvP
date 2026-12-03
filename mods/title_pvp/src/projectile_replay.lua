local projectileReplay = {}
do
  local pending = {}
  local controlTried = false
  local function gridPosition(cell)
    if not cell or not setup.map.battlefield[cell] then return end
    local x, y = cell:match("^(%d+):(%d+)$")
    if not x then return end
    local ok, point = pcall(GetMapGridPosition, tonumber(x), tonumber(y))
    if ok and type(point) == "table" and type(point.X) == "number" and type(point.Y) == "number"
        and type(point.Z) == "number" then
      return {X=point.X, Y=point.Y, Z=point.Z + 90}
    end
  end

  local function pointText(point)
    if type(point) ~= "table" or type(point.X) ~= "number"
        or type(point.Y) ~= "number" or type(point.Z) ~= "number" then return "-" end
    return string.format("%.1f,%.1f,%.1f", point.X, point.Y, point.Z)
  end

  local function readProjectile(event, phase)
    if type(GetActorLocation) ~= "function" then return end
    local ok, position = pcall(GetActorLocation, event.name)
    log("Animation research guest phase=projectile_" .. phase .. " committed_rev=" .. event.revision
      .. " position=" .. pointText(ok and position))
  end

  function projectileReplay.launch(command, origin, aim, sequence, revision, onImpact)
    local asset = projectileAssets[command.parameter]
    local track = projectileVariants[sequence]
    if not asset or not track or origin == aim
        or type(LaunchProjectile) ~= "function" or type(GetMapGridPosition) ~= "function" then return false end
    local from, to = gridPosition(origin), gridPosition(aim)
    if not from or not to then return false end
    local arc = asset.speed > 0 and 0 or 25
    local distance = math.sqrt((to.X - from.X)^2 + (to.Y - from.Y)^2 + (to.Z - from.Z)^2)
    local duration = asset.speed > 0 and distance / asset.speed or track.cueDelay
    if duration < 0.1 then duration = 0.5 end
    if duration > 4 then return false end
    if projectileProbe then duration = math.max(1.25, duration) end
    local name = projectileProbe and "TSMOD_PVP_PROJECTILE_" .. revision or ""
    local ok = pcall(LaunchProjectile, name, asset.asset, from, to, arc, duration, 1, false)
    if projectileProbe then
      log("Animation research guest phase=projectile_launch committed_rev=" .. revision
        .. " asset=" .. asset.asset .. " sequence=" .. sequence .. " origin=" .. origin .. " aim=" .. aim
        .. " from=" .. pointText(from) .. " to=" .. pointText(to)
        .. " duration_ms=" .. math.floor(duration * 1000) .. " ok=" .. tostring(ok))
    end
    if not ok then return false end
    local now = os.clock()
    local event = {name=name, revision=revision, due=now + duration,
      sample=projectileProbe and now + 0.25, impact=onImpact}
    pending[#pending + 1] = event
    if projectileProbe then readProjectile(event, "spawn") end
    if projectileControl and not controlTried then
      controlTried = true
      event.control = {name="TSMOD_PVP_PROJECTILE_CONTROL", revision=revision}
      local controlOK = pcall(LaunchProjectile, event.control.name, "PROJ_STONE_RPG", from, to, 25, 0.5, 1, false)
      log("Animation research guest phase=projectile_control ok=" .. tostring(controlOK))
      readProjectile(event.control, "control_spawn")
    end
    return true
  end

  function projectileReplay.update(state)
    local now = os.clock()
    local index = 1
    while pending[index] do
      local event = pending[index]
      if event.sample and now >= event.sample then
        event.sample = nil
        readProjectile(event, "in_flight")
        if event.control then readProjectile(event.control, "control_in_flight") end
      end
      if state.revision - event.revision > 2 then
        table.remove(pending, index)
      elseif now >= event.due then
        table.remove(pending, index)
        event.impact(state)
      else
        index = index + 1
      end
    end
  end
end
