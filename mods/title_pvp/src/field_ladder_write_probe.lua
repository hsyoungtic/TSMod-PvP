-- Exercise the peer ladder bridge on the street fixture without casting skills.
if setup and TSModTitlePvPActive and not setup.steam
    and readLine("TSMod_TitlePvP.ladder-write-probe") == "street" then
  local previous = CheckAndGoInterruptActionByPreStartActiveUnit
  local started = false

  function CheckAndGoInterruptActionByPreStartActiveUnit(...)
    if not started then
      started = true
      local source = "UNIT_MASTER_CH_P020"
      local bridge = fieldLadderReplica
      local one = {template = "BATTLE_LADDER", cell = "15:2", endpoint = "15:3"}
      local two = {template = "BATTLE_LADDER_2", cell = "14:4", endpoint = "13:4"}
      local replacement = {template = one.template, cell = "14:3", endpoint = "14:2"}
      local before = GetUnitStatus(source)
      local function report(phase, ok)
        log("PvP ladder mirror " .. phase .. " verified=" .. tostring(ok))
        return ok
      end
      local function present(object)
        local registry = bridge.read()
        local entry = registry and registry[object.template]
        return entry and entry.cell == object.cell and entry.endpoint == object.endpoint
      end
      local function absent(object)
        local registry = bridge.read()
        return registry and registry[object.template] == nil
      end
      if report("ready", bridge.available() and before ~= nil and absent(one) and absent(two)) then
        local first = report("create type=1", bridge.create(one, source) and present(one))
        local second = report("create type=2", first and bridge.create(two, source) and present(one) and present(two))
        local deleted = report("remove type=1", second and bridge.remove(one) and absent(one) and present(two))
        local replaced = report("replace type=1", deleted and bridge.create(replacement, source)
          and present(replacement) and present(two))
        local cleaned = report("clear", replaced and bridge.remove(replacement) and bridge.remove(two)
          and absent(one) and absent(two))
        local after = GetUnitStatus(source)
        report("complete", cleaned and after ~= nil and after.Hp == before.Hp and after.Tp == before.Tp)
      end
    end
    return previous(...)
  end
end
