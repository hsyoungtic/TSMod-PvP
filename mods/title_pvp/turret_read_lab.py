"""Read the stock turret registry in an isolated Win64 effects lab."""

from pathlib import Path
import struct
import tempfile

import optional_host as host
import terrain_lab as terrain
import trap_read_lab as trap


BINDING = 0x638F32
STUB = 0x58D600
STUB_END = 0x58D800
STOCK_CHECK = 0xED7D90
GET_MANAGER = 0xF8C730
WORLD_TO_GRID = 0xF88090
SET_TURRET_CAMP = 0xDEE2C0
SET_UNIT_FACTION = 0xDEE2E0
GET_UNIT_TEAM = 0xDE4F60
MARKER = -27121
MAX_ENTRIES = 64


def patches(*, stub=None, limit=None, read_hp=False):
    stub = STUB if stub is None else stub
    limit = STUB_END if limit is None else limit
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

    def result(label, value):
        mark(label)
        emit("b8")
        code.extend(struct.pack("<i", value))
        emit("c3")

    # Non-reserved arguments retain the stock callback and its original ABI.
    emit("48 85 c9")
    branch("0f 84", STOCK_CHECK)
    for index, character in enumerate(b"@U:"):
        emit(f"80 79 {index:02x} {character:02x}")
        branch("0f 85", STOCK_CHECK)
    emit("0f b6 51 03 85 d2")
    branch("0f 84", "marker")
    emit("80 fa 43")
    branch("0f 84", "count_request")

    # Indexed queries accept exactly one command and two decimal digits.
    for command in (b"IPDASHLM" if read_hp else b"IPDAS"):
        emit(f"80 fa {command:02x}")
        branch("0f 84", "index_request")
    branch("e9", "invalid")
    mark("index_request")
    emit("44 0f b6 41 04 41 83 e8 30 41 83 f8 09")
    branch("0f 87", "invalid")
    emit("44 0f b6 49 05 41 83 e9 30 41 83 f9 09")
    branch("0f 87", "invalid")
    emit("80 79 06 00")
    branch("0f 85", "invalid")
    emit(f"45 6b c0 0a 45 01 c8 41 83 f8 {MAX_ENTRIES - 1:02x}")
    branch("0f 87", "invalid")
    branch("e9", "read")
    mark("count_request")
    emit("80 79 04 00")
    branch("0f 85", "invalid")
    emit("45 31 c0")

    mark("read")
    emit("48 83 ec 48 89 54 24 20 44 89 44 24 24")
    branch("e8", GET_MANAGER)
    emit("48 85 c0")
    branch("0f 84", "unavailable")
    # UTurretManager::turretObjects is a TArray<ANeweraTurretGimmick*>.
    # The native register/removal functions own its lifetime and compaction.
    emit(f"8b 48 48 83 f9 {MAX_ENTRIES:02x}")
    branch("0f 87", "layout")
    emit("3b 48 4c")
    branch("0f 8f", "layout")
    emit("8b 54 24 20 80 fa 43")
    branch("0f 84", "count")
    emit("44 8b 44 24 24 41 39 c8")
    branch("0f 83", "absent")
    emit("48 8b 40 40 48 85 c0")
    branch("0f 84", "layout")
    emit("4a 8b 04 c0 48 85 c0")
    branch("0f 84", "absent")

    emit("80 fa 49")
    branch("0f 84", "identity")
    emit("80 fa 44")
    branch("0f 84", "direction")
    emit("80 fa 41")
    branch("0f 84", "attack_count")
    emit("80 fa 53")
    branch("0f 84", "sequence_count")

    if read_hp:
        for command in b"HLM":
            emit(f"80 fa {command:02x}")
            branch("0f 84", "attributes")

    # Use the same root transform and conversion as the stock Lua grid
    # reader's non-unit actor path. The conversion only writes the scratch
    # output and returns signed grid coordinates.
    emit("48 8b 80 30 01 00 00 48 85 c0")
    branch("0f 84", "position_unavailable")
    emit("4c 8d 80 d0 01 00 00 48 8d 4c 24 30")
    branch("e8", WORLD_TO_GRID)
    emit("8b 44 24 30 8b 4c 24 34 3d ff 00 00 00")
    branch("0f 87", "position_unavailable")
    emit("81 f9 ff 00 00 00")
    branch("0f 87", "position_unavailable")
    emit("c1 e1 08 09 c8")
    branch("e9", "return")
    for label, opcode in (
        ("count", "89 c8"),
        ("identity", "8b 40 0c"),
        ("direction", "8b 80 a8 02 00 00"),
        ("attack_count", "8b 80 a0 02 00 00"),
        ("sequence_count", "8b 80 a4 02 00 00"),
    ):
        mark(label)
        emit(opcode)
        branch("e9", "return")
    if read_hp:
        mark("attributes")
        # Retrieve and release the same shared attributes as GetUnitStatus.
        emit("31 c9 48 89 4c 24 30 48 89 4c 24 38")
        emit("48 8d 88 20 02 00 00 48 8b 01 48 8d 54 24 30 ff 50 48")
        emit("c7 44 24 28 ff ff ff ff 48 8b 4c 24 30 48 85 c9")
        branch("0f 84", "release_attributes")
        emit("8b 54 24 20 80 fa 48")
        branch("0f 85", "set_camp")
        emit("48 8b 01 ff 90 b0 00 00 00 89 44 24 28")
        branch("e9", "release_attributes")
        mark("set_camp")
        # The registry identifies the turret actor. Stock construction can
        # represent it as either a camp gimmick or a regular team unit.
        emit("80 b9 04 01 00 00 04")
        branch("0f 85", "set_team")
        emit("83 ea 4c")
        branch("e8", SET_TURRET_CAMP)
        emit("48 8b 4c 24 30 0f b6 81 0e 04 00 00")
        branch("e9", "store_camp")
        mark("set_team")
        emit("0f b6 81 04 01 00 00 83 e8 01 83 f8 01")
        branch("0f 87", "release_attributes")
        emit("83 ea 4b")
        branch("e8", SET_UNIT_FACTION)
        emit("48 8b 4c 24 30")
        branch("e8", GET_UNIT_TEAM)
        emit("0f b6 c0")
        mark("store_camp")
        emit("89 44 24 28")
        mark("release_attributes")
        emit("48 8b 4c 24 38 48 85 c9")
        branch("0f 84", "hp_result")
        emit("83 69 08 01")
        branch("0f 85", "hp_result")
        emit("48 8b 01 ff 10 48 8b 4c 24 38 83 69 0c 01")
        branch("0f 85", "hp_result")
        emit("48 8b 01 ba 01 00 00 00 ff 50 08")
        mark("hp_result")
        emit("8b 44 24 28")
        branch("e9", "return")
    for label, error in (
        ("absent", -1), ("unavailable", -3), ("layout", -4), ("position_unavailable", -5),
    ):
        mark(label)
        emit("b8")
        code.extend(struct.pack("<i", error))
        branch("e9", "return")
    mark("return")
    emit("48 83 c4 48 c3")
    result("invalid", -2)
    result("marker", MARKER)

    if stub + len(code) > limit:
        raise ValueError("Turret probe exceeds its reserved executable padding")
    for position, target in branches:
        destination = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, destination - (stub + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(STOCK_CHECK), callback(stub)), (stub, b"\xcc" * len(code), bytes(code))


def _verify_base(executable, data, *, optional_host, trap_read):
    mode = terrain.isolated_path(executable)
    if trap_read:
        terrain.apply_patches(data, trap.patches(), reverse=True)
    if optional_host:
        if mode != "title-pvp":
            raise ValueError("Native confirmation requires the isolated title PvP host")
        terrain.apply_patches(data, host.patches(), reverse=True)
    terrain.verify_stock(data)


def verify_turret_read_bridge(executable: Path, *, optional_host=False, trap_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    _verify_base(executable, data, optional_host=optional_host, trap_read=trap_read)


def patch_lab_copy(executable: Path, *, optional_host=False, trap_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    _verify_base(executable, data[:], optional_host=optional_host, trap_read=trap_read)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
