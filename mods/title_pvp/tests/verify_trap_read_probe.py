"""Check the isolated PE patch, native trap reader and Lua log adapter."""

import ctypes
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch


MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path.insert(0, str(MOD))

import optional_host
import terrain_lab
import trap_read_lab


def verify_pe():
    stock = ROOT.parent / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain_lab.EXE
    stock_data = stock.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        for mode, host_confirmation in (("title-pvp", True), ("title-pvp-peer", False)):
            exe = Path(tmp) / "pvp_lab" / mode / "runtime" / stock.relative_to(ROOT.parent)
            exe.parent.mkdir(parents=True)
            shutil.copyfile(stock, exe)
            if host_confirmation:
                optional_host.patch_lab_copy(exe)
            trap_read_lab.patch_lab_copy(exe, optional_host=host_confirmation)
            trap_read_lab.verify_trap_read_bridge(exe, optional_host=host_confirmation)
            assert stock.read_bytes() == stock_data
        try:
            trap_read_lab.verify_trap_read_bridge(exe, optional_host=True)
        except ValueError:
            pass
        else:
            raise AssertionError("Guest executable accepted as an optional-confirmation host")


def verify_native_reader():
    """Execute the emitted adapter against synthetic native structs on Win64."""
    trap = ctypes.create_string_buffer(0xB1)
    manager = 21
    present = True
    lookups = []
    owner_key = 0x100000002
    struct.pack_into("<Q", trap, 0x54, owner_key)
    c_address = ctypes.c_void_p
    c_int = ctypes.c_int
    c_string = ctypes.c_char_p

    @ctypes.WINFUNCTYPE(c_int, c_string)
    def stock(label):
        return 17 if label == b"stock actor" else 0

    @ctypes.WINFUNCTYPE(c_address)
    def get_manager():
        return manager

    @ctypes.WINFUNCTYPE(c_address, c_address, c_int, c_int)
    def find_trap(received_manager, x, y):
        lookups.append((received_manager, x, y))
        return ctypes.addressof(trap) if present and (x, y) == (11, 10) else None

    @ctypes.WINFUNCTYPE(None, c_address, c_string, c_int)
    def find_name(output, label, mode):
        if mode == 0:
            ctypes.c_uint64.from_address(output).value = {b"P020_1": owner_key, b"P009": 5}.get(label, 0)

    callbacks = {"STOCK_CHECK": stock, "GET_MANAGER": get_manager,
                 "FIND_TRAP": find_trap, "FIND_NAME": find_name}
    destinations = {name: trap_read_lab.STUB + 0x200 + index * 16 for index, name in enumerate(callbacks)}
    with patch.multiple(trap_read_lab, **destinations):
        _, (_, _, executable_code) = trap_read_lab.patches()

    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualAlloc.restype = c_address
    kernel.VirtualFree.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32)
    address = kernel.VirtualAlloc(None, 0x1000, 0x3000, 0x40)
    assert address
    try:
        ctypes.memmove(address, executable_code, len(executable_code))
        for name, destination in destinations.items():
            callback_address = ctypes.cast(callbacks[name], c_address).value
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", callback_address)
            ctypes.memmove(address + destination - trap_read_lab.STUB, jump, len(jump))
        read = ctypes.WINFUNCTYPE(c_int, c_string)(address)
        assert read(b"stock actor") == 17
        assert read(b"@T:") == -27120
        assert read(b"@T:01101") == -2
        assert read(b"@T:256010") == -2
        assert read(b"@T:011010:") == -2
        assert read(b"@T:011010:P-020") == -2
        assert read(b"@T:011010:" + b"A" * 65) == -2
        assert lookups == []
        assert read(b"@T:011010") == 0
        trap[0x30], trap[0x3C], trap[0x3D] = b"\x01", b"\x07", b"\x01"
        assert read(b"@T:011010:P020_1") == 1 + (7 << 8) + (1 << 16)
        assert read(b"@T:011010:P009") == -4
        assert read(b"@T:011010:UNKNOWN") == -4
        trap[0xB0] = b"\x01"
        assert read(b"@T:011010:P020_1") == 1 + (7 << 8) + (1 << 16) + (1 << 24)
        present = False
        assert read(b"@T:011010:P020_1") == -1
        assert all(entry == (21, 11, 10) for entry in lookups)
        manager = None
        assert read(b"@T:011010") == -3
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


def verify_lua():
    setup = """
local setup, TSModTitlePvPActive = {}, true
local messages, value, owner = {}, -1, "P009"
local function log(message) messages[#messages + 1] = message end
local function readLine() return "trace" end
function CheckTrapOnMap(query)
  if query == "@T:" then return -27120 end
  if query == "@T:011010" then return value end
  if query == "@T:011010:" .. owner then return value end
  return -4
end
function GetAttackTargetCoordinate() return {X=11, Y=10} end
function GetAbilityTrapInfo()
  return {directionTrapObjectName="PREVIEW", spawnTrapObjectName="FORMAL",
    trapActiveParamName="ACTIVATION", abilityGopId="ABILITY"}
end
function BeginPlaySequenceForBattle(actor, _, _, skill)
  owner = actor
  value = skill == "BATTLE_ABILITY_BOOBY_TRAP" and 0 or 1 + 7 * 256 + 65536
  return 123, nil, skill
end
function WaitActorPathMoving()
  value = value + 16777216
end
function activationTrap() return 1 end
function OnPreStartActiveUnitCommandSelect() return true end
function OnEndActiveUnitTurn() value = -1 end
"""
    checks = r"""
assert(fieldTrapProbe.install())
local a, b, c = BeginPlaySequenceForBattle("P009", 4, 1, "BATTLE_ABILITY_BOOBY_TRAP")
assert(a == 123 and b == nil and c == "BATTLE_ABILITY_BOOBY_TRAP")
local entry = assert(fieldTrapProbe.read(11, 10, "P009"))
assert(entry.x == 11 and entry.y == 10 and entry.kind == "damage" and entry.direction == 0)
assert(entry.side == 0 and entry.owner == "P009" and entry.triggered == false)
local _, reason = fieldTrapProbe.read(11, 10, "P020")
assert(reason == "owner-mismatch")
BeginPlaySequenceForBattle("P020", 169, 1, "BATTLE_ABILITY_SPRINGBOARD")
WaitActorPathMoving()
assert(activationTrap() == 1)
assert(OnPreStartActiveUnitCommandSelect())
OnEndActiveUnitTurn()
local removed, removedReason = fieldTrapProbe.read(11, 10, "P020")
assert(removed == false and removedReason == "absent")
local logs = table.concat(messages, "\n")
assert(logs:find("PvP trap setup skill=BATTLE_ABILITY_SPRINGBOARD preview=PREVIEW object=FORMAL activation=ACTIVATION ability=ABILITY", 1, true))
assert(logs:find("phase=after-cast cell=11:10 kind=damage direction=0 side=0 owner=P009 triggered=false", 1, true))
assert(logs:find("phase=after-cast cell=11:10 kind=spring direction=7 side=1 owner=P020 triggered=false", 1, true))
assert(logs:find("phase=after-path cell=11:10 kind=spring direction=7 side=1 owner=P020 triggered=true", 1, true))
assert(logs:find("phase=after-turn-start cell=11:10 kind=spring", 1, true))
assert(logs:find("phase=after-handoff cell=11:10 result=absent expectedOwner=P020", 1, true))
"""
    source = (MOD / "src" / "field_trap_probe.lua").read_text(encoding="utf-8")
    scenario = f"""
local environment = setmetatable({{}}, {{__index = _G}})
local script = assert(loadstring([==[{setup}{source}{checks}]==]))
setfenv(script, environment)()
"""
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"],
                   input=scenario, text=True, check=True)


if __name__ == "__main__":
    verify_pe()
    verify_native_reader()
    verify_lua()
    print("Trap read probe passed isolated executable, Win64 callback and Lua observation checks.")
