"""Run the guest-only adapter against instrumented Win64 trap calls."""

import ctypes
from pathlib import Path
import shutil
import struct
import sys
import tempfile
from unittest.mock import patch


MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path.insert(0, str(MOD))

import ladder_read_lab
import terrain_lab
import trap_read_lab
import trap_write_lab
import turret_read_lab


def verify_pe():
    stock = ROOT.parent / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain_lab.EXE
    extra_read_patches = (turret_read_lab.patches(), ladder_read_lab.patches())
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ("title-pvp-peer", "title-pvp"):
            exe = Path(tmp) / "pvp_lab" / mode / "runtime" / stock.relative_to(ROOT.parent)
            exe.parent.mkdir(parents=True)
            shutil.copyfile(stock, exe)
            trap_read_lab.patch_lab_copy(exe)
            turret_read_lab.patch_lab_copy(exe, trap_read=True)
            ladder_read_lab.patch_lab_copy(exe, trap_read=True, turret_read=True)
            if mode == "title-pvp-peer":
                trap_write_lab.patch_lab_copy(exe, extra_read_patches=extra_read_patches)
                trap_write_lab.verify_trap_write_bridge(exe, extra_read_patches=extra_read_patches)
            else:
                try:
                    trap_write_lab.patch_lab_copy(exe, extra_read_patches=extra_read_patches)
                except ValueError as error:
                    assert "isolated title PvP guest" in str(error)
                else:
                    raise AssertionError("Trap mirror can write to the host")
        terrain_lab.verify_stock(stock.read_bytes())


def verify_native_writer():
    c_address = ctypes.c_void_p
    c_int = ctypes.c_int
    manager = ctypes.create_string_buffer(0x110)
    arrays = [(ctypes.c_uint64 * 16)(), (ctypes.c_uint64 * 16)()]
    objects = {}
    entries = {}
    events = []
    errors = []
    manager_address = ctypes.addressof(manager)
    world = 72
    owner = 0x100000002
    other_owner = 0x100000003
    trap_names = {
        b"P020_1": owner,
        b"P009": other_owner,
        b"BATTLE_TRAP_DAMAGE": 4,
        b"BATTLE_TRAP_SPRING": 5,
        b"BATTLE_ABILITY_BOOBY_TRAP_EXEC": 6,
        b"BATTLE_ABILITY_SPRINGBOARD_EXEC": 7,
    }
    struct.pack_into("<Qii", manager, 0x28, world, 16, 16)

    def refresh():
        for kind, array in enumerate(arrays):
            entries_of_kind = [address for address in entries.values() if objects[address][0x30][0] == kind]
            for index, address in enumerate(entries_of_kind):
                array[index] = address
            struct.pack_into("<Qi", manager, 0xA8 + 0x10 * kind, ctypes.addressof(array), len(entries_of_kind))

    refresh()

    @ctypes.WINFUNCTYPE(c_int, ctypes.c_char_p)
    def read(label):
        return 17 if label == b"stock" else -27120

    @ctypes.WINFUNCTYPE(c_address)
    def get_manager():
        return manager_address

    @ctypes.WINFUNCTYPE(c_address, c_address, c_int, c_int)
    def find_trap(received_manager, x, y):
        if received_manager != manager_address:
            errors.append(("find_trap", received_manager))
        return entries.get((x, y))

    @ctypes.WINFUNCTYPE(None, c_address, ctypes.c_char_p, c_int)
    def find_name(output, label, mode):
        if mode != 0:
            errors.append(("find_name", mode))
        ctypes.c_uint64.from_address(output).value = trap_names.get(label, 0)

    @ctypes.WINFUNCTYPE(None, c_address, c_address)
    def check_outer(outer, diagnostic):
        events.append(("outer", outer, diagnostic))

    @ctypes.WINFUNCTYPE(c_address)
    def trap_class():
        return 51

    @ctypes.WINFUNCTYPE(None, c_address, c_address)
    def init_object_params(params, class_key):
        ctypes.c_uint64.from_address(params).value = class_key

    @ctypes.WINFUNCTYPE(c_address, c_address)
    def new_object(params):
        events.append(("new", ctypes.c_uint64.from_address(params).value,
                       ctypes.c_uint64.from_address(params + 8).value))
        trap = ctypes.create_string_buffer(0xB2)
        address = ctypes.addressof(trap)
        objects[address] = trap
        return address

    @ctypes.WINFUNCTYPE(c_address, c_address, c_address)
    def spawn_actor(address, received_world):
        trap = objects[address]
        kind = trap[0x30][0]
        x, y, direction, side = struct.unpack_from("<iiBB", trap, 0x34)
        spawn, activation, owner_key = struct.unpack_from("<QQQ", trap, 0x44)
        events.append(("spawn", received_world, x, y, direction, side, kind, spawn, activation, owner_key))
        if struct.unpack_from("<H", trap, 0xB0)[0] != 0:
            errors.append(("triggered-on-spawn", x, y))
        struct.pack_into("<Q", trap, 0x28, 42)
        return 42

    @ctypes.WINFUNCTYPE(None, c_address, c_address)
    def register_actor(address, received_world):
        events.append(("actor", received_world, struct.unpack_from("<Q", objects[address], 0x28)[0]))

    def register(received_manager, address, kind):
        trap = objects[address]
        entries[struct.unpack_from("<ii", trap, 0x34)] = address
        events.append(("register", received_manager, kind))
        refresh()

    @ctypes.WINFUNCTYPE(None, c_address, c_address)
    def register_damage(received_manager, address):
        register(received_manager, address, 0)

    @ctypes.WINFUNCTYPE(None, c_address, c_address)
    def register_spring(received_manager, address):
        register(received_manager, address, 1)

    @ctypes.WINFUNCTYPE(c_int, c_address, c_address)
    def remove_trap(received_manager, address):
        trap = objects[address]
        kind = trap[0x30][0]
        marker = struct.unpack_from("<f", trap, 0x40)[0]
        # The native remover scans its own kind array using this float equality,
        # including the unordered comparison when either input is NaN.
        for cell, candidate in entries.items():
            other = objects[candidate]
            other_marker = struct.unpack_from("<f", other, 0x40)[0]
            if other[0x30][0] == kind and (other_marker == marker or other_marker != other_marker):
                events.append(("remove", received_manager, cell))
                del entries[cell]
                refresh()
                return len(entries)
        return -1

    callbacks = {
        "GET_MANAGER": get_manager,
        "FIND_TRAP": find_trap,
        "FIND_NAME": find_name,
        "CHECK_OUTER": check_outer,
        "TRAP_CLASS": trap_class,
        "INIT_OBJECT_PARAMS": init_object_params,
        "NEW_OBJECT": new_object,
        "SPAWN_ACTOR": spawn_actor,
        "REGISTER_ACTOR": register_actor,
        "REGISTER_DAMAGE": register_damage,
        "REGISTER_SPRING": register_spring,
        "REMOVE_TRAP": remove_trap,
    }
    stub = trap_write_lab.STUB
    destinations = {name: stub + 0x600 + index * 16 for index, name in enumerate(callbacks)}
    read_destination = stub + 0x700
    diagnostic = stub + 0x780
    with patch.multiple(trap_write_lab, OUTER_DIAGNOSTIC=diagnostic, **destinations):
        with patch.object(trap_read_lab, "STUB", read_destination):
            _, (_, _, code) = trap_write_lab.patches()

    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualAlloc.restype = c_address
    kernel.VirtualFree.argtypes = (c_address, ctypes.c_size_t, ctypes.c_uint32)
    address = kernel.VirtualAlloc(None, 0x1000, 0x3000, 0x40)
    assert address
    try:
        ctypes.memmove(address, code, len(code))
        for callback, destination in [(callbacks[name], rva) for name, rva in destinations.items()] + [(read, read_destination)]:
            jump = bytes.fromhex("ff 25 00 00 00 00") + struct.pack("<Q", ctypes.cast(callback, c_address).value)
            ctypes.memmove(address + destination - stub, jump, len(jump))
        write = ctypes.WINFUNCTYPE(c_int, ctypes.c_char_p)(address)
        assert write(b"stock") == 17 and write(b"@T:") == -27120
        assert write(b"@W:") == -27121
        for bad in (b"@W:!", b"@W:+01101", b"@W:+256010000:P020_1", b"@W:+011010200:P020_1",
                    b"@W:+011010080:P020_1", b"@W:+011010002:P020_1", b"@W:-011010:",
                    b"@W:-011010:P-020", b"@W:-011010:" + b"A" * 65):
            assert write(bad) == -2, bad
        assert write(b"@W:+011010000:UNKNOWN") == -4
        assert events == []
        struct.pack_into("<Q", manager, 0x28, 0)
        assert write(b"@W:+011010000:P020_1") == -3
        struct.pack_into("<Q", manager, 0x28, world)
        manager[0x100] = b"\1"
        assert write(b"@W:+011010000:P020_1") == -6
        manager[0x100] = b"\0"
        assert write(b"@W:+011010000:P020_1") == 1
        assert events == [("outer", manager_address, address + diagnostic - stub), ("new", 51, manager_address),
                          ("spawn", world, 11, 10, 0, 0, 0, 4, 6, owner), ("actor", world, 42),
                          ("register", manager_address, 0)]
        events.clear()
        assert write(b"@W:+011010000:P020_1") == 1 and events == []
        assert write(b"@W:+011010010:P020_1") == -5
        assert write(b"@W:-011010:P009") == -4
        struct.pack_into("<i", manager, 0x30, 1)
        assert write(b"@W:+012010011:P020_1") == -6
        struct.pack_into("<i", manager, 0x30, 16)
        assert write(b"@W:+012010011:P020_1") == 1

        first = objects[entries[(11, 10)]]
        second = objects[entries[(12, 10)]]
        first_marker = struct.unpack_from("<I", first, 0x40)[0]
        second_marker = struct.unpack_from("<I", second, 0x40)[0]
        for invalid_marker in (second_marker, 0x7FC00000):
            struct.pack_into("<I", first, 0x40, invalid_marker)
            assert write(b"@W:-012010:P020_1") == -8 and len(entries) == 2
        struct.pack_into("<I", first, 0x40, 0)
        assert write(b"@W:-011010:P020_1") == -5 and len(entries) == 2
        struct.pack_into("<I", first, 0x40, first_marker)
        assert write(b"@W:-012010:P020_1") == 1 and set(entries) == {(11, 10)}
        assert write(b"@W:-012010:P020_1") == 1 and set(entries) == {(11, 10)}
        assert write(b"@W:-011010:P020_1") == 1 and entries == {}

        for direction in range(8):
            cell = (direction, 5)
            side = direction % 2
            assert write(f"@W:+{direction:03}0051{direction}{side}:P009".encode()) == 1
            assert events[-3:] == [("spawn", world, *cell, direction, side, 1, 5, 7, other_owner),
                                    ("actor", world, 42), ("register", manager_address, 1)]
        for direction in reversed(range(8)):
            assert write(f"@W:-{direction:03}005:P009".encode()) == 1
            assert set(entries) == {(slot, 5) for slot in range(direction)}
        assert errors == []
    finally:
        kernel.VirtualFree(address, 0, 0x8000)


if __name__ == "__main__":
    verify_pe()
    verify_native_writer()
    print("Trap mirror passed isolated executable and Win64 registration and removal checks.")
