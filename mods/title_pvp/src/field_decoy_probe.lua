local decoyTemplate = "UNIT_MASTER_CH_P100"

local function snapshotFieldDecoys()
  if type(GetUnitNameListAllIncludeDecoyAndTurret) ~= "function"
      or type(GetUnitGopId) ~= "function" or type(GetTeamId) ~= "function"
      or type(GetActorDirectionOnMap) ~= "function" or type(GetActorNameOnMapGrid) ~= "function" then
    return nil
  end

  local regular, decoys = {}, {}
  for _, name in pairs(GetUnitNameListAll() or {}) do regular[name] = true end
  for _, name in pairs(GetUnitNameListAllIncludeDecoyAndTurret() or {}) do
    local template = GetUnitGopId(name)
    if template == decoyTemplate or template == "P100"
        or (type(name) == "string" and name:match("^P100[_%d]*$")) then
      local dead = IsBattleUnitDead(name)
      local cell = dead == false and GetActorMapGridLocation(name)
      local stats = dead == false and GetUnitStatus(name)
      local coordinate, occupant, facing = "-", "-", "-"
      if cell and cell.X ~= nil and cell.Y ~= nil then
        coordinate = tostring(cell.X) .. ":" .. tostring(cell.Y)
        occupant = GetActorNameOnMapGrid(cell.X, cell.Y)
        facing = GetActorDirectionOnMap(name)
      end
      decoys[name] = string.format("gop=%s team=%s cell=%s occupant=%s facing=%s hp=%s dead=%s regular=%s",
        tostring(template), tostring(GetTeamId(name)), coordinate, tostring(occupant), tostring(facing),
        tostring(stats and stats.Hp or "-"), tostring(dead), tostring(regular[name] == true))
    end
  end
  return decoys
end

-- Run only on request in a fresh offline battle. This tests whether stock
-- Lua writers register a replica in the same indexes as the stock skill.
local function replayFieldDecoy(cell, staging, level)
  local caster = "UNIT_MASTER_CH_P027"
  local name = decoyTemplate
  local replica = fieldObjects.decoyReplica
  local origin = GetActorMapGridLocation(caster)
  local team = GetTeamId(caster)
  local facing = GetActorDirectionOnMap(caster)
  local function report(phase, observed)
    local state = snapshotFieldDecoys()
    log("PvP decoy replay " .. phase .. " observed=" .. tostring(observed)
      .. " decoy=" .. tostring(state and state[name]))
  end
  if not origin or not staging or type(level) ~= "number" or (team ~= ETeamIdTEAM_A and team ~= ETeamIdTEAM_B)
      or type(facing) ~= "number" or IsValidActor(name)
      or GetActorNameOnMapGrid(cell.x, cell.y)
      or GetActorNameOnMapGrid(staging.x, staging.y)
      or GetActorNameOnMapGrid(origin.X, origin.Y) ~= caster then
    report("skipped", false)
    return
  end
  local originX, originY = origin.X, origin.Y

  local function await(check)
    for _ = 1, 30 do
      if check() then return true end
      Wait(0.1)
    end
    return false
  end

  local function move(actor, x, y)
    if GetActorNameOnMapGrid(x, y) then return false end
    if actor == name then
      if not replica.move(x, y, GetActorDirectionOnMap(actor)) then return false end
    else
      local position = GetActorMapGridLocation(actor)
      if not position then return false end
      position.X, position.Y = x, y
      SetActorMapGridLocation(actor, position, GetActorDirectionOnMap(actor), 0, 0)
    end
    return await(function() return GetActorNameOnMapGrid(x, y) == actor end)
  end

  local spawned = replica.spawn(cell.x, cell.y, facing)
  local occupied = spawned and await(function() return GetActorNameOnMapGrid(cell.x, cell.y) == name end)
  local created = occupied and replica.initialize(cell.x, cell.y, level, team) and await(function()
    local state = replica.read()
    return state and state.x == cell.x and state.y == cell.y and state.team == team
      and state.facing == facing
  end)
  report("create", created)
  if created then
    local swapped = move(name, staging.x, staging.y)
      and move(caster, cell.x, cell.y) and move(name, originX, originY)
    report("swap", swapped)
    if swapped then
      report("restore", move(name, staging.x, staging.y)
        and move(caster, originX, originY) and move(name, cell.x, cell.y))
    end
  end
  if spawned then replica.remove() end
  report("remove", await(function()
    return replica.read() == false
      and GetActorNameOnMapGrid(cell.x, cell.y) ~= name
      and GetActorNameOnMapGrid(originX, originY) ~= name
      and GetActorNameOnMapGrid(staging.x, staging.y) ~= name
  end))
  if GetActorNameOnMapGrid(originX, originY) ~= caster then
    report("restore-caster", move(caster, originX, originY))
  end
end
