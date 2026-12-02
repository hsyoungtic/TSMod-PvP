"""Read stock LadderManager entries in the isolated Win64 effects lab."""

from pathlib import Path
import struct
import tempfile

import optional_host as host
import terrain_lab as terrain
import trap_read_lab as trap
import turret_read_lab as turret


BINDING = 0x637F56
STUB = 0x58D400
STUB_END = 0x58D600
STOCK_COUNT = 0xEE5830
GET_MANAGER = 0xF5BC70
MARKER = -27122
MAX_ENTRIES = 64
ABSENT = -20001
INVALID = -20002
UNAVAILABLE = -20003
LAYOUT = -20004


def patches(stub=STUB, limit=STUB_END, fallback=None):
    if fallback is None:
        fallback = STOCK_COUNT
    code = bytearray()
    labels = {}
    branches = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(label):
        labels[label] = stub + len(code)

    def branch(opcode, target):
        emit(opcode)
        branches.append((len(code), target))
        code.extend(b"\0" * 4)

    def value(number):
        emit("b8")
        code.extend(struct.pack("<i", number))

    emit("48 85 c9")
    branch("0f 84", fallback)
    for index, character in enumerate(b"@L:"):
        emit(f"80 79 {index:02x} {character:02x}")
        branch("0f 85", fallback)
    emit("0f b6 41 03 85 c0")
    branch("0f 84", "marker")

    # Each query selects type 1, type 2, or the deferred removal list.
    # C reads its count. Slots 00-63 accept fields 0-9, I, O or T.
    emit("83 e8 31 83 f8 02")
    branch("0f 87", "invalid")
    emit("0f b6 51 04 80 fa 43")
    branch("0f 84", "count_request")
    emit("83 ea 30 83 fa 09")
    branch("0f 87", "invalid")
    emit("44 0f b6 41 05 41 83 e8 30 41 83 f8 09")
    branch("0f 87", "invalid")
    emit(f"6b d2 0a 44 01 c2 83 fa {MAX_ENTRIES - 1:02x}")
    branch("0f 87", "invalid")
    emit("44 0f b6 49 06 41 83 e9 30 41 83 f9 09")
    branch("0f 86", "field_end")
    for character in ("I", "O", "T"):
        emit(f"41 83 f9 {ord(character) - 48:02x}")
        branch("0f 84", "field_end")
    branch("e9", "invalid")
    mark("field_end")
    emit("80 79 07 00")
    branch("0f 85", "invalid")
    branch("e9", "read")
    mark("count_request")
    emit("80 79 05 00")
    branch("0f 85", "invalid")
    emit("ba ff ff ff ff")

    mark("read")
    emit("48 83 ec 38 89 44 24 20 89 54 24 24 44 89 4c 24 28")
    branch("e8", GET_MANAGER)
    emit("48 85 c0")
    branch("0f 84", "unavailable")
    # Three standard TArrays start at manager +0x50, +0x60, and +0x70.
    emit(f"8b 4c 24 20 c1 e1 04 48 8d 44 08 50 8b 48 08 83 f9 {MAX_ENTRIES:02x}")
    branch("0f 87", "layout")
    emit("3b 48 0c")
    branch("0f 8f", "layout")
    emit("85 c9")
    branch("0f 84", "valid_array")
    emit("48 83 38 00")
    branch("0f 84", "layout")
    mark("valid_array")
    emit("8b 54 24 24 83 fa ff")
    branch("0f 84", "count")
    emit("39 ca")
    branch("0f 83", "absent")
    emit("48 8b 00")
    emit("48 8b 04 d0 48 85 c0")
    branch("0f 84", "absent")

    # ULadderDataBase owns each pair of FIntVectors and local warp ids.
    emit("44 8b 4c 24 28 41 83 f9 05")
    branch("0f 86", "coordinate")
    emit("41 83 f9 07")
    branch("0f 86", "height")
    emit("41 83 f9 09")
    branch("0f 86", "warp")
    emit(f"41 83 f9 {ord('I') - 48:02x}")
    branch("0f 84", "identity")
    emit(f"41 83 f9 {ord('T') - 48:02x}")
    branch("0f 84", "type")
    emit("48 8b 40 28 48 85 c0")
    branch("0f 84", "absent")
    for label, instructions in (
        ("identity", "8b 40 0c"),
        ("type", "0f b6 40 30"),
        ("coordinate", "42 8b 44 88 34"),
        ("height", "42 0f be 44 08 46"),
        ("warp", "42 8b 44 88 38"),
        ("count", "89 c8"),
    ):
        mark(label)
        emit(instructions)
        branch("e9", "return")
    for label, error in (("absent", ABSENT), ("unavailable", UNAVAILABLE), ("layout", LAYOUT)):
        mark(label)
        value(error)
        branch("e9", "return")
    mark("return")
    emit("48 83 c4 38 c3")
    for label, number in (("invalid", INVALID), ("marker", MARKER)):
        mark(label)
        value(number)
        emit("c3")

    if stub + len(code) > limit:
        raise ValueError("Ladder probe exceeds its reserved executable padding")
    for position, target in branches:
        destination = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, destination - (stub + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(fallback), callback(stub)), (stub, b"\xcc" * len(code), bytes(code))


def _verify_base(executable, data, *, optional_host, trap_read, turret_read):
    mode = terrain.isolated_path(executable)
    if turret_read:
        terrain.apply_patches(data, turret.patches(), reverse=True)
    if trap_read:
        terrain.apply_patches(data, trap.patches(), reverse=True)
    if optional_host:
        if mode != "title-pvp":
            raise ValueError("Native confirmation requires the isolated title PvP host")
        terrain.apply_patches(data, host.patches(), reverse=True)
    terrain.verify_stock(data)


def verify_ladder_read_bridge(executable: Path, *, optional_host=False, trap_read=False, turret_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    _verify_base(executable, data, optional_host=optional_host, trap_read=trap_read, turret_read=turret_read)


def patch_lab_copy(executable: Path, *, optional_host=False, trap_read=False, turret_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    _verify_base(executable, data[:], optional_host=optional_host, trap_read=trap_read, turret_read=turret_read)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
