"""Read native status durations and live row identities in the isolated PvP lab."""

from pathlib import Path
import struct
import tempfile

import optional_host as host
import overheal_lab as overheal
import terrain_lab as terrain


BINDING = 0x637F56
STUB = 0x58D500
LIVE_SLOT_STUB = 0x58DA00
ROW_NAME_STUB = 0x58DE20
SOURCE_STUB = 0x58DEA0
ATTACK_STUB = 0x58D910
STOCK_COUNT = 0xEE5830
FIND_ACTOR = 0xEDEAE0
REMAINING_TURNS = 0xDBD590
TO_FNAME = 0x137A580
FIND_EFFECT_ROW = 0xC9F9B0
PIN_SOURCE = 0xDBD6B0
GET_STATUS_ATTACK = 0xDB8160
NONSTACKING_ENUMS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 22, 29, 30, 31, 34, 35, 36, 41, 44, 45, 48)


def patches():
    code = bytearray()
    labels = {}
    branches = []

    def emit(text):
        code.extend(bytes.fromhex(text))

    def branch(opcode, target):
        emit(opcode)
        branches.append((len(code), target))
        code.extend(b"\0" * 4)

    def mark(name):
        labels[name] = STUB + len(code)

    emit("48 85 c9")                        # test actor name pointer
    branch("0f 84", STOCK_COUNT)
    emit("80 39 40")                        # first byte '@'
    branch("0f 85", STOCK_COUNT)
    emit("ba 02 00 00 00 80 79 01 50")      # poison enum = 2, second byte 'P'
    branch("0f 84", "suffix")
    emit("ba 03 00 00 00 80 79 01 53")      # sleep enum = 3, second byte 'S'
    branch("0f 84", "suffix")
    emit("ba 04 00 00 00 80 79 01 42")      # blind enum = 4, second byte 'B'
    branch("0f 85", "live_slot")
    mark("suffix")
    emit("80 79 02 3a")                     # third byte ':'
    branch("0f 85", STOCK_COUNT)
    emit("80 79 03 00")
    branch("0f 85", "lookup")
    emit("b8 ff ff ff ff c3")               # empty name is the capability query
    mark("lookup")
    emit("48 83 ec 38 89 54 24 20")         # Win64 shadow space and saved enum
    emit("48 83 c1 03")                     # skip reserved prefix
    branch("e8", FIND_ACTOR)
    emit("48 85 c0")
    branch("0f 84", "missing")
    emit("48 8b 88 b8 06 00 00 48 85 c9")  # actor -> battle unit
    branch("0f 84", "missing")
    emit("48 81 c1 80 01 00 00")            # battle unit -> status manager
    emit("8b 54 24 20 4c 8d 44 24 24")      # enum and out duration
    branch("e8", REMAINING_TURNS)
    emit("8b 44 24 24 48 83 c4 38 c3")      # return out duration (0 if absent)
    mark("missing")
    emit("b8 fe ff ff ff 48 83 c4 38 c3")   # unknown actor is distinct from absent status
    mark("live_slot")
    # @L<enum+0x40><field>:<actor>, with field 0 for remaining turns or uses and 1/2 for
    # the engine-local FName index/number of the actual live row.
    emit("80 79 01 4c")
    branch("0f 85", ROW_NAME_STUB)
    emit("0f b6 51 02 83 ea 40 83 fa 3f")
    branch("0f 87", STOCK_COUNT)
    emit("49 ba")
    code.extend(struct.pack("<Q", sum(1 << enum for enum in NONSTACKING_ENUMS)))
    emit("49 0f a3 d2")                     # accept only verified nonstacking layouts
    branch("0f 83", STOCK_COUNT)
    emit("44 0f b6 41 03 41 83 e8 30 41 83 f8 02")
    branch("0f 87", STOCK_COUNT)
    emit("80 79 04 3a")
    branch("0f 85", STOCK_COUNT)
    branch("e9", LIVE_SLOT_STUB)
    for position, target in branches:
        target = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, target - (STUB + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    if STUB + len(code) > 0x58D600:
        raise ValueError("Status query exceeds its reserved executable space")
    return (
        (BINDING, callback(STOCK_COUNT), callback(STUB)),
        (STUB, b"\xcc" * len(code), bytes(code)),
        live_slot_patch(),
        row_name_patch(),
        source_patch(),
        attack_patch(),
    )


def live_slot_patch():
    code = bytearray()
    labels = {}
    branches = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(label):
        labels[label] = LIVE_SLOT_STUB + len(code)

    def branch(opcode, target):
        emit(opcode)
        branches.append((len(code), target))
        code.extend(b"\0" * 4)

    emit("48 83 ec 38 89 54 24 20 44 89 44 24 24 48 83 c1 05")
    branch("e8", FIND_ACTOR)
    emit("48 85 c0")
    branch("0f 84", "missing")
    emit("48 8b 80 b8 06 00 00 48 85 c0")
    branch("0f 84", "missing")
    emit("48 05 80 01 00 00 44 8b 40 30 44 3b 40 5c")
    branch("0f 84", "absent")
    emit("44 8b 48 70 45 85 c9")
    branch("0f 8e", "missing")
    emit("41 ff c9 44 8b 54 24 20 45 21 d1")
    emit("48 8d 50 60 48 8b 4a 08 48 85 c9 48 0f 44 ca")
    emit("42 8b 14 89 4c 8b 58 28 4d 85 db")
    branch("0f 84", "missing")
    emit("45 89 c1")                        # bound chain traversal by the slot count
    mark("find")
    emit("83 fa ff")
    branch("0f 84", "absent")
    emit("44 39 c2")
    branch("0f 83", "missing")
    emit("41 ff c9")
    branch("0f 88", "missing")
    emit("48 63 ca 48 c1 e1 06 4c 01 d9 44 38 11")
    branch("0f 84", "found")
    emit("8b 51 38")
    branch("e9", "find")
    mark("found")
    emit("48 8b 49 18 48 85 c9")
    branch("0f 84", "missing")
    emit("8b 41 40 8b 54 24 24 85 d2")
    branch("0f 84", "done")
    emit("48 8b 49 30 48 85 c9")
    branch("0f 84", "missing")
    emit("8b 44 91 04")                     # row +8 is index, row +12 is number
    branch("e9", "done")
    mark("absent")
    emit("31 c0")
    branch("e9", "done")
    mark("missing")
    emit("b8 fe ff ff ff")
    mark("done")
    emit("48 83 c4 38 c3")
    for position, target in branches:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, address - (LIVE_SLOT_STUB + position + 4))
    if LIVE_SLOT_STUB + len(code) > terrain.STUB:
        raise ValueError("Live status query exceeds its reserved executable space")
    return LIVE_SLOT_STUB, b"\xcc" * len(code), bytes(code)


def row_name_patch():
    code = bytearray()
    branches = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def branch(opcode, address):
        emit(opcode)
        branches.append((len(code), address))
        code.extend(b"\0" * 4)

    # @F<field>:<row> resolves a known status row without inserting a name.
    emit("80 79 01 46")
    branch("0f 85", ATTACK_STUB)
    emit("0f b6 41 02 83 e8 31 83 f8 01")
    branch("0f 87", STOCK_COUNT)
    emit("80 79 03 3a")
    branch("0f 85", STOCK_COUNT)
    emit("48 83 ec 38 89 44 24 20 48 8d 51 04 48 8d 4c 24 28 45 31 c0")
    branch("e8", TO_FNAME)
    emit("48 8d 4c 24 28 ba 01 00 00 00")
    branch("e8", FIND_EFFECT_ROW)
    emit("48 85 c0 74 0d 8b 4c 24 20 8b 44 88 08 48 83 c4 38 c3")
    emit("b8 fe ff ff ff 48 83 c4 38 c3")
    for position, address in branches:
        struct.pack_into("<i", code, position, address - (ROW_NAME_STUB + position + 4))
    if ROW_NAME_STUB + len(code) > SOURCE_STUB:
        raise ValueError("Status row name query exceeds its reserved executable space")
    return ROW_NAME_STUB, b"\xcc" * len(code), bytes(code)


def source_patch():
    code = bytearray()
    labels = {}
    branches = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(label):
        labels[label] = SOURCE_STUB + len(code)

    def branch(opcode, address):
        emit(opcode)
        branches.append((len(code), address))
        code.extend(b"\0" * 4)

    # @Q<enum+0x40>:<target>:<candidate>. Return 1 for a match, 0 for
    # a different live source, 2 for an empty weak source, or -2 on failure.
    emit("80 79 01 51")
    branch("0f 85", STOCK_COUNT)
    emit("80 79 02 3a 75 06 b8 ff ff ff ff c3")  # @Q: capability probe
    emit("0f b6 41 02 83 e8 40 83 f8 3f")
    branch("0f 87", STOCK_COUNT)
    emit("49 ba")
    code.extend(struct.pack("<Q", sum(1 << enum for enum in NONSTACKING_ENUMS)))
    emit("49 0f a3 c2")
    branch("0f 83", STOCK_COUNT)
    emit("80 79 03 3a")
    branch("0f 85", STOCK_COUNT)
    emit("48 81 ec 88 00 00 00 89 44 24 44")
    emit("48 83 c1 04 45 31 c0 48 8d 54 24 48")
    mark("copy_target")
    emit("42 8a 04 01 84 c0")
    branch("0f 84", "missing")
    emit("3c 3a")
    branch("0f 84", "candidate")
    emit("42 88 04 02 41 ff c0 41 83 f8 3f")
    branch("0f 86", "copy_target")
    branch("e9", "missing")
    mark("candidate")
    emit("42 c6 04 02 00 4a 8d 4c 01 01")
    branch("e8", FIND_ACTOR)
    emit("48 85 c0")
    branch("0f 84", "save_candidate")
    emit("48 8b 80 b8 06 00 00")
    mark("save_candidate")
    emit("48 89 44 24 30 48 8d 4c 24 48")
    branch("e8", FIND_ACTOR)
    emit("48 85 c0")
    branch("0f 84", "missing")
    emit("48 8b 88 b8 06 00 00 48 85 c9")
    branch("0f 84", "missing")
    emit("48 81 c1 80 01 00 00 48 8d 54 24 20 44 8b 44 24 44")
    branch("e8", PIN_SOURCE)
    emit("48 8b 00 48 85 c0")
    branch("0f 84", "empty_source")
    emit("48 3b 44 24 30 0f 94 c0 0f b6 c0")
    branch("e9", "release")
    mark("empty_source")
    emit("b8 02 00 00 00")
    mark("release")
    emit("89 44 24 40 48 8b 4c 24 28 48 85 c9")
    branch("0f 84", "result")
    # Stock DE7525..DE7544: release the promoted pair before returning.
    emit("83 69 08 01")
    branch("0f 85", "result")
    emit("48 89 4c 24 38 48 8b 01 ff 10 48 8b 4c 24 38 83 69 0c 01")
    branch("0f 85", "result")
    emit("4c 8b 01 ba 01 00 00 00 41 ff 50 08")
    mark("result")
    emit("8b 44 24 40")
    branch("e9", "done")
    mark("missing")
    emit("b8 fe ff ff ff")
    mark("done")
    emit("48 81 c4 88 00 00 00 c3")
    for position, address in branches:
        address = labels[address] if isinstance(address, str) else address
        struct.pack_into("<i", code, position, address - (SOURCE_STUB + position + 4))
    if SOURCE_STUB + len(code) > 0x58E000:
        raise ValueError("Status source query exceeds its reserved executable space")
    return SOURCE_STUB, b"\xcc" * len(code), bytes(code)


def attack_patch():
    code = bytearray()
    labels = {}
    branches = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(label):
        labels[label] = ATTACK_STUB + len(code)

    def branch(opcode, address):
        emit(opcode)
        branches.append((len(code), address))
        code.extend(b"\0" * 4)

    # @A<enum+0x40><field>:<actor> reads the slot's attack FName.
    # @N<field>:<attack> resolves a catalog attack FName on this machine.
    emit("80 79 01 41")
    branch("0f 85", "name")
    emit("0f b6 51 02 83 ea 40 83 fa 3f")
    branch("0f 87", STOCK_COUNT)
    emit("49 ba")
    code.extend(struct.pack("<Q", sum(1 << enum for enum in NONSTACKING_ENUMS)))
    emit("49 0f a3 d2")
    branch("0f 83", STOCK_COUNT)
    emit("44 0f b6 41 03 41 83 e8 31 41 83 f8 01")
    branch("0f 87", STOCK_COUNT)
    emit("80 79 04 3a")
    branch("0f 85", STOCK_COUNT)
    emit("48 83 ec 38 89 54 24 20 44 89 44 24 24 48 83 c1 05")
    branch("e8", FIND_ACTOR)
    emit("48 85 c0")
    branch("0f 84", "missing")
    emit("48 8b 88 b8 06 00 00 48 85 c9")
    branch("0f 84", "missing")
    emit("48 81 c1 80 01 00 00 48 8d 54 24 28 44 8b 44 24 20")
    branch("e8", GET_STATUS_ATTACK)
    branch("e9", "read")
    mark("name")
    emit("80 79 01 4e")
    branch("0f 85", SOURCE_STUB)
    emit("0f b6 41 02 83 e8 31 83 f8 01")
    branch("0f 87", STOCK_COUNT)
    emit("80 79 03 3a")
    branch("0f 85", STOCK_COUNT)
    emit("48 83 ec 38 89 44 24 24 48 8d 51 04 48 8d 4c 24 28 45 31 c0")
    branch("e8", TO_FNAME)
    mark("read")
    emit("8b 4c 24 24 8b 44 8c 28 48 83 c4 38 c3")
    mark("missing")
    emit("b8 fe ff ff ff 48 83 c4 38 c3")
    for position, address in branches:
        address = labels[address] if isinstance(address, str) else address
        struct.pack_into("<i", code, position, address - (ATTACK_STUB + position + 4))
    if ATTACK_STUB + len(code) > LIVE_SLOT_STUB:
        raise ValueError("Status attack query exceeds its reserved executable space")
    return ATTACK_STUB, b"\xcc" * len(code), bytes(code)


def patch_lab_copy(executable: Path, *, optional_host=False, terrain_bridge=False, overheal_bridge=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    verify_base(executable, data[:], optional_host, terrain_bridge, overheal_bridge)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_base(executable, data, optional_host, terrain_bridge, overheal_bridge):
    if overheal_bridge:
        overheal.apply_patches(data, reverse=True)
    overheal.verify_base(executable, data, optional_host=optional_host, terrain_bridge=terrain_bridge)


def verify_status_duration_bridge(executable: Path, *, optional_host=False, terrain_bridge=False,
                                  overheal_bridge=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    verify_base(executable, data, optional_host, terrain_bridge, overheal_bridge)
