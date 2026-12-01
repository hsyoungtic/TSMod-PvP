"""Read poison, blind and sleep turns through an isolated GetStatusEffectCount binding."""

from pathlib import Path
import struct
import tempfile

import optional_host as host
import overheal_lab as overheal
import terrain_lab as terrain


BINDING = 0x637F56
STUB = 0x58D500
STOCK_COUNT = 0xEE5830
FIND_ACTOR = 0xEDEAE0
REMAINING_TURNS = 0xDBD590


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
    branch("0f 85", STOCK_COUNT)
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
    for position, target in branches:
        target = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, position, target - (STUB + position + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(STOCK_COUNT), callback(STUB)), (STUB, b"\xcc" * len(code), bytes(code))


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
