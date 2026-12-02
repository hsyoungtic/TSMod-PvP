"""Check the turret bridge against the stock PE and isolated callbacks."""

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
import turret_read_lab
import turret_replica_lab


def verify_pe():
    stock = ROOT.parent / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain_lab.EXE
    stock_data = stock.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        wrong_path = Path(tmp) / terrain_lab.EXE
        try:
            turret_read_lab.patch_lab_copy(wrong_path)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted a path outside the lab")
        for mode, confirmation, trap in (
            ("title-pvp", True, True),
            ("title-pvp-peer", False, False),
        ):
            exe = Path(tmp) / "pvp_lab" / mode / "runtime" / stock.relative_to(ROOT.parent)
            exe.parent.mkdir(parents=True)
            shutil.copyfile(stock, exe)
            if confirmation:
                optional_host.patch_lab_copy(exe)
            if trap:
                trap_read_lab.patch_lab_copy(exe, optional_host=confirmation)
                try:
                    turret_read_lab.patch_lab_copy(exe, optional_host=confirmation)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Accepted an undeclared executable change")
            turret_read_lab.patch_lab_copy(exe, optional_host=confirmation, trap_read=trap)
            turret_read_lab.verify_turret_read_bridge(exe, optional_host=confirmation, trap_read=trap)
        assert stock.read_bytes() == stock_data


def verify_native_reader():
    c_address = ctypes.c_void_p
    c_int = ctypes.c_int
    c_string = ctypes.c_char_p
    turret = ctypes.create_string_buffer(0x2B0)
    moved_turret = ctypes.create_string_buffer(0x2B0)
    root = ctypes.create_string_buffer(0x1DC)
    manager = ctypes.create_string_buffer(0x50)
    actor_vtable = (c_address * 10)()
    attributes_vtable = (c_address * 23)()
    attributes = ctypes.create_string_buffer(0x410)
    struct.pack_into("<Q", attributes, 0, ctypes.addressof(attributes_vtable))
    attribute_refs = (c_int * 4)(0, 0, 1, 1)
    members = (c_address * 2)()
    active = False
    conversions = []

    def set_members(*entries):
        for index, entry in enumerate(entries):
            members[index] = ctypes.addressof(entry) if entry is not None else None
        struct.pack_into("<Qii", manager, 0x40, ctypes.addressof(members), len(entries), len(members))

    struct.pack_into("<i", turret, 0x0C, 41523)
    struct.pack_into("<i", moved_turret, 0x0C, 42332)
    struct.pack_into("<Q", turret, 0x130, ctypes.addressof(root))
    struct.pack_into("<Q", turret, 0x220, ctypes.addressof(actor_vtable))
    struct.pack_into("<iii", turret, 0x2A0, 2, 1, 7)
    struct.pack_into("<fff", root, 0x1D0, 237.5, 487.5, 11)
    manager[0x38] = b"\x01"

    @ctypes.WINFUNCTYPE(c_int, c_string)
    def stock(label):
        return 17 if label == b"stock actor" else -1

    @ctypes.WINFUNCTYPE(c_address)
    def get_manager():
        return ctypes.addressof(manager) if active else None

    @ctypes.WINFUNCTYPE(c_address, c_address, c_address, c_address)
    def world_to_grid(output, _, position):
        world = (ctypes.c_float * 3).from_address(position)
        conversions.append(tuple(world))
        grid = (c_int * 3).from_address(output)
        grid[0], grid[1], grid[2] = int(world[0] / 25), int(world[1] / 25), 0
        return output

    @ctypes.WINFUNCTYPE(c_address, c_address, c_address)
    def get_attributes(_, output):
        pair = (c_address * 2).from_address(output)
        pair[0], pair[1] = ctypes.addressof(attributes), ctypes.addressof(attribute_refs)
        attribute_refs[2] += 1
        return output

    @ctypes.WINFUNCTYPE(c_int, c_address)
    def get_hp(_):
        return 511

    @ctypes.WINFUNCTYPE(None, c_address, c_int)
    def set_camp(address, camp):
        ctypes.c_uint8.from_address(address + 0x40E).value = camp

    @ctypes.WINFUNCTYPE(None, c_address, c_int)
    def set_faction(address, faction):
        ctypes.c_uint8.from_address(address + 0x104).value = faction

    @ctypes.WINFUNCTYPE(c_int, c_address)
    def get_team(address):
        return ctypes.c_uint8.from_address(address + 0x104).value - 1

    actor_vtable[0x48 // 8] = ctypes.cast(get_attributes, c_address).value
    attributes_vtable[0xB0 // 8] = ctypes.cast(get_hp, c_address).value
    callbacks = {
        "STOCK_CHECK": stock,
        "GET_MANAGER": get_manager,
        "WORLD_TO_GRID": world_to_grid,
        "SET_TURRET_CAMP": set_camp,
        "SET_UNIT_FACTION": set_faction,
        "GET_UNIT_TEAM": get_team,
    }
    destinations = {
        name: turret_read_lab.STUB + 0x340 + index * 16 for index, name in enumerate(callbacks)
    }
    with patch.multiple(turret_read_lab, **destinations):
        _, (_, _, executable_code) = turret_read_lab.patches(limit=turret_read_lab.STUB + 0x340, read_hp=True)

    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualAlloc.restype = c_address
    kernel.VirtualFree.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32)
    address = kernel.VirtualAlloc(None, 0x1000, 0x3000, 0x40)
    assert address
    try:
        ctypes.memmove(address, executable_code, len(executable_code))
        for name, destination in destinations.items():
            target = ctypes.cast(callbacks[name], c_address).value
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", target)
            ctypes.memmove(address + destination - turret_read_lab.STUB, jump, len(jump))
        read = ctypes.WINFUNCTYPE(c_int, c_string)(address)
        assert read(b"stock actor") == 17
        assert read(b"@T:") == -1
        assert read(b"@U:") == turret_read_lab.MARKER
        for malformed in (b"@U:Q", b"@U:I", b"@U:I0", b"@U:I64", b"@U:I000", b"@U:C0"):
            assert read(malformed) == -2
        assert read(b"@U:C") == -3
        active = True
        set_members()
        assert read(b"@U:C") == 0 and read(b"@U:I00") == -1
        set_members(turret, None)
        assert read(b"@U:C") == 2 and read(b"@U:I00") == 41523 and read(b"@U:I01") == -1
        assert read(b"@U:P00") == 9 + 256 * 19 and read(b"@U:D00") == 7
        assert read(b"@U:A00") == 2 and read(b"@U:S00") == 1
        assert read(b"@U:H00") == 511 and attribute_refs[2] == 1
        assert read(b"@U:H01") == -1
        assert read(b"@U:M00") == -1
        attributes[0x104] = b"\x04"
        assert read(b"@U:M00") == 1 and attributes[0x40E] == b"\x01"
        assert read(b"@U:L00") == 0 and attributes[0x40E] == b"\x00"
        attributes[0x104] = b"\x01"
        assert read(b"@U:M00") == 1 and attributes[0x104] == b"\x02"
        assert read(b"@U:L00") == 0 and attributes[0x104] == b"\x01"
        assert read(b"@U:M01") == -1 and attribute_refs[2] == 1
        assert conversions == [(237.5, 487.5, 11)]
        assert manager[0x38] == b"\x01"
        set_members(moved_turret)
        assert read(b"@U:I00") == 42332 and read(b"@U:P00") == -5
        struct.pack_into("<Qii", manager, 0x40, ctypes.addressof(members), 3, len(members))
        assert read(b"@U:C") == -4
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


def verify_replica_queue():
    c_address = ctypes.c_void_p
    c_int = ctypes.c_int
    ability = ctypes.create_string_buffer(0x80)
    properties = ctypes.create_string_buffer(0x54)
    actor = ctypes.create_string_buffer(0x138)
    root = ctypes.create_string_buffer(0x1DC)
    manager = ctypes.create_string_buffer(1)
    control = (c_int * 3)(0, 0, 1)
    replica_name = turret_replica_lab.REPLICA_NAME.encode("ascii")
    occupant_name = ctypes.create_string_buffer(replica_name)
    other_name = ctypes.create_string_buffer(b"UNIT_MASTER_OBJ_TURRET")
    original_name_id, replica_name_id = 42, 71
    arguments = (ctypes.addressof(ability) + 0x10, 0x10, 123, 456)
    occupant = None
    stock_calls = []
    coordinates = []

    struct.pack_into("<QQ", ability, 0, ctypes.addressof(properties), ctypes.addressof(control))
    struct.pack_into("<Q", actor, 0x130, ctypes.addressof(root))
    struct.pack_into("<fff", root, 0x1D0, 25, 75, 0)
    ability[0x24] = b"\x01"

    @ctypes.WINFUNCTYPE(c_address, c_address, ctypes.c_char_p, c_int)
    def intern_name(output, name, _):
        ctypes.c_uint64.from_address(output).value = replica_name_id if name == replica_name else 0
        return output

    @ctypes.WINFUNCTYPE(c_address)
    def get_manager():
        return ctypes.addressof(manager)

    @ctypes.WINFUNCTYPE(c_address, c_address, c_int)
    def find_turret(collection, name_id):
        if collection == ctypes.addressof(manager) and name_id == original_name_id and occupant:
            return ctypes.addressof(actor)
        return None

    @ctypes.WINFUNCTYPE(c_address, c_address, c_address, c_address)
    def world_to_grid(output, _, position):
        world = (ctypes.c_float * 3).from_address(position)
        grid = (c_int * 3).from_address(output)
        grid[0], grid[1], grid[2] = int(world[0] / 25), int(world[1] / 25), 0
        return output

    @ctypes.WINFUNCTYPE(c_address, c_int, c_int)
    def name_at_cell(x, y):
        coordinates.append((x, y))
        return ctypes.addressof(occupant) if occupant else None

    callback_type = ctypes.WINFUNCTYPE(c_int, c_address, c_int, c_address, c_address)

    @callback_type
    def stock(*args):
        stock_calls.append(args)
        return 37

    queue_rva = turret_replica_lab.QUEUE_ENTRY
    stub_rva, _, assembled = turret_replica_lab.patches()[-1]
    queue_offset = struct.unpack_from("<I", assembled, 6)[0]
    callbacks = {
        0x137A580: intern_name,
        0xF8C730: get_manager,
        0xF8BE90: find_turret,
        0xF88090: world_to_grid,
        0xEE0F90: name_at_cell,
        queue_rva + 5: stock,
    }
    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualAlloc.restype = c_address
    kernel.VirtualFree.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32)
    address = kernel.VirtualAlloc(None, max(callbacks) - stub_rva + 16, 0x3000, 0x40)
    assert address
    try:
        ctypes.memmove(address, assembled, len(assembled))
        for rva, callback in callbacks.items():
            target = ctypes.cast(callback, c_address).value
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", target)
            if rva == queue_rva + 5:
                # Undo the three stock prologue pushes before tail-calling the test callback.
                jump = bytes.fromhex("41 5c 5f 5d") + jump
            ctypes.memmove(address + rva - stub_rva, jump, len(jump))

        check = callback_type(address + queue_offset)
        struct.pack_into("<I", properties, 0x50, replica_name_id)
        assert check(*arguments) == 0 and stock_calls == []
        ability[0x24] = b"\x00"
        assert check(*arguments) == 37
        ability[0x24] = b"\x01"
        struct.pack_into("<I", properties, 0x50, original_name_id)
        assert check(*arguments) == 37
        occupant = other_name
        assert check(*arguments) == 37
        occupant = occupant_name
        assert check(*arguments) == 0
        assert stock_calls == [arguments, arguments, arguments]
        assert coordinates == [(1, 3), (1, 3)]
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


def verify_lua():
    setup = r"""
local setup, TSModTitlePvPActive = {}, true
local function readLine() return "trace" end
local messages, present, seqCount, directionBits = {}, false, 0, 1119092736
local function log(message) messages[#messages + 1] = message end
function CheckAndActivationTrapOnMap(query)
  if query == "@U:" then return -27121 end
  if query == "@U:C" then return present and 1 or 0 end
  return ({["@U:I00"] = 41523, ["@U:P00"] = 9 + 19 * 256, ["@U:D00"] = directionBits,
    ["@U:A00"] = 2, ["@U:S00"] = seqCount})[query]
end
function BeginPlaySequenceForBattle(actor)
  assert(actor == "Jens")
  present = true
  return 0, nil, "cast"
end
function GetSequenceCurrentActiveUnit() return {"UNIT_MASTER_OBJ_TURRET"}, "sequence" end
function DamageUnitsTrigger() present = false; return "damage" end
function AutoAttackImpl()
  seqCount = 1
  directionBits = -1028390912
  local actors, phase = GetSequenceCurrentActiveUnit()
  assert(actors[1] == "UNIT_MASTER_OBJ_TURRET" and phase == "sequence")
  assert(DamageUnitsTrigger() == "damage")
  return nil, 9
end
"""
    checks = r"""
assert(fieldTurretReadProbe.install())
local result, missing, sentinel = BeginPlaySequenceForBattle("Jens", 311, 1, "BATTLE_ABILITY_TURRET")
assert(result == 0 and missing == nil and sentinel == "cast")
local entry = fieldTurretReadProbe.read()[1]
assert(entry.id == 41523 and entry.x == 9 and entry.y == 19 and entry.direction == 90)
local _, preserved = AutoAttackImpl("")
assert(preserved == 9)
local logs = table.concat(messages, "\n")
assert(logs:find("phase=before-cast actor=Jens slots=0", 1, true))
assert(logs:find("phase=after-cast actor=Jens slots=1 actors=[slot=0 id=41523 cell=9:19 directionDeg=90 attacks=2 sequences=0]", 1, true))
assert(logs:find("phase=active-sequence active= slots=1 actors=[slot=0 id=41523 cell=9:19 directionDeg=-90 attacks=2 sequences=1]", 1, true))
assert(logs:find("phase=after-damage-trigger active= slots=0", 1, true))
"""
    source = (MOD / "src/field_turret_read_probe.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"],
                   input=setup + source + checks, text=True, check=True)


def verify_camp_registration():
    setup = """
ETeamIdTEAM_A, ETeamIdTEAM_B = 0, 1
local entry, actor
local camps = {}
local function resolveSource(source)
  assert(source == "2-1")
  return "Jens", ETeamIdTEAM_A
end
function CheckAndActivationTrapOnMap(command)
  if command == "@U:W" then return -27123 end
  if command == "@U:L00" or command == "@U:M00" then
    local team = command == "@U:L00" and ETeamIdTEAM_A or ETeamIdTEAM_B
    camps[#camps + 1] = {actor, team}
    return team
  end
  assert(command == "@U:H00")
  return 511
end
local fieldTurretReadProbe = {
  marker = function() return true end,
  read = function() return {entry} end,
}
function GetActorNameOnMapGrid() return actor end
function GetActorDirectionOnMap() return 0 end
function GetTeamId(name)
  assert(name == "Jens")
  return ETeamIdTEAM_B
end
function SpawnUnit(name) assert(name == "TSMOD_TURRET_MIRROR") end
"""
    checks = """
local authority = fieldTurretReplica.authority(resolveSource)
local cast = {cell = "9:10", source = "2-1"}
assert(not authority.register(cast))
entry, actor = {id = 17, slot = 0, x = 9, y = 10, direction = 0}, "NativeTower"
assert(authority.register(cast))
assert(not authority.register(cast))
assert(#camps == 1 and camps[1][1] == actor and camps[1][2] == ETeamIdTEAM_B)
local object = assert(authority.read(cast).U1)
assert(object.source == "2-1")

local mirror = fieldTurretReplica.mirror(resolveSource)
entry, actor = nil, nil
mirror.create("U1", object)
assert(mirror.read() == nil)
entry, actor = {id = 21, slot = 0, x = 9, y = 10, direction = 0}, "TSMOD_TURRET_MIRROR"
assert(mirror.read().U1.source == "2-1")
assert(mirror.read().U1 and #camps == 2)
assert(camps[2][1] == actor and camps[2][2] == ETeamIdTEAM_A)
"""
    source = (MOD / "src/field_turret_replica.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"],
                   input=setup + source + checks, text=True, check=True)


if __name__ == "__main__":
    verify_pe()
    verify_native_reader()
    verify_replica_queue()
    verify_lua()
    verify_camp_registration()
    print("Turret probe passed PE, Win64 dispatch, Lua observation and both-seat camp registration.")
