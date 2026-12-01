"""Expose terrain reconciliation through the isolated lab's IsFreezing binding."""

import hashlib
from pathlib import Path
import struct
import tempfile

from optional_host import STOCK_SHA256, file_offset, patches as host_patches


# Stock registration loads the typed bool(int, int) function pointer with LEA.
BINDING = 0x636A02
STUB = 0x58DB00
IS_FREEZING = 0xF0C550
TERRAIN_MANAGER = 0xF5BD40
FIND_SNOW = 0xF77CF0
FIND_PUDDLE = 0xF77C40
FIND_ICE = 0xF77670
MAP_TILE = 0xF8CE90
SNOW_MELT = 0x11ECDD0
ICE_MELT = 0x1187A60
PUDDLE_END = 0x11E2150
START_PUDDLE = 0xF73B40
CLEAR_FIRE = 0xD689B0
IS_BURNING = 0xCF1A50
EXE = "TRIANGLE_STRATEGY-Win64-Shipping.exe"
CURSOR_GUARD = (
    0x10AC3C0,
    bytes.fromhex("48 8d 4c 24 70 48 8b 50 68 48 89 54 24 70 48 8d 54 24 40"),
    # Skip to the stock cleanup if there is no active unit during handoff.
    bytes.fromhex("48 85 c0 0f 84 cb 00 00 00 48 8d 48 68 48 8d 54 24 40 90"),
)


def terrain_stub():
    code = bytearray()
    labels = {}
    references = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(name):
        labels[name] = STUB + len(code)

    def rel32(opcode, target):
        emit(opcode)
        references.append((len(code), target))
        code.extend(b"\0" * 4)

    # Capability probes use y=0 for snow melt, y=1 for fire clear, y=2 for reactions, y=3 for snow clear.
    emit("81 f9 40 9c 00 00")                    # cmp ecx, 40000
    rel32("0f 85", "decode")                   # jne decode
    emit("83 fa 03 0f 96 c0 c3")                # return unsigned y <= 3
    mark("decode")
    emit("31 c0")                               # xor eax, eax (snow read)
    emit("44 8d 81 f0 d8 ff ff")                 # lea r8d, [rcx - 10000]
    emit("41 81 f8 ff 00 00 00")                 # cmp r8d, 255
    rel32("0f 86", "coordinate")               # jbe coordinate
    emit("ff c0")                               # inc eax (puddle read)
    emit("44 8d 81 e0 b1 ff ff")                 # lea r8d, [rcx - 20000]
    emit("41 81 f8 ff 00 00 00")                 # cmp r8d, 255
    rel32("0f 86", "coordinate")               # jbe coordinate
    emit("ff c0")                               # inc eax (melt to puddle)
    emit("44 8d 81 d0 8a ff ff")                 # lea r8d, [rcx - 30000]
    emit("41 81 f8 ff 00 00 00")                 # cmp r8d, 255
    rel32("0f 86", "coordinate")               # jbe coordinate
    emit("ff c0")                               # inc eax (fire clear)
    emit("44 8d 81 b0 3c ff ff")                 # lea r8d, [rcx - 50000]
    emit("41 81 f8 ff 00 00 00")                 # cmp r8d, 255
    rel32("0f 86", "coordinate")
    emit("ff c0 44 8d 81 a0 15 ff ff")           # operation 4, rcx - 60000 (melt ice)
    emit("41 81 f8 ff 00 00 00")
    rel32("0f 86", "coordinate")
    emit("ff c0 44 8d 81 90 ee fe ff")           # operation 5, rcx - 70000 (end puddle)
    emit("41 81 f8 ff 00 00 00")
    rel32("0f 86", "coordinate")
    emit("ff c0 44 8d 81 80 c7 fe ff")           # operation 6, rcx - 80000 (end snow)
    emit("41 81 f8 ff 00 00 00")
    rel32("0f 87", IS_FREEZING)                 # ja stock, original ECX and EDX
    mark("coordinate")
    emit("81 fa ff 00 00 00")                    # cmp edx, 255
    rel32("0f 87", IS_FREEZING)                 # ja stock, original ECX and EDX

    # Win64 shadow space, aligned stack, coordinate, operation and manager.
    emit("48 83 ec 48")                          # sub rsp, 0x48
    emit("44 89 44 24 20 89 54 24 24")           # coordinate x and y
    emit("c7 44 24 28 00 00 00 00")              # coordinate z = 0, as in stock
    emit("89 44 24 2c")                          # operation
    rel32("e8", TERRAIN_MANAGER)
    emit("48 85 c0")                             # test rax, rax
    rel32("0f 84", "false")
    emit("48 89 44 24 30")                       # manager
    emit("83 7c 24 2c 03")                       # cmp operation, fire clear
    rel32("0f 84", "clear_fire")
    emit("83 7c 24 2c 04")
    rel32("0f 84", "clear_ice")
    emit("83 7c 24 2c 05")
    rel32("0f 84", "clear_puddle")
    emit("83 7c 24 2c 06")
    rel32("0f 84", "clear_snow")
    emit("83 7c 24 2c 01")                       # cmp operation, puddle read
    rel32("0f 84", "puddle")
    emit("48 8b c8 48 8d 54 24 20")              # manager and coordinate
    rel32("e8", FIND_SNOW)
    emit("83 7c 24 2c 00")                       # cmp operation, snow read
    rel32("0f 84", "is_active")
    emit("48 85 c0")                             # test snow record
    rel32("0f 84", "puddle")
    emit("83 78 18 00")                          # cmp snow state, active
    rel32("0f 85", "puddle")
    emit("48 89 44 24 38")                       # preserve record during map lookup
    emit("48 8d 4c 24 20")                       # coordinate
    rel32("e8", MAP_TILE)
    emit("f6 40 0b 04")                          # stock puddle eligibility bit
    rel32("0f 84", "false")
    emit("48 8b 44 24 38")                       # snow record
    emit("48 c7 40 18 01 00 00 00")              # exhausted state and zero timer
    emit("48 8b 48 28 48 85 c9")                 # test snow actor
    rel32("0f 84", "start_puddle")
    rel32("e8", SNOW_MELT)
    mark("start_puddle")
    emit("48 8b 4c 24 30 48 8d 54 24 20 b8 01 00 00 00 44 8b c0")
    rel32("e8", START_PUDDLE)                   # manager, &coordinate, true
    mark("puddle")
    emit("48 8b 4c 24 30 48 8d 54 24 20")        # manager and coordinate
    rel32("e8", FIND_PUDDLE)
    mark("is_active")
    emit("48 85 c0")                             # test record
    rel32("0f 84", "false")
    emit("83 78 18 00 0f 94 c0")                 # return record state == active
    rel32("e9", "return")
    mark("clear_fire")
    emit("48 8b 4c 24 30 8b 54 24 20 44 8b 44 24 24")  # manager, x, y
    rel32("e8", CLEAR_FIRE)
    emit("48 8b 4c 24 30 8b 54 24 20 44 8b 44 24 24")  # manager, x, y
    rel32("e8", IS_BURNING)
    emit("84 c0 0f 94 c0")                       # return authoritative native readback
    rel32("e9", "return")
    for label, find, finish in (
        ("clear_ice", FIND_ICE, ICE_MELT),
        ("clear_puddle", FIND_PUDDLE, PUDDLE_END),
        ("clear_snow", FIND_SNOW, SNOW_MELT),
    ):
        mark(label)
        emit("48 8b 4c 24 30 48 8d 54 24 20")
        rel32("e8", find)
        emit("48 85 c0")
        rel32("0f 84", "true")
        emit("83 78 18 00")
        rel32("0f 85", "true")
        emit("48 c7 40 18 01 00 00 00")          # end state and zero timer
        emit("48 8b 48 28 48 85 c9")             # optional actor
        rel32("0f 84", "true")
        rel32("e8", finish)
        emit("48 8b 4c 24 30 48 8d 54 24 20")
        rel32("e8", find)
        emit("48 85 c0")
        rel32("0f 84", "true")
        emit("83 78 18 00 0f 95 c0")
        rel32("e9", "return")
    mark("true")
    emit("b0 01")
    rel32("e9", "return")
    mark("false")
    emit("31 c0")
    mark("return")
    emit("48 83 c4 48 c3")
    for position, target in references:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, address - (STUB + position + 4))
    return bytes(code)


def patches():
    stub = terrain_stub()

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (
        (BINDING, callback(IS_FREEZING), callback(STUB)),
        (STUB, b"\xcc" * len(stub), stub),
        CURSOR_GUARD,
    )


def isolated_path(executable):
    parts = tuple(part.lower() for part in executable.resolve().parts)
    for mode in ("title-pvp", "title-pvp-peer"):
        suffix = ("pvp_lab", mode, "runtime", "triangle_strategy", "binaries", "win64", EXE.lower())
        if parts[-len(suffix):] == suffix:
            return mode
    raise ValueError("The terrain bridge requires an isolated title PvP lab executable")


def apply_patches(data, modifications, *, reverse=False):
    for rva, stock, patched in modifications:
        expected, replacement = (patched, stock) if reverse else (stock, patched)
        offset = file_offset(data, rva)
        if data[offset:offset + len(expected)] != expected:
            raise ValueError(f"Unexpected terrain bridge bytes at RVA 0x{rva:x}")
        data[offset:offset + len(expected)] = replacement


def verify_stock(data):
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256:
        raise ValueError("The terrain bridge requires the supported Steam build")


def patch_lab_copy(executable: Path):
    mode = isolated_path(executable)
    original = bytearray(executable.read_bytes())
    if hashlib.sha256(original).hexdigest() != STOCK_SHA256:
        if mode != "title-pvp":
            raise ValueError("The terrain guest lab requires the original supported executable")
        confirmed = original[:]
        apply_patches(confirmed, host_patches(), reverse=True)
        verify_stock(confirmed)
    apply_patches(original, patches())
    # Replace the isolated file so a hard link cannot modify the stock EXE.
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(original)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_terrain_bridge(executable: Path, *, optional_host=False):
    mode = isolated_path(executable)
    if optional_host and mode != "title-pvp":
        raise ValueError("The native confirmation bridge requires the isolated host lab executable")
    original = bytearray(executable.read_bytes())
    apply_patches(original, patches(), reverse=True)
    if optional_host:
        apply_patches(original, host_patches(), reverse=True)
    verify_stock(original)
