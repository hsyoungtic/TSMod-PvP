"""Exercise the production Lua buff reconciler with repeated room snapshots."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
MOD = Path(__file__).resolve().parents[1]

SETUP = """
local setup = {steam = "abcdefabcdef", seat = 1}
local steamActors = {["1-2"] = {name = "recipient"}}
local calls = {}
TSModTitlePvPActive = true
function log() end
function AddBuffDebuffToUnit(actor, attack)
  assert(actor == "recipient")
  calls[#calls + 1] = attack
end
"""

CHECK = """
local function upvalue(fn, expected)
  for index = 1, 80 do
    local name, value = debug.getupvalue(fn, index)
    if name == expected then return value end
  end
  error("Missing upvalue " .. expected)
end
local render = upvalue(OnActiveUnitPlayer, "render")
local sync = upvalue(render, "syncBulwark")
local nativeReceipts = upvalue(sync, "nativeBulwarkReceipts")
local key = "1-2"
local state = {iceTest = true, units = {[key] = {hp = 100}}, bulwark = {}}
local function cast(id, turns) state.bulwark[key] = {cast = id, turns = turns} end
local function expire() state.bulwark[key] = nil end
local apply = "BATTLE_ATTACKPARAM_ABILITY_DEFFENCE_MEASURE"
local clear = "BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL"

cast(42, 3)
sync(state)
for remaining = 3, 1, -1 do
  cast(42, remaining)
  for _ = 1, 8 do sync(state) end
end
assert(#calls == 1 and calls[1] == apply)
cast(43, 3)
sync(state)
sync(state)
assert(#calls == 2 and calls[2] == apply)
expire()
sync(state)
sync(state)
assert(#calls == 3 and calls[3] == clear)

nativeReceipts[key] = 60
cast(60, 3)
sync(state)
cast(60, 1)
sync(state)
assert(#calls == 3)
expire()
sync(state)
sync(state)
assert(#calls == 4 and calls[4] == clear)
state.hostActions = true
cast(61, 3)
sync(state)
expire()
sync(state)
assert(#calls == 4)
setup.seat = 2
cast(61, 3)
sync(state)
expire()
sync(state)
assert(#calls == 6 and calls[5] == apply and calls[6] == clear)
print("The authoritative host never applies or clears mirrored buffs; the receiver applies once per cast.")
"""

if __name__ == "__main__":
    lua = (MOD / "src" / "steam_match.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=(SETUP + lua + CHECK).encode("utf-8"), check=True)
