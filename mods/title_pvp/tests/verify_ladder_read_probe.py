"""Exercise the ladder reader on the stock PE, synthetic Win64 data, and Lua."""

import ctypes
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch


MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path.insert(0, str(MOD))

import ladder_read_lab as ladder
import optional_host
import terrain_lab
import trap_read_lab
import turret_read_lab


def expect_rejected(operation):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError("Accepted an unsupported executable or path")


def verify_pe():
    stock = ROOT.parent / "TRIANGLE_STRATEGY/Binaries/Win64" / terrain_lab.EXE
    terrain_lab.verify_stock(stock.read_bytes())
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        expect_rejected(lambda: ladder.patch_lab_copy(Path(tmp) / terrain_lab.EXE))
        for mode, confirmation in (("title-pvp", True), ("title-pvp-peer", False)):
            exe = Path(tmp) / "pvp_lab" / mode / "runtime" / stock.relative_to(ROOT.parent)
            exe.parent.mkdir(parents=True)
            os.link(stock, exe)
            if confirmation:
                optional_host.patch_lab_copy(exe)
                trap_read_lab.patch_lab_copy(exe, optional_host=True)
                turret_read_lab.patch_lab_copy(exe, optional_host=True, trap_read=True)
                expect_rejected(lambda: ladder.patch_lab_copy(exe, optional_host=True, trap_read=True))
            flags = dict(optional_host=confirmation, trap_read=confirmation, turret_read=confirmation)
            ladder.patch_lab_copy(exe, **flags)
            ladder.verify_ladder_read_bridge(exe, **flags)
            assert not exe.samefile(stock)
        terrain_lab.verify_stock(stock.read_bytes())


def verify_native_reader():
    pointer = ctypes.c_void_p
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_char_p)
    manager = ctypes.create_string_buffer(0x80)
    actor = ctypes.create_string_buffer(0x10)
    active = False
    struct.pack_into("<i", actor, 0x0C, 497)

    records = [ctypes.create_string_buffer(0x60) for _ in range(3)]
    members = [(pointer * 2)() for _ in records]
    for index, record in enumerate(records):
        struct.pack_into("<i", record, 0x0C, 101 + index)
        struct.pack_into("<QB", record, 0x28, ctypes.addressof(actor) if index != 2 else 0, 1 if index != 1 else 2)
        struct.pack_into("<6ibb", record, 0x34, 14, -4, 2, 13, 5, -1, -18, 26)
        struct.pack_into("<ii", record, 0x58, -1 if index == 2 else 61 + index, 72 + index)
        members[index][0] = ctypes.addressof(record)
        struct.pack_into("<Qii", manager, 0x50 + index * 0x10, ctypes.addressof(members[index]), 1, 2)

    @callback
    def stock(label):
        return 17 if label == b"stock actor" else -1

    @ctypes.WINFUNCTYPE(pointer)
    def get_manager():
        return ctypes.addressof(manager) if active else None

    callbacks = {"STOCK_COUNT": stock, "GET_MANAGER": get_manager}
    destinations = {name: ladder.STUB + 0x200 + index * 16 for index, name in enumerate(callbacks)}
    with patch.multiple(ladder, **destinations):
        _, (_, _, code) = ladder.patches()

    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (pointer, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualAlloc.restype = pointer
    kernel.VirtualFree.argtypes = (pointer, ctypes.c_size_t, ctypes.c_uint32)
    address = kernel.VirtualAlloc(None, 0x1000, 0x3000, 0x40)
    assert address
    try:
        ctypes.memmove(address, code, len(code))
        for name, destination in destinations.items():
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", ctypes.cast(callbacks[name], pointer).value)
            ctypes.memmove(address + destination - ladder.STUB, jump, len(jump))
        query = callback(address)
        assert query(b"stock actor") == 17
        for forwarded in (None, b"@", b"@L", b"@T:"):
            assert query(forwarded) == -1
        assert query(b"@L:") == ladder.MARKER
        for malformed in (b"@L:0C", b"@L:1", b"@L:100", b"@L:10", b"@L:1640", b"@L:100Q", b"@L:10000", b"@L:1C0"):
            assert query(malformed) == ladder.INVALID
        assert query(b"@L:1C") == ladder.UNAVAILABLE
        active = True
        original = bytes(manager), [bytes(record) for record in records]
        assert [query(f"@L:{index}C".encode()) for index in range(1, 4)] == [1, 1, 1]
        assert [query(f"@L:100{field}".encode()) for field in "0123456789IOT"] == [
            14, -4, 2, 13, 5, -1, -18, 26, 61, 72, 101, 497, 1,
        ]
        assert query(b"@L:200T") == 2 and query(b"@L:200I") == 102
        assert query(b"@L:3008") == -1 and query(b"@L:300O") == ladder.ABSENT
        assert query(b"@L:101I") == ladder.ABSENT
        assert (bytes(manager), [bytes(record) for record in records]) == original
        struct.pack_into("<Qii", manager, 0x50, ctypes.addressof(members[0]), 2, 2)
        assert query(b"@L:101I") == ladder.ABSENT
        for count, capacity in ((-1, 2), (65, 65), (2, 1), (1, -1)):
            struct.pack_into("<Qii", manager, 0x50, 0, count, capacity)
            assert query(b"@L:1C") == ladder.LAYOUT
        struct.pack_into("<Qii", manager, 0x50, 0, 1, 1)
        assert query(b"@L:1C") == ladder.LAYOUT and query(b"@L:100I") == ladder.LAYOUT
        struct.pack_into("<Qii", manager, 0x50, 0, 0, 0)
        assert query(b"@L:1C") == 0 and query(b"@L:100I") == ladder.ABSENT
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


def verify_lua():
    setup = r"""
local setup, TSModTitlePvPActive = {}, true
local function readLine() return "trace" end
local messages, registry, nextId = {}, {{}, {}, {}}, 0
local function log(message) messages[#messages + 1] = message end
function GetStatusEffectCount(query)
  if query == "@L:" then return -27122 end
  local kind, slot, field = query:match("^@L:(%d)(%d%d)(.)$")
  if not kind then return #registry[tonumber(query:match("^@L:(%d)C$"))] end
  local row = registry[tonumber(kind)][tonumber(slot) + 1]
  return row and row[field] or -20001
end
function BeginPlaySequenceForBattle(actor, sequence, category, skill)
  local kind = ({LADDER = 1, LADDER_2 = 2})[skill:match("BATTLE_ABILITY_(.+)")]
  if not kind then return false, nil, "ignored" end
  nextId = nextId + 1
  registry[3] = registry[kind]
  registry[kind] = {{I = nextId, O = 99 + nextId, T = kind,
    ["0"] = 14, ["1"] = 4, ["2"] = 0, ["3"] = 13, ["4"] = 4, ["5"] = 0,
    ["6"] = -18, ["7"] = 26, ["8"] = -1, ["9"] = 62}}
  return 0, nil, "cast"
end
function TriggerUnitMoveEndEvent() return nil, 10 end
function CheckAndGoInterruptActionByTurnEnd() registry[3] = {}; return "turn" end
"""
    checks = r"""
assert(fieldLadderReadProbe.install())
local function cast(skill)
  local result, missing, sentinel = BeginPlaySequenceForBattle("Jens", 0, 1, "BATTLE_ABILITY_" .. skill)
  assert(result == 0 and missing == nil and sentinel == "cast")
end
local accepted, _, sentinel = BeginPlaySequenceForBattle("Jens", 0, 1, "BATTLE_ABILITY_OTHER")
assert(accepted == false and sentinel == "ignored" and #messages == 1)
cast("LADDER")
cast("LADDER_2")
cast("LADDER")
local rows = fieldLadderReadProbe.read()
assert(rows[1].entries[1].I == 3 and rows[2].entries[1].I == 2 and rows[3].entries[1].I == 1)
assert(rows[1].entries[1]["8"] == -1 and #messages == 7)
local _, movement = TriggerUnitMoveEndEvent()
assert(movement == 10 and #messages == 7)
assert(CheckAndGoInterruptActionByTurnEnd() == "turn" and #messages == 8)
assert(#fieldLadderReadProbe.read()[3].entries == 0)
assert(messages[2]:find("phase=before-cast skill=BATTLE_ABILITY_LADDER actor=Jens type1=0[] type2=0[] deferred=0[]", 1, true))
assert(messages[3]:find("endpoints=14:4:0->13:4:0 heights=-18:26 warpIds=-1:62", 1, true))
assert(messages[7]:find("deferred=1[slot=0 id=1", 1, true))
assert(messages[8]:find("phase=turn-end", 1, true) and messages[8]:find("deferred=0[]", 1, true))
"""
    source = (MOD / "src/field_ladder_read_probe.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"], input=setup + source + checks, text=True, check=True)


if __name__ == "__main__":
    verify_pe()
    verify_native_reader()
    verify_lua()
    print("Ladder read probe passed isolated executable, Win64 callback and Lua observation checks.")
