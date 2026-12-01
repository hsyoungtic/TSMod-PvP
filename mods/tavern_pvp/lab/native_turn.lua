-- Reuse the vanilla actors, deployment, map and battle command handlers.
local transferred
local function inProbe()
  return GetCurrentQuestInfoId() == "QUEST_INFO_SQ_01"
end

local chargeSetup = SetupInitialChargeTimeOnMap
function SetupInitialChargeTimeOnMap(...)
  if inProbe() then SetInitialChargeTime({{ID = "SWD1", Time = 99}}) end
  return chargeSetup(...)
end

local active = OnActiveUnit
function OnActiveUnit(...)
  local unit = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
  if inProbe() and unit == "SWD1" and not transferred then
    local before = GetTeamId(unit)
    local aiBefore = GetAIType(unit)
    local typeBefore = sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE]
    ChangeUnitFriendlyType(unit, true)
    sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE] = UNIT_PLAYER
    transferred = true
    TSModLabTrace(string.format("SWD1 team %s -> %s; AI %s -> %s; turn type %s -> %s",
      tostring(before), tostring(GetTeamId(unit)), tostring(aiBefore), tostring(GetAIType(unit)),
      tostring(typeBefore), tostring(sys_info[SysInfo.BATTLE_ACTIVE_UNIT_TYPE])))
  end
  return active(...)
end

local panel = BattleActionPanelReset
function BattleActionPanelReset(unit, ...)
  if inProbe() and transferred and unit == "SWD1" then
    TSModLabTrace("SWD1 reached native player command panel")
  end
  return panel(unit, ...)
end

local damage = DamageUnitsTrigger
function DamageUnitsTrigger(unit, targets, ...)
  if inProbe() and transferred and unit == "SWD1" then
    for name in pairs(targets or {}) do
      local stats = GetUnitStatus(name)
      TSModLabTrace("SWD1 native damage event: " .. tostring(name)
        .. " HP after = " .. tostring(stats and stats.Hp))
    end
  end
  return damage(unit, targets, ...)
end

local save = AutoSaveBattle
function AutoSaveBattle(...)
  if not inProbe() then return save(...) end
end
