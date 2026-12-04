local setup = {steam = "abcdefabcdef", seat = 1}
TSModTitlePvPActive = true
ATK_CAT_WEAPON, ATK_CAT_ABILITY = 0, 1
local steamActors = {["2-1"] = {}}
local command, cursor, expected, calls
local mode
SysInfo = {BATTLE_ACTIVE_UNIT = "active"}
sys_info = {}
function GetActorNameOnMapGrid() return nil end
function SetActionInputMode() end
function SetBattleCursorMoveLock(value) assert(value == false) end
function SetUsedNotEndAction(name, used) assert(name == expected[1] and used == (mode == "confirmed")) end
function AttachBattleCursorToActiveUnit() assert(calls[1] == "action") end
function SetCurrentAttackCommand(name, verb, category, id)
  assert(name == expected[1] and verb == "UNIT_ATTACK")
  assert(category == (expected[2] == "basic" and ATK_CAT_WEAPON or ATK_CAT_ABILITY))
  assert(id == expected[3], id)
  command = {Category = category, InfoGopId = id, AttackParam = expected[4]}
  if mode == "wrong_parameter" then command.AttackParam = "WRONG_ATTACK_PARAM" end
end
function ChangeBattleUnitAttackMode(category, id)
  assert(category == command.Category and id == command.InfoGopId)
end
function MoveBattleCursor(x, y) cursor = {X = x, Y = y} end
function GetBattleCursorMapCoordinate() return cursor end
function DecideAITarget() return mode == "refused" and -1 or 0 end
function GetAttackTargetCoordinate()
  if mode == "wrong_cell" then return {X = cursor.X + 1, Y = cursor.Y} end
  return cursor
end
function GetCurrentAttackCommand() return command end
function PeekMessage() return "UNIT_WORK_END" end
function OnStartUnitAction() calls[#calls + 1] = "action" end
function OnStartLastAction() calls[#calls + 1] = "start" end
function OnCancelClick() end
function IsInBattleUnitSelectActionTargetMode() return false end
function ClearCellInfo() end
function Wait() end
function log() end

-- Production Lua is loaded here.
local function upvalue(fn, wanted, replacement)
  for index = 1, 80 do
    local name, value = debug.getupvalue(fn, index)
    if name == wanted then
      if replacement then debug.setupvalue(fn, index, replacement) end
      return value
    end
  end
  error("Missing upvalue " .. wanted)
end
local remote = upvalue(OnActiveUnitPlayer, "runRemoteAttack")
upvalue(remote, "executeNativeAttack", function(state, name, selected, key, target, _, support, lease, _, actionStarted)
  assert(name == expected[1] and key == expected[2] and target == expected[5])
  assert(selected.AttackParam == support.parameter and state == lease and actionStarted)
  calls[#calls + 1] = "execute"
end)
upvalue(remote, "send", function(_, verb) calls[#calls + 1] = verb end)
for _, case in ipairs(cases) do
  expected = case
  local unit, skill, id, param, target, item, count = unpack(case)
  steamActors["2-1"].nativeSkills = fighters[unit].nativeSkills
  local support = steamActors["2-1"].nativeSkills[skill]
  assert(support.remote and support.commandId == id and support.parameter == param, unit .. "/" .. skill)
  if item then assert(support.item == item and support.itemCount == count) end
  local state = {active = "2-1", remote = skill .. "@" .. target, revision = 42, moved = true, actionsLeft = 1}
  for _, sample in ipairs({"confirmed", "refused", "wrong_parameter", "wrong_cell"}) do
    mode, calls = sample, {}
    state.freeActionUsed = sample == "confirmed"
    remote(state, unit)
    local result = sample == "confirmed" and "action,start,execute" or "action,native_reject"
    assert(table.concat(calls, ",") == result, unit .. "/" .. skill .. " " .. sample)
  end
end
