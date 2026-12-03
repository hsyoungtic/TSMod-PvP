"""Drive the two production file bridges through a fixed-map battle to victory."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path.insert(0, str(MOD))
from steam_game import COMMAND, EXE, STATE, GameBridge
from sync_match import Match


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    hall = json.loads((ROOT / "docs/test-fixtures/demo-net-launcher-icy-tomb.json").read_bytes())
    movement = Match(rules, hall, 60, original=True, native=True, host_actions=True)
    movement.begin_turn("2-1")
    assert movement.stats["2-1"]["move"] == 5
    assert "9:12" in movement.reachable() and "9:13" not in movement.reachable()
    movement.command(2, dict(action="move", target="9:12", revision=movement.revision))
    assert movement.units["2-1"]["cell"] == "9:12"
    hall = json.loads((ROOT / "docs/test-fixtures/demo-ice-wall.json").read_bytes())
    movement = Match(rules, hall, 60, original=True, native=True, host_actions=True, field_objects=True)
    movement.begin_turn("2-1")
    for key, cell in zip(("1-1", "1-2", "2-1", "2-2"), ("9:12", "8:10", "10:12", "9:11"), strict=True):
        movement.units[key]["cell"] = cell
    reported = {"7:12", "6:11", "6:13"}
    assert reported <= set(movement.view(2)["reachable"])
    assert {"9:12", "9:11"}.isdisjoint(movement.reachable())
    for cell in sorted(reported):
        movement.command(2, dict(action="move", target=cell, revision=movement.revision))
        assert movement.units["2-1"]["cell"] == cell
        movement.command(2, dict(action="undo_move", revision=movement.revision))
    movement.units["1-1"]["hp"] = 0
    assert {"6:11", "6:13"}.isdisjoint(movement.reachable())
    movement.units["1-1"].update(cell="10:14", hp=450)
    assert {"6:11", "6:13"} <= movement.reachable()
    movement.statuses["2-1"] = {"I": 1}
    assert not movement.reachable()
    print("Fight or Flight restores the reported native destinations and keeps occupied cells and Immovable gated.")
    if "grass" in rules["maps"]:
        grass = json.loads((folder / "demo-area-fire-grass.json").read_bytes())
        movement = Match(rules, grass, 60, original=True, native=True, host_actions=True)
        movement.active = "2-2"
        assert {"9:5", "10:5", "9:6"} <= movement.reachable()
        assert "7:5" not in movement.reachable()
        movement.units["2-1"]["seat"] = 1
        assert "10:5" not in movement.reachable()
    setup = json.loads((MOD / "tests/teleport-match.json").read_bytes())
    room = Match(rules, setup, 60, clock=lambda: 0, original=True, native=True,
                 host_actions=True, optional_targets=True)
    with TemporaryDirectory() as temporary:
        runtimes, clients = {}, {}
        for seat in (1, 2):
            path = runtimes[seat] = Path(temporary) / str(seat)
            path.mkdir()
            (path / EXE).touch()
            clients[seat] = GameBridge(path, rules, setup, 1, seat, room, native=True)

        def order(seat, action, target="none", accepted=True):
            client = clients[seat]
            before = room.revision
            (runtimes[seat] / COMMAND).write_text(
                f"{client.session} {client.ack + 1} {before} {action} {target}\n", encoding="ascii")
            client.pump()
            assert (not client.failed) == accepted, (action, target)
            assert (room.revision != before) == accepted

        def handoff(actor, *, dead=(), caster_tp=None, damage=None):
            rows = []
            for key, unit in room.units.items():
                if unit["hp"] > 0:
                    hp = 0 if key in dead else unit["hp"]
                    if damage == key:
                        hp -= 1
                    tp = caster_tp if key == "2-1" and caster_tp is not None else int(unit["tp"])
                    rows.append(f"{key}:{hp}:{tp}:{unit['cell']}:{unit['facing'] if hp else 'none'}")
            return actor + "@" + ";".join(rows)

        def receipt(caster_tp, positions):
            rows = []
            for key, unit in room.units.items():
                hp, tp = unit["hp"], int(unit["tp"])
                new_tp = caster_tp if key == "2-1" else tp
                rows.append(f"{key}:{hp}:{hp}:{tp}:{new_tp}:{positions.get(key, unit['cell'])}:{unit['facing']}")
            return "south@" + ";".join(rows)

        order(1, "ready")
        order(2, "ready")
        order(2, "native_begin", "BATTLE_ABILITY_TELEPORT@11:7@10:7", accepted=False)
        initial_hp = room.units["1-1"]["hp"]
        order(1, "engine_next", handoff("2-1", damage="1-1"))
        assert room.units["1-1"]["hp"] == initial_hp - 1
        assert room.units["2-1"]["tp"] >= 2
        order(2, "move", room.units["2-2"]["cell"], accepted=False)
        order(2, "native_begin", "BATTLE_ABILITY_TELEPORT@11:7@10:7")
        order(1, "native_result", receipt(1, {"2-2": "10:7"}))
        assert room.units["2-2"]["cell"] == "10:7"
        order(2, "wait")
        order(1, "engine_next", handoff("1-1"))
        order(1, "wait")
        order(1, "engine_next", handoff("2-1", caster_tp=3))

        order(2, "native_begin", "BATTLE_ABILITY_SWAP_UNIT@9:7", accepted=False)
        order(2, "native_begin", "BATTLE_ABILITY_SWAP_UNIT@10:7")
        order(2, "native_reject", accepted=False)
        order(1, "native_reject")
        assert room.actions_left == 1 and room.units["2-1"]["cell"] == "9:7"
        order(2, "native_begin", "BATTLE_ABILITY_SWAP_UNIT@10:7")
        order(1, "native_result", receipt(2, {}), accepted=False)
        correct = receipt(2, {"2-1": "10:7", "2-2": "9:7"})
        order(2, "native_result", correct, accepted=False)
        order(1, "native_result", correct)
        guest_client = clients[2]
        guest_state = runtimes[2] / STATE
        committed_revision = room.revision
        with patch("steam_game.time.time", return_value=100):
            guest_client.next_snapshot = 0
            guest_client.pump()
            committed_snapshot = guest_state.read_bytes()
            guest_state.unlink()
            guest_client.next_snapshot = 0
            guest_client.pump()
        assert guest_state.read_bytes() == committed_snapshot
        assert room.revision == committed_revision and room.units["2-1"]["tp"] == 2
        print("A lost guest file is republished at the same revision without repeating the committed swap.")
        assert (room.units["2-1"]["cell"], room.units["2-2"]["cell"]) == ("10:7", "9:7")

        order(2, "wait")
        order(1, "engine_next", handoff("0-0"), accepted=False)
        finish = handoff("0-0", dead=("1-1", "1-2"))
        order(2, "engine_next", finish, accepted=False)
        order(1, "engine_next", finish)
        for client in clients.values():
            client.next_snapshot = 0
            client.pump()
        host, guest = [(runtimes[seat] / STATE).read_text(encoding="ascii").split("|") for seat in (1, 2)]
        assert host[0].split()[4] == guest[0].split()[4] == "2"
        assert host[3] == guest[3]
        assert room.schedule is None and room.winner == 2
        print("Two file bridges agreed on the Hall map, Teleport, Swap Unit, and the terminal handoff.")


LUA = """
local maps = {hall={}}
local validDeployment = {hall={{["12:7"]=true},{}}}
local setup = {steam = "abcdefabcdef", seat = 1, nativeAttack = true, map=maps.hall}
TSModTitlePvPActive = true
local steamActors = {["2-1"] = {name="caster"}, ["2-2"] = {name="ally"}}
local cells, tp, opponentHp = {caster=9, ally=10, opponent=11}, 3, 100
local operations, queued, allow = {}, nil, true
local previewClears = 0
local reserved = 10
function GetAttackTargetCoordinate() return {X=reserved,Y=7} end
local skill = "BATTLE_ABILITY_SWAP_UNIT"
CHAR_DIR_SOUTH = 1
function GetActorMapGridLocation(name) return {X=cells[name], Y=7} end
function GetActorNameOnMapGrid(x,_)
  for name, cell in pairs(cells) do if cell==x then return name end end
end
function SetActorMapGridLocation(name,pos)
  assert(not GetActorNameOnMapGrid(pos.X), "destination must be empty")
  cells[name] = pos.X
  operations[#operations+1] = "place"
end
function GetActorDirectionOnMap() return CHAR_DIR_SOUTH end
function GetUnitStatus(name)
  return {Hp=name=="opponent" and opponentHp or 100, Tp=name=="caster" and tp or 2}
end
function GetBattleSequenceIndex(parameter) assert(parameter=="SWAP"); return 8 end
function CheckAttackType() return {Type="Instant"} end
function CheckTargetDefendersUnitAlive() return 1 end
function GetDefenderInfo() return {{Id=allow and "ally" or "other"}} end
function SwapUnitPosition(a,b)
  operations[#operations+1] = "swap"
  cells[a],cells[b] = cells[b],cells[a]
end
function BeginPlaySequenceForBattle(name,index,_,id)
  assert(name=="caster" and index==8 and id==skill and cells.caster==10 and cells.ally==9)
  operations[#operations+1] = "sequence"
  tp = tp - 2
end
function TriggerUnitActionEndEvent() operations[#operations+1] = "end" end
function UpdateEvaluationInfo() operations[#operations+1] = "evaluate" end
function log() end
function OnCancelClick() end
function ClearCellInfo() previewClears = previewClears + 1 end
function InitMimicInfo() end
function OnStartUnitAction() end
function ReflectAttackerUnitReservedDirection() end
function SetBattleCursorVisibility() end
function SetBattleCursorMoveLock() end
function PadClear() end
function IsInBattleUnitSelectActionTargetMode() return false end
function OnCloseBattleCommandMenu() end
function EndBattleSimulation() end
function BattleActionPanelReset() end
function TSModPvpInitializePlayerCommand() end
function RefreshBattleStatusTargetInfo() end
function ResetCurrentAttackCommand() end
function ClearActiveUnitMoveableInfo() end
function OnActionEndRemainingMoveAction() end
function CloseMenuBattleAll() end
local delayedInfo, deletedActor
function BeginDelayedAttack() return delayedInfo end
function DeleteActiveAbility(actor) deletedActor = actor end
function OnActiveAbility(hit)
  local info = BeginDelayedAttack()
  if hit then opponentHp = 0 end
  if info then DeleteActiveAbility(sys_info[SysInfo.BATTLE_ACTIVE_UNIT]) end
  return 7
end
"""

LUA_CHECK = """
local function get(fn, key, replacement)
  for index=1,80 do
    local name,value = debug.getupvalue(fn,index)
    if name==key then
      if replacement then debug.setupvalue(fn,index,replacement) end
      return value
    end
  end
  error(key)
end
local run = get(OnActiveUnitPlayer, "runRemoteAttack")
local execute = get(run, "executeNativeAttack")
get(execute,"send",function(_, verb, report)
  queued = verb
  if report then assert(report=="south@2-1:100:100:3:1:10:7:south;2-2:100:100:2:2:9:7:south") end
  return true
end)
local state = {active="2-1",revision=1,hostActions=true,
  units={["2-1"]={hp=100, cell="9:7"},["2-2"]={hp=100,cell="10:7"}}}
local command = {AttackParam="SWAP",Category=1,InfoGopId=skill}
allow = false
execute(state,"caster",command,skill,"10:7",false,{swap=true},state)
assert(queued=="native_reject" and #operations==0 and previewClears==1)
allow = true
local accepted = {revision=2}
get(execute,"send",function(lease, verb, report)
  if verb=="native_begin" then
    assert(lease==state and report==skill.."@10:7")
    reserved = 9
    return true, accepted
  end
  assert(lease==accepted and verb=="native_reject")
  queued = verb
  return true
end)
local rejectedTargetOutput
get(execute,"message",function(message) rejectedTargetOutput = message end)
queued = nil
execute(state,"caster",command,skill,"10:7",false,{swap=true})
assert(queued=="native_reject" and #operations==0 and tp==3
  and previewClears==2 and rejectedTargetOutput=="PvP: native target changed. Select the target again.")
reserved = 10
get(execute,"send",function(_, verb, report)
  assert(previewClears==3)
  assert(verb=="native_result" and report=="south@2-1:100:100:3:1:10:7:south;2-2:100:100:2:2:9:7:south")
  queued = verb
  return true
end)
execute(state,"caster",command,skill,"10:7",false,{swap=true},state)
assert(queued=="native_result" and table.concat(operations,",")=="swap,sequence,end,evaluate")

local exchange = get(get(OnActiveUnitPlayer,"render"),"syncExchangedCells")
setup.seat=2
state.units["2-1"].facing = "south"
state.units["2-2"].facing = "south"
exchange(state)
assert(cells.caster==9 and cells.ally==10 and #operations==7)
exchange(state)
assert(#operations==7)
print("Lua validated the defender, ran the original swap sequence once, and mirrored reciprocal cells.")

setup.seat=1
local terminal = get(OnActiveAbility,"reportTerminalHandoff")
steamActors["1-1"] = {name="opponent"}
state.units["1-1"] = {hp=100,tp=2,cell="11:7"}
state.schedule = 1
get(OnActiveAbility,"snapshot",function() return state end)
local reports = 0
get(terminal,"send",function(lease, verb, report)
  assert(lease==state and verb=="engine_next" and report:match("^0%-0@1%-1:0:2:11:7:none"))
  reports = reports + 1
end)
assert(OnActiveAbility(false)==7 and reports==0)
assert(OnActiveAbility(true)==7 and reports==1)
print("A native delayed callback can report victory without opening a phantom player turn.")

local prepare = get(OnActiveUnitPlayer, "prepareNativeTurn")
SysInfo = setmetatable({}, {__index=function(_, key) return key end})
sys_info = {BATTLE_STEP_FOR_SERIALIZE_COPY=0}
local turnStarts, skips = 0, 0
local skip, dies = false, false
function OnPreStartActiveUnitCommandSelect() turnStarts = turnStarts + 1 end
function IsSkipTurn() return skip end
function OnSkipTurn(name) assert(name=="opponent"); skips=skips+1 end
function IsBattleUnitDead() return dies end
function Wait() end
function IncrementDefeatUnitCountByOccupantType(name) assert(name=="opponent") end
function DestroyActor(name) assert(name=="opponent") end
function ResetAtBar() end
local actor = steamActors["1-1"]
assert(not prepare(actor) and turnStarts==1)
skip = true
assert(prepare(actor) and skips==1 and sys_info.BATTLE_UNIT_TURN_ACTED==1)
skip, dies = false, true
assert(prepare(actor) and actor.dead and turnStarts==3)
local reportHandoff = get(OnActiveUnitPlayer, "reportEngineHandoff")
local payload, finished = reportHandoff(state, "2-1")
assert(finished and payload:match("1%-1:0:2:11:7:none"))
print("Native turn preparation covered normal input, a skipped turn, and a destroyed actor.")

local loop = OnActiveUnitPlayer
local selected, advanced = false, 0
state.active, state.ready, state.schedule, state.winner = "0-0", "12", -1, 0
sys_info.BATTLE_ACTIVE_UNIT = "caster"
g_GameEnd = 0
SysGlobal = {BATTLE_UI_CAN_OPEN_UI_TURN_COUNT=1, BATTLE_UI_CAN_OPEN_UI_PLAYER=2}
function SetSysGlobal() end
function SetActionInputMode() end
function OpenMenuBattleAll() end
function OnSkipTurn(name) assert(name=="caster") end
function OnEndActiveUnitTurn() advanced = advanced + 1 end
function Wait() assert(false, "turn should resolve without waiting in this stub") end
get(loop,"snapshot",function() return state end)
get(loop,"render",function() error("stale room snapshot applied") end)
get(loop,"order",function() error("input opened before settlement") end)
get(loop,"send",function(_, verb, handoff)
  assert(advanced==1 and verb=="engine_next" and handoff:match("^2%-2@"))
  selected = true
  error("handoff-complete")
end)
dies, skip = false, true
actor.dead, opponentHp = false, 100
loop()
assert(advanced==1 and not selected and turnStarts==4)
skip = false
sys_info.BATTLE_ACTIVE_UNIT = "ally"
local ok, failure = pcall(loop)
assert(not ok and selected and failure:find("handoff-complete",1,true) and turnStarts==5)
print("The host kept a skipped opening turn private and published the next playable actor.")

local charge = "BATTLE_ABILITY_HEAVY_SMASH"
local param = "BATTLE_ATTACKPARAM_ABILITY_HEAVY_SMASH"
local phases = {}
local charging = false
EStatusEffectCHARGE_TIME = 20
state.charges = {["2-1"] = {revision=1, skill=charge}}
steamActors["2-1"].nativeSkills = {[charge]={parameter=param}}
sys_info.BATTLE_ACTIVE_UNIT = "caster"
delayedInfo, opponentHp = {AbilityId=charge, AttackId=param}, 100
get(terminal,"send",function(lease, verb, report)
  assert(lease==state and verb=="engine_next" and report:match("@CH:R2%-1:1$"), report)
  reports = reports + 1
end)
assert(OnActiveAbility(true)==7 and deletedActor=="caster" and reports==2)
delayedInfo, state.charges, opponentHp = nil, nil, 100
function IsStatusEffectTriggered(name, status)
  assert(name=="caster" and status==EStatusEffectCHARGE_TIME)
  return charging
end
function GetStatusEffectCount(name) return name=="caster" and charging and 1 or 0 end
function GetBattleSequenceIndex() return 8 end
function GetBattleSequenceIndexCT(id) assert(id==param); return 9 end
function CheckAttackType() return {Type="Delay"} end
function BeginPlaySequenceCTForBattle(id) assert(id==charge); phases[#phases+1]="charge" end
function RegistDelayAbility(name)
  assert(name=="caster" and sys_info.ATTACK_COMMAND_USED==1)
  phases[#phases+1]="register"
  tp = tp-2
  charging = true
end
function AttachBattleCursorToActiveUnit() end
function BeginPlaySequenceForBattle() error("delayed skill released during registration") end
function CheckAndGoInterruptActionByActionEnd() phases[#phases+1]="interrupt" end
function CheckAfterAttackSequenceTrigger() end
function TriggerUnitActionEndEvent() phases[#phases+1]="end" end
get(execute,"send",function(_, verb, report)
  assert(verb=="native_result" and report:match("2%-1:100:100:3:1:") and report:match("@CH:S2%-1$"), report)
  assert(table.concat(phases,",")=="charge,register,interrupt,end")
  phases[#phases+1]="receipt"
  return true
end)
state.iceTest, state.active = true, "2-1"
reserved = tonumber(state.units["2-1"].cell:match("^%d+"))
tp = 3
execute(state,"caster",{Category=1,AttackParam=param,InfoGopId=charge},
  charge,state.units["2-1"].cell,false,{delayed=true},state)
assert(phases[5]=="receipt" and sys_info.BATTLE_UNIT_TURN_MOVED==1)
print("Heavy Smash runs the native charging sequence and registration before returning the receipt.")

local iceSkill = "BATTLE_ABILITY_ICE_MAGIC"
reserved = 9
setup.map.battlefield = {["8:6"]=true, ["8:7"]=true, ["9:7"]=true, ["9:8"]=true, ["10:7"]=true}
local froze = false
local sampled = {}
function CheckAttackType() return {Type="Instant"} end
function BeginPlaySequenceForBattle(name, _, _, id)
  assert(name=="caster" and id==iceSkill)
  froze = true
  tp = tp-2
end
function IsFreezing(x,y)
  local cell = x .. ":" .. y
  assert(froze and setup.map.battlefield[cell], cell)
  sampled[cell] = true
  return cell=="8:7" or cell=="9:8" or cell=="10:7"
end
function StartFreeze() error("the host must read native ice without creating it") end
function _retry() end
function CheckTrapAndSlipAfterAction() end
function DamageUnitsTrigger() end
function MissUnitsTrigger() end
function GetDamageInfo() end
function GetMissDamageInfo() end
local areaReported = false
get(execute,"send",function(_, verb, report)
  assert(verb=="native_result" and report:match("@8:7;9:8;10:7$"), report)
  areaReported = true
  return true
end)
tp = 3
execute(state,"caster",{Category=1,AttackParam="ICE_MAGIC",InfoGopId=iceSkill},
  iceSkill,"9:7",false,{terrain="ice_area"},state)
assert(areaReported and not sampled["8:6"] and sampled["9:7"] and tp==1)
print("Area ice reports only the valid tiles that the native engine froze after execution.")

iceSkill = "BATTLE_ABILITY_ICE_SPECIAL"
setup.map.battlefield["11:7"] = true
setup.map.battlefield["10:6"] = true
setup.map.battlefield["11:8"] = true
sampled, froze, areaReported = {}, false, false
function IsFreezing(x,y)
  local cell = x .. ":" .. y
  assert(froze and setup.map.battlefield[cell], cell)
  sampled[cell] = true
  return cell=="8:6" or cell=="11:7"
end
get(execute,"send",function(_, verb, report)
  assert(verb=="native_result" and report:match("@8:6;11:7$"), report)
  areaReported = true
  return true
end)
tp = 5
execute(state,"caster",{Category=1,AttackParam="ICE_SPECIAL",InfoGopId=iceSkill},
  iceSkill,"9:7",false,{terrain="ice_area",terrainRadius=2},state)
assert(areaReported and sampled["8:6"] and sampled["11:7"] and sampled["10:6"] and not sampled["11:8"])
print("Glacial Moon samples axial and diagonal radius-two tiles and excludes the next ring.")

do
  local oldReserved, oldOpponentHp, oldTp = reserved, opponentHp, tp
  local withFunds = get(OnActiveUnitPlayer, "withBattleFunds")
  local price, gold = 7500, 200
  local nativeDebit, tpDebit, hit, miss
  function GetGameMoney() return gold end
  function AddGameMoney(delta) gold = gold + delta end
  local function runGold(debit, spent, resolved, missed, expected)
    nativeDebit, tpDebit, hit, miss = debit, spent, resolved, missed
    local oldState = {active="2-1", revision=9, hostActions=true, battleFunds={5000,10000},
      units={["2-1"]={hp=100,cell="9:7"}, ["1-1"]={hp=100,cell="11:7"}}}
    tp, opponentHp, reserved = 5, 100, 11
    get(execute, "send", function(_, verb, report)
      assert(verb==expected and gold==200, verb)
      if report then
        assert(report:match("@G:2:10000:2500$"), report)
        assert(report:find("100:100:5:1:9:7", 1, true), report)
      end
      queued = verb
      return true
    end)
    queued = nil
    withFunds(function(lease, caster, scope)
      execute(lease,caster,{Category=1,AttackParam="GOLD",InfoGopId="GOLD"},"GOLD","11:7",false,
        {fundsCost=price,tpCost=4},lease,nil,true,scope)
    end,oldState,"caster",10000)
    assert(queued==expected and gold==200)
  end
  function BeginPlaySequenceForBattle()
    assert(gold==10000)
    AddGameMoney(-nativeDebit)
    tp = tp - tpDebit
    if hit then opponentHp = 60 end
  end
  function GetDamageInfo() return hit and {opponent=40} or {} end
  function GetMissDamageInfo() return miss and {opponent=true} or {} end
  runGold(price,4,true,false,"native_result")
  runGold(0,4,true,false,"native_result")
  runGold(0,4,false,true,"native_result")
  runGold(0,0,true,false,"native_abort")
  runGold(0,4,false,false,"native_abort")
  runGold(500,4,true,false,"native_abort")
  function GetDamageInfo() end
  function GetMissDamageInfo() end
  reserved, opponentHp, tp = oldReserved, oldOpponentHp, oldTp
end
print("Remote Gold Rush settles verified hits or misses once and rejects missing TP, outcomes, or partial debits.")

local stardust = "BATTLE_ABILITY_STARDUST"
local applied, chargeOnOpponent = false, true
state.statusBridge = true
state.charges = {["1-1"] = {revision=1, skill=charge}}
function IsStatusEffectTriggered(name, status)
  assert(status==EStatusEffectCHARGE_TIME)
  return name=="opponent" and chargeOnOpponent
end
function GetStatusEffectCount(query)
  if query=="@Q:" then return -1 end
  if query=="opponent" then return (chargeOnOpponent or applied) and 1 or 0 end
  if applied and query=="@LA0:opponent" then return 2 end
  if applied and (query=="@LA1:opponent" or query=="@F1:BATTLE_STATUSEFFECT_PARALYSIS") then return 873 end
  if applied and query=="@QA:opponent:caster" then return 1 end
  return 0
end
function BeginPlaySequenceForBattle(name, _, _, id)
  assert(name=="caster" and id==stardust)
  chargeOnOpponent, applied = false, true
  tp = tp-3
end
get(execute,"send",function(_, verb, report)
  assert(verb=="native_result" and report:match("@S:X;1%-1:A2A021;2%-1:%-;2%-2:%-@CH:C1%-1:1$"), report)
  queued = verb
  return true
end)
tp, queued = 4, nil
execute(state,"caster",{Category=1,AttackParam="STARDUST",InfoGopId=stardust},
  stardust,"9:7",false,{status="A"},state)
assert(queued=="native_result" and tp==1 and not chargeOnOpponent)
state.statusBridge = false
state.charges = nil
print("Host settles a new Paralysis slot and the simultaneous loss of a native charge.")

local fireSkill = "BATTLE_ABILITY_FIRE_MAGIC"
state.terrainBridge = true
local burned = false
function BeginPlaySequenceForBattle(name, _, _, id)
  assert(name=="caster" and id==fireSkill)
  burned = true
  tp = tp-2
end
function IsBurning(x,y)
  assert(burned and setup.map.battlefield[x .. ":" .. y])
  return x==8 and y==7 or x==9 and y==8 or x==10 and y==7
end
function StartFire() error("the host must read native fire without creating it") end
function IsFreezing(x, y)
  if x == 40000 and y == 2 then return false end
  if x == 40000 and y == 0 then return true end
  if x >= 20000 then
    assert(burned and x == 20009 and y == 7)
    return true
  end
  assert(x >= 10000 and setup.map.battlefield[(x - 10000) .. ":" .. y])
  return not burned and x == 10009 and y == 7
end
local fireReported = false
get(execute,"send",function(_, verb, report)
  assert(verb=="native_result" and report:match("@8:7;9:8;10:7@9:7$"), report)
  fireReported = true
  return true
end)
tp = 3
execute(state,"caster",{Category=1,AttackParam="FIRE_MAGIC",InfoGopId=fireSkill},
  fireSkill,"9:7",false,{terrain="fire_area"},state)
assert(fireReported and tp==1)
print("Area fire reports native ignition separately from a tile that changed from snow to puddle.")

local net = "BATTLE_ABILITY_NET_LAUNCHER"
local outcomes = {}
state.terrainBridge = false
reserved = 11
opponentHp = 100
function BeginPlaySequenceForBattle(_, _, _, id)
  assert(id==net)
  tp = tp-1
end
function log(line)
  if line:find("Steam PvP native delay outcome", 1, true) then
    outcomes[#outcomes+1] = line
  end
end
get(execute,"send",function(_, verb, report)
  assert(verb=="native_result" and report:find("1-1:100:100:2:2:", 1, true))
  return true
end)
for _, outcome in ipairs({"hit", "miss", "missing"}) do
  function GetDamageInfo() return outcome=="hit" and {opponent={DamagedPoint=0}} or nil end
  function GetMissDamageInfo() return outcome=="miss" and {opponent={DamagedPoint=0}} or nil end
  tp = 3
  execute(state,"caster",{Category=1,AttackParam="SWAP",InfoGopId=net},
    net,"11:7",false,{delaysTurn=true},state)
  assert(tp==2)
  local expected = "target=1-1 rev=1 hit="..tostring(outcome=="hit").." miss="..tostring(outcome=="miss")
  assert(outcomes[#outcomes]:find(expected, 1, true))
end
assert(#outcomes==3)
print("Delay diagnostics distinguish a zero-damage hit, a miss, and missing evidence.")

local haste = "BATTLE_ABILITY_ACCELERATION"
local hasteParam = "BATTLE_ATTACKPARAM_ABILITY_ACCELERATION"
steamActors["2-1"].nativeSkills = {[haste]={remote=true, commandId=haste, parameter=hasteParam, buffSync=true}}
ATK_CAT_ABILITY = 1
local phase, executed = 0, false
local commit = false
function OnStartUnitAction() assert(phase==0); phase=1 end
function AttachBattleCursorToActiveUnit() assert(phase==1); phase=2 end
function SetCurrentAttackCommand() assert(phase==2); phase=3 end
function ChangeBattleUnitAttackMode(category, key) assert(phase==3 and category==1 and key==haste); phase=4 end
function MoveBattleCursor(x,y) assert(phase==4 and x==10 and y==7); phase=5 end
function Wait(seconds) if phase==5 then assert(seconds==0.4); phase=6 end end
function GetBattleCursorMapCoordinate() return {X=10,Y=7} end
function DecideAITarget() assert(phase==6); phase=7; return 0 end
function PeekMessage() if commit then return "NO_OPTIONAL_EFFECT" end end
function OnStartLastAction() assert(phase==7); phase=8 end
function GetCurrentAttackCommand() return {Category=1, AttackParam=hasteParam, InfoGopId=haste} end
get(run,"executeNativeAttack",function(_,_,_,key,target,_,_,_,_,started)
  assert(phase==8 and key==haste and target=="10:7" and started)
  executed=true
end)
get(run,"send",function(_, verb) assert(verb=="native_reject"); queued=verb end)
state.remote, state.optionalTargets, state.actionsLeft = haste.."@10:7", true, 1
reserved, queued = 9, nil
run(state, "caster")
assert(not executed and queued=="native_reject")
phase, reserved, commit = 0, 10, true
run(state, "caster")
assert(executed)
haste, hasteParam = "BATTLE_ABILITY_STICKY_BOMB", "BATTLE_ATTACKPARAM_ABILITY_STICKY_BOMB"
steamActors["2-1"].nativeSkills[haste] = {remote=true, commandId=haste, parameter=hasteParam, buffSync=true}
state.remote = haste.."@10:7"
phase, executed = 0, false
run(state, "caster")
assert(executed)
haste, hasteParam = "BATTLE_ABILITY_BLIND_ARROW", "BATTLE_ATTACKPARAM_ABILITY_BLIND_ARROW"
steamActors["2-1"].nativeSkills[haste] = {remote=true, commandId=haste, parameter=hasteParam, status="B"}
state.remote = haste.."@10:7"
phase, executed = 0, false
run(state, "caster")
assert(executed)
print("Attribute and status skills start their native action before target selection and still require the committed target.")
"""


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
    source = (MOD / "src/steam_match.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"],
                   input=(LUA + source + LUA_CHECK).encode("utf-8"), check=True)
