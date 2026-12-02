"""Enable native HP reconciliation for tracked ice walls in an isolated lab."""

from pathlib import Path
import struct
import tempfile

import terrain_lab


ICE_WALLS_DEFAULT = True
BINDING = 0x6389BA
STUB = 0x58D400
STUB_END = 0x58D600
STOCK_ADD_HP = 0xED4430
FIND_MAP_GIMMICK = 0xEDFEE0
APPLY_HP_DELTA = 0xDDA4C0
GET_HP = 0xDE1F40
ATTRIBUTE_VTABLES = (0x3BE0E18, 0x3BE0FD8)
WALL_PREFIX = b"TSMOD_WALL_"


def patches(stub=STUB, limit=STUB_END):
    code = bytearray()
    labels = {}
    references = []

    def emit(hex_bytes):
        code.extend(bytes.fromhex(hex_bytes))

    def mark(label):
        labels[label] = stub + len(code)

    def rel32(opcode, target):
        emit(opcode)
        references.append((len(code), target))
        code.extend(b"\0" * 4)

    # The stock callback takes a name in RCX and a float delta in XMM1.
    # Route only names reserved for the ice-wall adapter.
    emit("48 85 c9")
    rel32("0f 84", STOCK_ADD_HP)
    for offset, character in enumerate(WALL_PREFIX):
        emit(f"80 79 {offset:02x} {character:02x}")
        rel32("0f 85", STOCK_ADD_HP)

    # Require an exact integer and a delta that can lead to live wall HP.
    emit("f3 0f 2c d1 8d 42 31 83 f8 62")
    rel32("0f 87", STOCK_ADD_HP)
    emit("0f 57 c0 f3 0f 2a c2 0f 2e c1")
    rel32("0f 85", STOCK_ADD_HP)
    # Win64 shadow space followed by a shared attribute pair and saved delta.
    emit("48 83 ec 38 89 54 24 30 31 c0 48 89 44 24 20 48 89 44 24 28")
    rel32("e8", FIND_MAP_GIMMICK)
    emit("48 85 c0")
    rel32("0f 84", "done")
    emit("48 8d 88 20 02 00 00 48 8b 01 48 8d 54 24 20 ff 50 48")
    emit("48 8b 4c 24 20 48 85 c9")
    rel32("0f 84", "release")
    emit("48 8b 01")
    for vtable in ATTRIBUTE_VTABLES:
        rel32("48 8d 15", vtable)
        emit("48 39 d0")
        rel32("0f 84", "known_attributes")
    rel32("e9", "release")

    mark("known_attributes")
    rel32("e8", GET_HP)
    emit("8d 48 ff 83 f9 31")                 # Current HP must be in [1, 50].
    rel32("0f 87", "release")
    emit("8b 54 24 30 8d 44 10 ff 83 f8 31")   # Result must also be in [1, 50].
    rel32("0f 87", "release")
    emit("48 8b 4c 24 20 45 31 c0")
    rel32("e8", APPLY_HP_DELTA)

    mark("release")
    # Release both references in the same order as GetUnitStatus.
    emit("48 8b 4c 24 28 48 85 c9")
    rel32("0f 84", "done")
    emit("83 69 08 01")
    rel32("0f 85", "done")
    emit("48 8b 01 ff 10 48 8b 4c 24 28 83 69 0c 01")
    rel32("0f 85", "done")
    emit("48 8b 01 ba 01 00 00 00 ff 50 08")
    mark("done")
    emit("48 83 c4 38 c3")
    if stub + len(code) > limit:
        raise ValueError("Ice wall probe exceeds the stock executable padding")
    for position, target in references:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, address - (stub + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(STOCK_ADD_HP), callback(stub)), (stub, b"\xcc" * len(code), bytes(code))


def patch_lab_copy(executable: Path, *, terrain_bridge=False):
    terrain_lab.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    if terrain_bridge:
        terrain_lab.verify_terrain_bridge(executable)
    else:
        terrain_lab.verify_stock(data)
    terrain_lab.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_wall_hp_bridge(executable: Path, *, terrain_bridge=False):
    terrain_lab.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain_lab.apply_patches(data, patches(), reverse=True)
    if terrain_bridge:
        terrain_lab.apply_patches(data, terrain_lab.patches(), reverse=True)
    terrain_lab.verify_stock(data)
