-- Run from the TSMod directory with tools/lua51/lua51.exe.
local source = assert(io.open("mods/title_pvp/src/field_move_replay.lua", "rb"))
local replay = assert(loadstring(source:read("*a") .. "\nreturn replayFieldMove"))()
source:close()

SysInfo = {BATTLE_ACTIVE_UNIT = 1, MESSAGE_COMMAND = 2, IS_MOVE_END_WITH_TRAP = 3,
  MOVE_COMMAND_USED = 4, SOMETHING_MOVED = 5, BATTLE_UNIT_TURN_MOVED = 6}
INPUT_MODE_ON_STAGE = 8
local mode, calls, output, phase, scenario
local origin = {X = 8, Y = 11, Z = 0}
local destination = {X = 8, Y = 13, Z = 0}
local stop = {X = 8, Y = 12, Z = 0}

local function record(call)
  calls[#calls + 1] = call
end

function log(message) output = message end
function IsBattleUnitDead(actor) return actor ~= "PVP2_B" end
function ClearCellInfo() record("clear") end
function AttachBattleCursorToActiveUnit() record("attach") end
function OnCancelClick() record("cancel") end
function OnCloseBattleCommandMenu() record("close") end
function OnStartUnitAction() record("start") end
function ClearActiveUnitMoveableInfo() record("clear-moves") end
function UpdateMoveCellInfo() record("update-moves") end
function ChangeBattleUnitMoveMode() record("move-mode") end
function SetBattleCursorMoveLock(locked) assert(locked == false) end
function GetBattleCursorMapCoordinate() return destination end
function OnStartLastAction() record("last-action") end
function TriggerActWalkThrough(actor) assert(actor == "PVP2_B"); record("walk-through") end
function CheckAfterAttackSequenceTrigger() record("after-action") end
function CheckBeforeKillEventTrigger() record("before-kill") end
function GetUnitNameListAllIncludeDecoyAndTurret() return {} end
function CheckAndGoInterruptRecovery() record("recovery") end
function CheckAndGoInterruptAction() record("interrupt"); return false end
function CheckBattleEndAndWork() record("battle-end") end
function SetActionInputMode(newMode)
  local previous = mode
  mode = newMode
  record(newMode == INPUT_MODE_ON_STAGE and "stage" or "restore")
  return previous
end
function Wait(seconds)
  assert((seconds == 0.4 or seconds == 0.3) and mode == INPUT_MODE_ON_STAGE)
  coroutine.yield()
  if scenario == "changed" then sys_info[SysInfo.MESSAGE_COMMAND] = "UNRELATED" end
end
function MoveBattleCursor(x, y)
  assert(x == destination.X and y == destination.Y)
  record("cursor")
end
function DecideAITarget()
  record("decide")
  if scenario == "blocked" then return -1 end
  sys_info[SysInfo.MESSAGE_COMMAND] = scenario == "wrong-message" and "UNIT_WORK_COMMAND" or "UNIT_WORK_END"
  return 0
end
function PeekMessage()
  record("peek")
  local message = sys_info[SysInfo.MESSAGE_COMMAND]
  sys_info[SysInfo.MESSAGE_COMMAND] = ""
  return message
end
function GetReservedMoveTargetCoordinate()
  return scenario == "wrong-booking" and stop or destination
end
function ExecUnitMove()
  assert(phase == "input")
  record("execute")
  if scenario == "empty-path" then return false end
  phase = "dispatched"
  sys_info[SysInfo.MOVE_COMMAND_USED] = 1
  return true
end
function WaitActorPathMoving(actor)
  assert(actor == "PVP2_B" and phase == "dispatched")
  record("await")
  coroutine.yield()
  phase = "arrived"
  sys_info[SysInfo.IS_MOVE_END_WITH_TRAP] = scenario == "trap" and 1 or 0
end
function TriggerUnitMoveEndEvent(actor)
  assert(actor == "PVP2_B" and phase == "arrived")
  record("event")
  phase = "event"
end
function GetActorMapGridLocation(actor)
  assert(actor == "PVP2_B" and (phase == "input" or phase == "event"))
  if phase == "input" then return origin end
  return scenario == "trap" and stop or destination
end

local function verify(case, x, y, expectedCalls, expectedLog, expectedTrap)
  scenario, output, phase, calls, mode = case, nil, "input", {}, 4
  sys_info = {"PVP2_B", "", case == "stale" and 1 or 0}
  local task = coroutine.create(function() return replay({x = x, y = y}) end)
  local ok, result, flag
  repeat
    ok, result, flag = coroutine.resume(task)
    assert(ok, result)
  until coroutine.status(task) == "dead"
  assert(result == (expectedTrap ~= nil) and flag == expectedTrap, case)
  assert(mode == 4 and table.concat(calls, " ") == expectedCalls, case .. " " .. table.concat(calls, " "))
  assert(output:find(expectedLog, 1, true) and output:find("settlement=pending", 1, true), output)
end

local selection = "stage attach start clear-moves update-moves move-mode cursor decide peek"
local cleanup = "clear attach restore"
local cancelled = " cancel close " .. cleanup
local executed = " last-action execute"
verify("invalid", 8.3, 13, "", "invalid-coordinate")
verify("same-tile", 8, 11, "", "no-displacement")
verify("stale", 8, 13, "", "pending-native-state")
verify("changed", 8, 13, "stage attach start clear-moves update-moves move-mode cursor" .. cancelled, "native-state-changed")
assert(sys_info[SysInfo.MESSAGE_COMMAND] == "UNRELATED")
verify("blocked", 8, 13, selection .. cancelled, "booking:-1:")
verify("wrong-message", 8, 13, selection .. cancelled, "booking:0:UNIT_WORK_COMMAND")
verify("wrong-booking", 8, 13, selection .. cancelled, "booking:0:UNIT_WORK_END:8:12:0")
verify("empty-path", 8, 13, selection .. executed .. cancelled, "path-not-dispatched:8:13:0")
verify("normal", 8, 13, selection .. executed .. " await event " .. cleanup,
  "reserved=8:13:0 actual=8:13:0 exec=true trapMove=0", 0)
verify("trap", 8, 13, selection .. executed .. " await event " .. cleanup,
  "reserved=8:13:0 actual=8:12:0 exec=true trapMove=1", 1)
scenario, output, phase, calls, mode = "normal", nil, "input", {}, 4
sys_info = {"PVP2_B", "", 0, 0, 0, 0}
local task = coroutine.create(function() return replay({x = 8, y = 13}, true) end)
local ok, result, flag, ended
repeat
  ok, result, flag, ended = coroutine.resume(task)
  assert(ok, result)
until coroutine.status(task) == "dead"
assert(result and flag == 0 and not ended and mode == 4)
assert(sys_info[SysInfo.SOMETHING_MOVED] == 1 and sys_info[SysInfo.BATTLE_UNIT_TURN_MOVED] == 1)
assert(table.concat(calls, " ") == selection .. " last-action walk-through execute await event"
  .. " after-action before-kill recovery interrupt battle-end " .. cleanup)
assert(output:find("settlement=complete endsTurn=false", 1, true))
print("Isolated stock move replay checks passed")
