"""Exercise native map-gimmick HP writes on one spawned ice wall in the lab."""

from pathlib import Path
import struct
import tempfile

import terrain_lab


BINDING = 0x6389BA
STUB = 0x58D400
STUB_END = 0x58D600
STOCK_ADD_HP = 0xED4430
FIND_MAP_GIMMICK = 0xEDFEE0
APPLY_HP_DELTA = 0xDDA4C0
GET_HP = 0xDE1F40
ATTRIBUTE_VTABLES = (0x3BE0E18, 0x3BE0FD8)
PROBE_NAME = b"TSMOD_WALL_PROBE\0"


def patches():
    code = bytearray()
    labels = {}
    references = []

    def emit(hex_bytes):
        code.extend(bytes.fromhex(hex_bytes))

    def mark(label):
        labels[label] = STUB + len(code)

    def rel32(opcode, target):
        emit(opcode)
        references.append((len(code), target))
        code.extend(b"\0" * 4)

    # The stock callback takes a name in RCX and a float delta in XMM1.
    # Route only the diagnostic wall's exact name and -25.0 argument.
    emit("66 0f 7e c8 3d 00 00 c8 c1")
    rel32("0f 85", STOCK_ADD_HP)
    emit("48 85 c9")
    rel32("0f 84", STOCK_ADD_HP)
    for offset, character in enumerate(PROBE_NAME):
        emit(f"80 79 {offset:02x} {character:02x}")
        rel32("0f 85", STOCK_ADD_HP)

    # Win64 shadow space followed by a shared attribute pair at rsp+0x20.
    emit("48 83 ec 38 31 c0 48 89 44 24 20 48 89 44 24 28")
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
    emit("83 f8 32")                          # Reject repeat writes and other HP values.
    rel32("0f 85", "release")
    emit("48 8b 4c 24 20 ba e7 ff ff ff 45 31 c0")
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
    if STUB + len(code) > STUB_END:
        raise ValueError("Ice wall probe exceeds the stock executable padding")
    for position, target in references:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, address - (STUB + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(STOCK_ADD_HP), callback(STUB)), (STUB, b"\xcc" * len(code), bytes(code))


def patch_lab_copy(executable: Path):
    if terrain_lab.isolated_path(executable) != "title-pvp":
        raise ValueError("The ice wall probe requires the isolated host lab executable")
    data = bytearray(executable.read_bytes())
    terrain_lab.verify_stock(data)
    terrain_lab.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
