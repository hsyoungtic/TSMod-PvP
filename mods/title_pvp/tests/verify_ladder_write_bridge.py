"""Check the isolated ladder write bridge with synthetic Win64 stock calls."""

import ctypes
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch

from verify_ladder_read_probe import MOD, ROOT, expect_rejected

sys.path.insert(0, str(MOD))
import ladder_read_lab as ladder
import ladder_write_lab as write
import terrain_lab as terrain


def verify_pe():
    stock = ROOT.parent / "TRIANGLE_STRATEGY/Binaries/Win64" / terrain.EXE
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        for mode in ("title-pvp", "title-pvp-peer"):
            exe = Path(folder) / "pvp_lab" / mode / "runtime" / stock.relative_to(ROOT.parent)
            exe.parent.mkdir(parents=True)
            os.link(stock, exe)
            expect_rejected(lambda: write.patch_lab_copy(exe))
            ladder.patch_lab_copy(exe)
            if mode == "title-pvp":
                expect_rejected(lambda: write.patch_lab_copy(exe))
                continue
            write.patch_lab_copy(exe)
            write.verify_ladder_write_bridge(exe)
            assert not exe.samefile(stock)
    terrain.verify_stock(stock.read_bytes())


def verify_native_writer():
    pointer = ctypes.c_void_p
    uint = ctypes.c_uint32
    value = ctypes.c_uint64
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_char_p)
    coordinate = ctypes.POINTER(ctypes.c_int * 3)
    manager = ctypes.create_string_buffer(0x80)
    actor = ctypes.create_string_buffer(0x10)
    members = [(pointer * 1)() for _ in range(2)]
    records = [ctypes.create_string_buffer(0x80) for _ in range(2)]
    points = {(15, 2, 0): 24, (15, 3, 0): 18, (14, 4, 0): 18, (13, 4, 0): 26,
              (14, 3, 0): 18, (14, 2, 0): 25, (16, 3, 0): 19}
    tiles = {point: ctypes.create_string_buffer(0xF8) for point in points}
    links = {point: ctypes.create_string_buffer(0x50) for point in points}
    active = {}
    calls = []
    failures = []
    bad_actor = False
    leave_link = False
    sequence = 0
    for point, height in points.items():
        struct.pack_into("<b", tiles[point], 0, height)
    struct.pack_into("<Q", manager, 0x28, ctypes.addressof(manager))
    tags = {b"BATTLE_LADDER": 101, b"BATTLE_LADDER_2": 102,
            b"AbilityLadder": 201, b"AbilityLadder2": 202}

    def write_link(point, other, identity):
        tile, edge = tiles[point], links[point]
        struct.pack_into("<Qii", tile, 0x40, ctypes.addressof(edge), 1, 1)
        struct.pack_into("<i", tile, 0x78, 0)
        struct.pack_into("<i", tile, 0x88, 1)
        struct.pack_into("<i4xB3x4i", edge, 0, identity, 3, *other, 200)
        struct.pack_into("<i", edge, 0x48, -1)

    @callback
    def fallback(label):
        return 17 if label == b"@L:1C" else -1

    @ctypes.WINFUNCTYPE(pointer, coordinate)
    def map_tile(location):
        point = tuple(location.contents)
        return ctypes.addressof(tiles[point]) if point in tiles else missing_tile

    @ctypes.WINFUNCTYPE(pointer)
    def get_manager():
        return ctypes.addressof(manager)

    @ctypes.WINFUNCTYPE(pointer, pointer, coordinate, coordinate, uint)
    def find_ladder(native_manager, origin, target, kind):
        if native_manager != ctypes.addressof(manager):
            failures.append("lookup manager")
        edges = active.get(kind)
        if edges and {tuple(origin.contents), tuple(target.contents)} == set(edges):
            return ctypes.addressof(records[kind - 1])

    @ctypes.WINFUNCTYPE(pointer, ctypes.c_char_p)
    def find_actor(name):
        return ctypes.addressof(actor) if name == b"UNIT_MASTER_CH_P020" else None

    @ctypes.WINFUNCTYPE(pointer, pointer, ctypes.POINTER(value))
    def unit_name(native_actor, name):
        if native_actor != ctypes.addressof(actor):
            failures.append("source actor")
        name[0] = 0x100000301
        return ctypes.addressof(name.contents)

    @ctypes.WINFUNCTYPE(pointer, ctypes.POINTER(value), ctypes.c_char_p, uint)
    def find_name(name, label, mode):
        if mode != 0 or label not in tags:
            failures.append(("name lookup", mode, label))
        name[0] = tags.get(label, 0) | 0x100000000
        return ctypes.addressof(name.contents)

    @ctypes.WINFUNCTYPE(pointer, pointer, uint, coordinate, coordinate, value, value, value)
    def create_ladder(native_manager, kind, origin, target, asset, tag, source):
        nonlocal sequence
        if (native_manager, asset, tag, source) != (
                ctypes.addressof(manager), 0x100000064 + kind, 0x1000000C8 + kind, 0x100000301):
            failures.append(("stock constructor", native_manager, kind, asset, tag, source))
        ends = tuple(origin.contents), tuple(target.contents)
        calls.append(("create", kind, ends))
        record = records[kind - 1]
        sequence += 2
        struct.pack_into("<QB", record, 0x28, 0 if bad_actor else ctypes.addressof(actor), kind)
        struct.pack_into("<6i", record, 0x34, *ends[0], *ends[1])
        struct.pack_into("<ii", record, 0x58, sequence - 1, sequence)
        write_link(*ends, sequence - 1)
        write_link(*reversed(ends), sequence)
        if not bad_actor:
            active[kind] = ends
            members[kind - 1][0] = ctypes.addressof(record)
            struct.pack_into("<Qii", manager, 0x40 + kind * 0x10, ctypes.addressof(members[kind - 1]), 1, 1)
        return ctypes.addressof(record)

    @ctypes.WINFUNCTYPE(None, pointer)
    def remove_links(record_address):
        record = ctypes.string_at(record_address, 0x80)
        origin = struct.unpack_from("<3i", record, 0x34)
        target = struct.unpack_from("<3i", record, 0x40)
        struct.pack_into("<i", tiles[origin], 0x48, 0)
        if not leave_link:
            struct.pack_into("<i", tiles[target], 0x48, 0)

    @ctypes.WINFUNCTYPE(ctypes.c_int, pointer, pointer)
    def remove_ladder(native_manager, record_address):
        if native_manager != ctypes.addressof(manager):
            failures.append("removal manager")
        kind = ctypes.string_at(record_address + 0x30, 1)[0]
        calls.append(("remove", kind, active.pop(kind)))
        remove_links(record_address)
        struct.pack_into("<i", manager, 0x48 + kind * 0x10, 0)
        return 0

    @ctypes.WINFUNCTYPE(pointer)
    def get_path_manager():
        return ctypes.addressof(manager)

    @ctypes.WINFUNCTYPE(None, pointer)
    def refresh_paths(native_manager):
        if native_manager != ctypes.addressof(manager):
            failures.append("refresh manager")
        calls.append(("refresh",))

    callbacks = {
        "FIND_LADDER": find_ladder, "FIND_ACTOR": find_actor, "ACTOR_UNIT_NAME": unit_name,
        "FIND_NAME": find_name, "CREATE_LADDER": create_ladder, "REMOVE_LADDER": remove_ladder,
        "REMOVE_LINKS": remove_links, "GET_PATH_MANAGER": get_path_manager, "REFRESH_PATHS": refresh_paths,
    }
    stub = write.STUB
    addresses = {name: stub + 0x800 + index * 16 for index, name in enumerate(callbacks)}
    endpoints = (fallback, map_tile, get_manager)
    fallback_rva, tile_rva, get_manager_rva = (stub + 0x900 + index * 16 for index in range(len(endpoints)))
    sentinel_rva = stub + 0xA00
    with patch.multiple(write, MISSING_TILE=sentinel_rva, **addresses), \
            patch.object(terrain, "MAP_TILE", tile_rva), patch.object(ladder, "GET_MANAGER", get_manager_rva):
        _, (_, _, code) = write.patches(fallback=fallback_rva)

    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (pointer, ctypes.c_size_t, uint, uint)
    kernel.VirtualAlloc.restype = pointer
    kernel.VirtualFree.argtypes = (pointer, ctypes.c_size_t, uint)
    address = kernel.VirtualAlloc(None, 0x1000, 0x3000, 0x40)
    assert address
    missing_tile = address + sentinel_rva - stub
    try:
        ctypes.memmove(address, code, len(code))
        destinations = [(addresses[name], function) for name, function in callbacks.items()]
        destinations.extend(zip((fallback_rva, tile_rva, get_manager_rva), endpoints))
        for rva, function in destinations:
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", ctypes.cast(function, pointer).value)
            ctypes.memmove(address + rva - stub, jump, len(jump))
        query = callback(address)
        assert query(None) == -1 and query(b"@L:1C") == 17
        assert query(b"@L?") == write.MARKER
        for malformed in (b"@L+", b"@L-0015002015003", b"@L-1015002015003:a", b"@L+1015002015003:",
                          b"@L+1015002015003:a/b", b"@L+1015002015003:" + b"a" * 65,
                          b"@L-1015002014003", b"@L-1014002014019", b"@L+1015003016003:UNIT_MASTER_CH_P020"):
            assert query(malformed) == ladder.INVALID, malformed
        assert query(b"@L+1015002015003:unknown") == ladder.UNAVAILABLE
        assert not calls
        actor_name = b":UNIT_MASTER_CH_P020"
        first, second, replacement = b"1015002015003", b"2014004013004", b"1014003014002"
        for ladder_id in (first, second):
            assert query(b"@L?" + ladder_id) == 0
            assert query(b"@L+" + ladder_id + actor_name) == 1
            assert query(b"@L?" + ladder_id) == 1
        assert query(b"@L+" + first + actor_name) == 1 and len(calls) == 4
        assert query(b"@L+" + replacement + actor_name) == ladder.LAYOUT
        assert query(b"@L-" + first) == 1
        assert query(b"@L-" + first) == 0 and query(b"@L?" + second) == 1
        assert query(b"@L+" + replacement + actor_name) == 1
        assert query(b"@L?" + replacement) == 1
        assert query(b"@L?1014002014003") == ladder.LAYOUT
        leave_link = True
        assert query(b"@L-" + replacement) == write.UNVERIFIED
        leave_link = False
        bad_actor = True
        assert query(b"@L+" + first + actor_name) == write.UNVERIFIED
        for point in ((15, 2, 0), (15, 3, 0)):
            assert struct.unpack_from("<i", tiles[point], 0x48)[0] == 0
        assert query(b"@L?" + second) == 1 and set(active) == {2}
        assert not failures, failures
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


def verify_lua():
    setup = r"""
local commands = {}
local rows = {{count = 1, entries = {{T = 1, I = 2, O = 3, ["0"] = 15, ["1"] = 2, ["2"] = 0,
  ["3"] = 15, ["4"] = 3, ["5"] = 0, ["8"] = 4, ["9"] = 5}}}, {count = 0}, {count = 0}}
local fieldLadderReadProbe = {read = function() return rows end}
local function GetStatusEffectCount(command)
  if command == "@L?" then return -27132 end
  commands[#commands + 1] = command
  if command == "@L-1015002015003" then return -20005 end
  return 1
end
"""
    checks = r"""
assert(fieldLadderReplica.available())
local objects = fieldLadderReplica.read()
local one = objects.BATTLE_LADDER
assert(one.cell == "15:2" and one.endpoint == "15:3" and not objects.BATTLE_LADDER_2)
assert(commands[1] == "@L?1015002015003")
assert(not fieldLadderReplica.create(one, "foreign:name") and #commands == 1)
local two = {template = "BATTLE_LADDER_2", cell = "14:4", endpoint = "13:4"}
assert(fieldLadderReplica.create(two, "UNIT_MASTER_CH_P020"))
assert(commands[2] == "@L+2014004013004:UNIT_MASTER_CH_P020")
assert(fieldLadderReplica.remove(two) and commands[3] == "@L-2014004013004")
assert(not fieldLadderReplica.remove(one) and commands[4] == "@L-1015002015003")
assert(not fieldLadderReplica.available() and fieldLadderReplica.read() == nil)
assert(not fieldLadderReplica.create(two, "UNIT_MASTER_CH_P020") and #commands == 4)
"""
    source = (MOD / "src/field_ladder_replica.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"], input=setup + source + checks, text=True, check=True)


if __name__ == "__main__":
    verify_native_writer()
    verify_lua()
    verify_pe()
    print("Ladder write bridge passed simulated Win64 calls, Lua reconciliation and isolated PE checks.")
