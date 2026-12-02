"""Read one native buff's remaining turns in isolated title PvP laboratories."""

import struct
import tempfile
from pathlib import Path

import status_duration_lab as duration
import terrain_lab as terrain
from overheal_lab import verify_base


BINDING = 0x638982
STUB = 0x58D9E0
# The writer stub is longer than the reader and would collide with the terrain
# stub at 0x58DB00, so it lives in a separate free padding run. This lets the
# guest carry terrain patches and the buff writer at the same time.
WRITE_STUB = 0x58D200
STOCK_TEAM = 0xEE58E0
FIND_ACTOR = 0xEDEAE0
TO_FNAME = 0x137A580
FIND_BUFF = 0xABFDA0
APPLY_BUFF = 0xDB1BE0
ADJUST_TURNS = 0xDB1370
REMOVE_BUFF = 0xDCA500


def patches(*, write=False, status_bridge=False, stub=None, limit=None):
    if stub is None:
        stub = WRITE_STUB if write and not status_bridge else terrain.STUB if status_bridge else STUB
        limit = duration.ROW_NAME_STUB if status_bridge or write else terrain.STUB
    code = bytearray()
    labels = {}
    branches = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(name):
        labels[name] = stub + len(code)

    def branch(opcode, target):
        emit(opcode)
        branches.append((len(code), target))
        code.extend(b"\0" * 4)

    # The reader accepts @V:<actor>:<effect>. The guest also accepts
    # @W<turns>:<actor>:<effect>, with 0 requesting native removal.
    emit("48 85 c9")
    branch("0f 84", STOCK_TEAM)
    if write:
        emit("80 39 40")
        branch("0f 85", STOCK_TEAM)
        emit("80 79 01 57")
        branch("0f 85", "read")
        emit("44 0f b6 49 02 41 83 e9 30 41 83 f9 09")
        branch("0f 87", STOCK_TEAM)
        emit("80 79 03 3a")
        branch("0f 85", STOCK_TEAM)
        emit("48 ff c1")
        branch("e9", "query")
        mark("read")
        emit("41 b9 ff ff ff ff")
    for offset, byte in enumerate(b"@V:"):
        compare = "80 39" if offset == 0 else f"80 79 {offset:02x}"
        emit(f"{compare} {byte:02x}")
        branch("0f 85", STOCK_TEAM)
    emit("80 79 03 00")
    branch("0f 85", "query")
    emit("b8 ff ff ff ff c3")                         # Capability query.
    mark("query")
    emit("48 81 ec 88 00 00 00")                     # Aligned frame, including 64-byte actor name.
    if write:
        emit("44 89 4c 24 3c")                       # Requested duration, -1 for a read.
    emit("48 83 c1 03 45 31 c0 48 8d 54 24 40")
    mark("actor_name")
    emit("42 8a 04 01 84 c0")
    branch("0f 84", "missing")
    emit("3c 3a")
    branch("0f 84", "effect_name")
    emit("42 88 04 02 41 ff c0 41 83 f8 3f")
    branch("0f 86", "actor_name")
    branch("e9", "missing")
    mark("effect_name")
    emit("42 c6 04 02 00 4a 8d 44 01 01 48 89 44 24 20")
    emit("48 8b ca")
    branch("e8", FIND_ACTOR)
    emit("48 85 c0")
    branch("0f 84", "missing")
    if write:
        emit("48 8d 90 b8 06 00 00 48 89 94 24 80 00 00 00")
    emit("48 8b 80 b8 06 00 00 48 85 c0")
    branch("0f 84", "missing")
    emit("48 05 f8 01 00 00 48 89 44 24 28")
    emit("48 8d 4c 24 30 48 8b 54 24 20 41 b8 01 00 00 00")
    branch("e8", TO_FNAME)
    mark("find")
    emit("48 8b 4c 24 28 48 8d 54 24 38 4c 8b 44 24 30")
    branch("e8", FIND_BUFF)
    emit("48 63 54 24 38 31 c0 85 d2")
    branch("0f 88", "duration")                       # An absent effect has zero turns.
    emit("48 8b 4c 24 28 48 8b 09 48 6b d2 30 8b 44 11 0c")
    mark("duration")
    if write:
        emit("44 8b 4c 24 3c 45 85 c9")
        branch("0f 88", "done")
        emit("44 39 c8")
        branch("0f 84", "done")
        emit("48 8b 4c 24 28 48 8b 94 24 80 00 00 00 4c 8d 44 24 30")
        emit("45 85 c9")
        branch("0f 84", "remove")
        emit("83 7c 24 38 ff")
        branch("0f 85", "adjust")
        # Apply an absent effect using the stock duration, then adjust it once.
        emit("c7 44 24 20 00 00 00 00 45 31 c9")
        branch("e8", APPLY_BUFF)
        emit("48 8b 4c 24 28 48 8d 54 24 38 4c 8b 44 24 30")
        branch("e8", FIND_BUFF)
        emit("48 63 54 24 38 85 d2")
        branch("0f 88", "missing")
        emit("48 8b 4c 24 28 48 8b 09 48 6b d2 30 8b 44 11 0c")
        emit("44 8b 4c 24 3c")
        mark("adjust")
        emit("45 89 c8 41 29 c0 48 8b 4c 24 28 48 8d 54 24 30")
        branch("e8", ADJUST_TURNS)
        branch("e9", "readback")
        mark("remove")
        branch("e8", REMOVE_BUFF)
        mark("readback")
        emit("c7 44 24 3c ff ff ff ff")
        branch("e9", "find")
    branch("e9", "done")
    mark("missing")
    emit("b8 fe ff ff ff")                            # Actor or query unavailable.
    mark("done")
    emit("48 81 c4 88 00 00 00 c3")
    for position, target in branches:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, address - (stub + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    if stub + len(code) > limit:
        raise ValueError("Buff reader exceeds the reserved executable space")
    return (BINDING, callback(STOCK_TEAM), callback(stub)), (stub, b"\xcc" * len(code), bytes(code))


def patch_lab_copy(executable: Path, *, optional_host=False, write=False, status_bridge=False,
                   terrain_bridge=False):
    if write and terrain.isolated_path(executable) != "title-pvp-peer":
        raise ValueError("The native buff writer requires the isolated guest lab")
    data = bytearray(executable.read_bytes())
    base = data[:]
    if status_bridge:
        terrain.apply_patches(base, duration.patches(), reverse=True)
    verify_base(executable, base, optional_host=optional_host, terrain_bridge=terrain_bridge)
    terrain.apply_patches(data, patches(write=write, status_bridge=status_bridge))
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_buff_read_bridge(executable: Path, *, optional_host=False, write=False, status_bridge=False,
                            terrain_bridge=False):
    if write and terrain.isolated_path(executable) != "title-pvp-peer":
        raise ValueError("The native buff writer requires the isolated guest lab")
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(write=write, status_bridge=status_bridge), reverse=True)
    if status_bridge:
        terrain.apply_patches(data, duration.patches(), reverse=True)
    verify_base(executable, data, optional_host=optional_host, terrain_bridge=terrain_bridge)
