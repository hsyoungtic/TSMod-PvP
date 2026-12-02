"""Exercise Springboard's original-confirmation adapter and trap snapshots."""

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

import field_bridge_section
import optional_host
import terrain_lab
import trap_direction_lab as direction
import trap_read_lab as reader
import trap_write_lab as writer


def verify_pe():
    stock = ROOT.parent / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain_lab.EXE
    with tempfile.TemporaryDirectory() as tmp:
        for mode, host in (("title-pvp", True), ("title-pvp-peer", False)):
            exe = Path(tmp) / "pvp_lab" / mode / "runtime" / stock.relative_to(ROOT.parent)
            exe.parent.mkdir(parents=True)
            shutil.copyfile(stock, exe)
            if host:
                optional_host.patch_lab_copy(exe)
            reader.patch_lab_copy(exe, optional_host=host)
            direction.patch_lab_copy(exe, optional_host=host)
            direction.verify_trap_direction_bridge(exe, optional_host=host)
        terrain_lab.verify_stock(stock.read_bytes())

    combined = bytearray(stock.read_bytes())
    base, size = field_bridge_section.start(), 0xA00
    field_bridge_section.add(combined, size)
    chain = (
        reader.patches(base, base + 0x200),
        writer.patches(base + 0x200, base + 0x800, base),
        direction.patches(base + 0x800, base + size, base + 0x200),
    )
    for modifications in chain:
        terrain_lab.apply_patches(combined, modifications)
    for modifications in reversed(chain):
        terrain_lab.apply_patches(combined, modifications, reverse=True)
    field_bridge_section.remove(combined, size)
    terrain_lab.verify_stock(combined)


def verify_native_direction():
    c_address = ctypes.c_void_p
    c_int = ctypes.c_int
    controller = ctypes.create_string_buffer(0xE9)
    context = ctypes.create_string_buffer(0x6D)
    root = ctypes.create_string_buffer(0x138)
    cursor = ctypes.create_string_buffer(0x1D0)
    struct.pack_into("<Q", controller, 0x38, ctypes.addressof(context))
    struct.pack_into("<Q", root, 0x130, ctypes.addressof(cursor))
    calls = []
    available = True
    confirm = True
    yaw = [0, 180, 90, 270, 45, 135, 225, 315]
    original = bytes(range(16))

    @ctypes.WINFUNCTYPE(c_int, ctypes.c_char_p)
    def delegated(label):
        return {b"stock": 12, b"@T:": -27120, b"@W:": -27121}.get(label, 31)

    @ctypes.WINFUNCTYPE(c_address)
    def get_controller():
        return ctypes.addressof(controller) if available else None

    @ctypes.WINFUNCTYPE(c_address)
    def get_cursor_root():
        return ctypes.addressof(root)

    @ctypes.WINFUNCTYPE(None, c_address, c_int)
    def direction_rotator(output, facing):
        calls.append(("rotator", facing))
        ctypes.c_uint32.from_address(output).value = yaw[facing]

    @ctypes.WINFUNCTYPE(None, c_address, c_address)
    def rotator_quaternion(input_rotation, output):
        angle = ctypes.c_uint32.from_address(input_rotation).value
        calls.append(("quaternion", angle))
        ctypes.memmove(output, struct.pack("<4I", angle, 2, 3, 4), 16)

    @ctypes.WINFUNCTYPE(None, c_address, ctypes.c_ubyte)
    def native_confirm(received, button):
        quaternion = struct.unpack_from("<4I", cursor, 0x1C0)
        calls.append(("confirm", received, button, quaternion))
        if confirm:
            context[0x6C] = bytes([yaw.index(quaternion[0])])
            controller[0xE8] = b"\x1e"

    callbacks = {"GET_CONTROLLER": get_controller, "GET_CURSOR_ROOT": get_cursor_root,
                 "DIRECTION_ROTATOR": direction_rotator, "ROTATOR_QUATERNION": rotator_quaternion,
                 "NATIVE_CONFIRM": native_confirm}
    stub = 0x58AE000
    destinations = {name: stub + 0x200 + index * 16 for index, name in enumerate(callbacks)}
    fallback = stub + 0x300
    with patch.multiple(direction, **destinations):
        _, (_, _, code) = direction.patches(stub, stub + 0x200, fallback)

    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualAlloc.restype = c_address
    kernel.VirtualFree.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32)
    address = kernel.VirtualAlloc(None, 0x1000, 0x3000, 0x40)
    assert address
    try:
        ctypes.memmove(address, code, len(code))
        targets = [(callbacks[name], rva) for name, rva in destinations.items()] + [(delegated, fallback)]
        for callback, rva in targets:
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", ctypes.cast(callback, c_address).value)
            ctypes.memmove(address + rva - stub, jump, len(jump))
        query = ctypes.WINFUNCTYPE(c_int, ctypes.c_char_p)(address)
        assert query(b"stock") == 12 and query(b"@T:") == -27120 and query(b"@W:") == -27121
        assert query(b"@D:") == -27122
        for invalid in (b"@D:C", b"@D:C8", b"@D:C70", b"@D:RR", b"@D:Q"):
            assert query(invalid) == -2
        available = False
        assert query(b"@D:C0") == -3 and query(b"@D:R") == -3
        available = True
        assert query(b"@D:C0") == -4 and query(b"@D:R") == -4 and not calls
        for facing in range(8):
            controller[0xE8] = b"\x1d"
            assert query(b"@D:R") == -4
            assert query(f"@D:C{facing}".encode()) == facing and query(b"@D:R") == facing
            assert calls[-3:] == [("rotator", facing), ("quaternion", yaw[facing]),
                                  ("confirm", ctypes.addressof(controller), 15, (yaw[facing], 2, 3, 4))]
            assert query(b"@D:C0") == -4
        controller[0xE8] = b"\x1d"
        cursor[0x1C0:0x1D0] = original
        confirm = False
        assert query(b"@D:C7") == -5 and cursor[0x1C0:0x1D0] == original
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


def verify_lua_replica():
    setup = r"""
local registry, busy = {}, false
function CheckTrapOnMap(query)
  if query == "@T:" then return -27120 end
  if query == "@W:" then return -27121 end
  local write, cell, kind, facing, side, actor = query:match("^@W:([+])(%d%d%d%d%d%d)(%d)(%d)(%d):(%w+)$")
  if write then
    if busy then return -6 end
    registry[cell] = {actor, tonumber(kind) + 256 * tonumber(facing) + 65536 * tonumber(side)}
    return 1
  end
  cell, actor = query:match("^@W:%-(%d+):(%w+)$")
  if cell then
    if registry[cell] and registry[cell][1] ~= actor then return -4 end
    registry[cell] = nil
    return 1
  end
  cell, actor = query:match("^@T:(%d+):?(%w*)$")
  local found = registry[cell]
  if not found then return -1 end
  return (actor == "" or actor == found[1]) and found[2] or -4
end
local function resolve(source)
  if source == "1-1" then return "P020", 0 end
  if source == "2-1" then return "P009", 1 end
end
"""
    assertions = r"""
local authority = fieldTrapReplica.authority({["8:12"]=true, ["9:12"]=true}, resolve)
assert(next(authority.read()) == nil)
local cast = {source="1-1", cell="8:12", template="BATTLE_TRAP_SPRING"}
registry["008012"] = {"P020", 1025}
assert(authority.read() == nil)
local first = authority.read(cast).T1
assert(first.kind == "trap" and first.template == cast.template and first.source == cast.source)
assert(first.cell == "8:12" and first.facing == 4 and first.hp == 0 and first.turns == 0)
assert(authority.read(cast).T1.facing == 4 and authority.read().T1.facing == 4)
registry["008012"] = {"P020", 1025 + 16777216}
assert(authority.read() == nil)
registry["008012"] = nil
assert(next(authority.read()) == nil)
registry["009012"] = {"P009", 67328}
local second = authority.read({source="2-1", cell="9:12", template="BATTLE_TRAP_DAMAGE"}).T2
assert(second.facing == 7 and second.source == "2-1")
registry = {}
local mirror = fieldTrapReplica.mirror(resolve)
assert(next(mirror.read()) == nil and mirror.replaceFacing)
busy = true
assert(not mirror.create("T1", first) and next(mirror.read()) == nil)
busy = false
assert(mirror.create("T1", first) and mirror.create("T2", second))
assert(mirror.read().T1.facing == 4 and mirror.read().T2.facing == 7)
assert(mirror.remove("T2") and not mirror.read().T2 and mirror.read().T1.facing == 4)
assert(mirror.remove("T1") and next(mirror.read()) == nil)
"""
    text = (MOD / "src" / "field_trap_replica.lua").read_text(encoding="utf-8")
    subprocess.run([ROOT / "tools" / "lua51" / "lua51.exe", "-"], input=setup + text + assertions,
                   text=True, check=True)


if __name__ == "__main__":
    verify_pe()
    verify_native_direction()
    verify_lua_replica()
    print("Trap direction and snapshot bridges passed Win64 and Lua validation.")
