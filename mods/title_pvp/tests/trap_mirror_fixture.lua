-- Exercise the native guest trap bridge during a single offline hall turn.
do
  local original = OnActiveUnitPlayer
  local ran = false
  local first = { x = 8, y = 12, owner = "UNIT_MASTER_CH_P020", side = 0 }
  local second = { x = 9, y = 12, owner = "UNIT_MASTER_CH_P009", side = 1 }

  local function report(message)
    local file = io.open("TSMod_TitlePvP.trap-mirror-result", "a")
    if file then
      file:write(message .. "\n")
      file:close()
    end
  end

  local function cellKey(cell)
    return string.format("%03d%03d", cell.x, cell.y)
  end

  local function sample(cell)
    return CheckTrapOnMap("@T:" .. cellKey(cell) .. ":" .. cell.owner)
  end

  local function write(cell, kind, direction)
    if kind == nil then
      return CheckTrapOnMap("@W:-" .. cellKey(cell) .. ":" .. cell.owner)
    end
    return CheckTrapOnMap(string.format("@W:+%s%d%d%d:%s", cellKey(cell), kind, direction, cell.side, cell.owner))
  end

  local function describe(actor)
    local unit = GetUnitStatus(actor) or {}
    local cell = GetActorMapGridLocation(actor) or {}
    return table.concat({actor, tostring(unit.Hp), tostring(unit.Tp), tostring(cell.X), tostring(cell.Y)}, ":")
  end

  local function snapshot()
    return table.concat({
      sys_info[SysInfo.BATTLE_ACTIVE_UNIT], tostring(sys_info[SysInfo.IS_MOVE_END_WITH_TRAP]),
      describe(first.owner), describe(second.owner),
    }, " ")
  end

  local function place(cell, kind, direction)
    local result = write(cell, kind, direction)
    local packed = sample(cell)
    local expected = kind + 256 * direction + 65536 * cell.side
    report(string.format("place %s kind=%d dir=%d side=%d result=%s read=%s expected=%d",
      cellKey(cell), kind, direction, cell.side, tostring(result), tostring(packed), expected))
    return result == 1 and packed == expected, expected
  end

  local function remove(cell)
    local result = write(cell)
    local packed = sample(cell)
    report(string.format("remove %s result=%s read=%s", cellKey(cell), tostring(result), tostring(packed)))
    return result == 1 and packed == -1
  end

  function OnActiveUnitPlayer(...)
    if ran then return original(...) end
    ran = true
    if CheckTrapOnMap("@W:") ~= -27121 or CheckTrapOnMap("@T:") ~= -27120 then
      report("FAIL bridge marker missing")
      return original(...)
    end
    if sample(first) ~= -1 or sample(second) ~= -1 then
      report("FAIL unexpected initial trap")
      return original(...)
    end
    local before = snapshot()
    report("begin " .. before)
    local firstPlaced, expectedFirst = place(first, 0, 0)
    local secondPlaced = place(second, 0, 7)
    WaitTime(0.2)
    local secondRemoved = remove(second)
    local survived = sample(first)
    report("retained " .. tostring(survived))
    local firstRemoved = remove(first)
    local okay = firstPlaced and secondPlaced and secondRemoved and survived == expectedFirst and firstRemoved
    for direction = 0, 7 do
      local placed, expected = place(first, 1, direction)
      WaitTime(0.2)
      local retained = sample(first)
      local removed = remove(first)
      WaitTime(0.2)
      okay = okay and placed and retained == expected and removed
    end
    local after = snapshot()
    report("end " .. after)
    report(okay and before == after and "PASS" or "FAIL")
    return original(...)
  end
end
