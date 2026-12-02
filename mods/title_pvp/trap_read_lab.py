"""Read formal traps through the isolated Win64 CheckTrapOnMap binding."""

from pathlib import Path
import struct
import tempfile

import optional_host as host
import terrain_lab as terrain


BINDING = 0x638F4E
STUB = 0x58D200
STUB_END = 0x58D400
STOCK_CHECK = 0xED9DB0
GET_MANAGER = 0xF8C6C0
FIND_TRAP = 0xF8E5F0
FIND_NAME = 0x137A580


def patches(stub=STUB, limit=STUB_END):
    code = bytearray()
    labels = {}
    references = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(label):
        labels[label] = stub + len(code)

    def branch(opcode, target):
        emit(opcode)
        references.append((len(code), target))
        code.extend(b"\0" * 4)

    # @T: identifies the bridge. @T:xxxYYY[:Owner] reads a tile by
    # three decimal digits per coordinate and optionally matches an owner FName.
    emit("48 85 c9")
    branch("0f 84", STOCK_CHECK)
    emit("80 39 40")
    branch("0f 85", STOCK_CHECK)
    emit("80 79 01 54")
    branch("0f 85", STOCK_CHECK)
    emit("80 79 02 3a")
    branch("0f 85", STOCK_CHECK)
    emit("48 83 c1 03 80 39 00")
    branch("0f 85", "read")
    emit("b8 10 96 ff ff c3")                    # -27120, independent of battle initialization

    mark("read")
    emit("48 83 ec 38 31 c0 48 89 44 24 28")     # shadow space, x, y, optional FName
    for offset in (0x20, 0x24):
        branch("e8", "coordinate")
        emit("3d ff 00 00 00")
        branch("0f 87", "invalid")
        emit(f"89 44 24 {offset:02x}")
    emit("80 39 00")
    branch("0f 84", "lookup")
    emit("80 39 3a")
    branch("0f 85", "invalid")

    # Validate before calling FName's find-only constructor. RDX retains the
    # start of the name while RCX walks its nul-terminated ASCII identifier.
    emit("48 ff c1 48 89 ca 45 31 c0")
    mark("owner_character")
    emit("0f b6 01 84 c0")
    branch("0f 84", "owner_end")
    emit("41 83 f8 40")
    branch("0f 83", "invalid")
    emit("44 8d 48 d0 41 83 f9 09")
    branch("0f 86", "owner_next")
    emit("3c 5f")
    branch("0f 84", "owner_next")
    emit("0c 20 2c 61 3c 19")
    branch("0f 87", "invalid")
    mark("owner_next")
    emit("48 ff c1 41 ff c0")
    branch("e9", "owner_character")
    mark("owner_end")
    emit("45 85 c0")
    branch("0f 84", "invalid")
    emit("48 8d 4c 24 28 45 31 c0")
    branch("e8", FIND_NAME)
    emit("48 83 7c 24 28 00")
    branch("0f 84", "owner_mismatch")

    mark("lookup")
    branch("e8", GET_MANAGER)
    emit("48 85 c0")
    branch("0f 84", "unavailable")
    emit("48 89 c1 8b 54 24 20 44 8b 44 24 24")
    branch("e8", FIND_TRAP)
    emit("48 85 c0")
    branch("0f 84", "absent")
    emit("48 8b 4c 24 28 48 85 c9")
    branch("0f 84", "pack")
    emit("48 3b 48 54")
    branch("0f 85", "owner_mismatch")

    # The native result is borrowed on the battle thread. No game call or
    # persistent reference occurs after the lookup. Each result field is a byte.
    mark("pack")
    emit("0f b6 48 30 0f b6 50 3c c1 e2 08 09 d1")  # kind and direction
    emit("0f b6 50 3d c1 e2 10 09 d1")              # native side
    emit("31 d2 80 b8 b0 00 00 00 00 0f 95 c2")     # trigger flag
    emit("c1 e2 18 8d 04 11 48 83 c4 38 c3")

    for label, error in (("absent", -1), ("invalid", -2), ("unavailable", -3), ("owner_mismatch", -4)):
        mark(label)
        emit("b8")
        code.extend(struct.pack("<i", error))
        emit("48 83 c4 38 c3")

    # Private leaf routine. Advance RCX only over known digits and stop at nul.
    mark("coordinate")
    emit("31 c0 41 b8 03 00 00 00")
    mark("digit")
    emit("44 0f b6 09 41 83 e9 30 41 83 f9 09")
    branch("0f 87", "bad_digit")
    emit("6b c0 0a 44 01 c8 48 ff c1 41 ff c8")
    branch("0f 85", "digit")
    emit("c3")
    mark("bad_digit")
    emit("b8 ff ff ff ff c3")

    if stub + len(code) > limit:
        raise ValueError("Trap probe exceeds its reserved executable padding")
    for position, target in references:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, address - (stub + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(STOCK_CHECK), callback(stub)), (stub, b"\xcc" * len(code), bytes(code))


def _verify_base(executable, data, *, optional_host):
    mode = terrain.isolated_path(executable)
    if optional_host:
        if mode != "title-pvp":
            raise ValueError("Native confirmation requires the isolated title PvP host")
        terrain.apply_patches(data, host.patches(), reverse=True)
    terrain.verify_stock(data)


def verify_trap_read_bridge(executable: Path, *, optional_host=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    _verify_base(executable, data, optional_host=optional_host)


def patch_lab_copy(executable: Path, *, optional_host=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    _verify_base(executable, data[:], optional_host=optional_host)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
