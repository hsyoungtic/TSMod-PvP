"""Mirror authoritative poison, blind and sleep changes in the isolated PvP guest."""

from pathlib import Path
import struct
import tempfile

import status_duration_lab as duration
import terrain_lab as terrain


BINDING = 0x637F3A
STUB = 0x58D600
STOCK_ADD = 0xED40B0
TO_FNAME = 0x137A580
FIND_EFFECT_ROW = 0xC9F9B0
REMOVE_EFFECT = 0xDD4790
APPLY_EFFECT = 0xDD10D0

ORIGINS = (
    ("P", 2, "POISON", "POISON_THROW"),
    ("S", 3, "SLEEP", "SLEEPY_DAGGER"),
    ("B", 4, "BLIND", "BLIND_ARROW"),
    ("T", 3, "SLEEP", "TRANQUILIZER"),
    ("K", 3, "SLEEP", "BREAK_SKULL"),
    ("G", 2, "POISON", "POISON_DANCE"),
)


def patches():
    code = bytearray()
    labels = {}
    relocations = []

    def emit(text):
        code.extend(bytes.fromhex(text))

    def relative(opcode, target):
        emit(opcode)
        relocations.append((len(code), target))
        code.extend(b"\0" * 4)

    def mark(label):
        labels[label] = STUB + len(code)

    # AddBuffDebuffToUnit's typed callback receives two NUL-terminated strings.
    # A stock parameter must reach the stock callback with RCX and RDX intact.
    emit("48 85 d2")
    relative("0f 84", STOCK_ADD)
    emit("80 3a 40")                         # '@'
    relative("0f 85", STOCK_ADD)
    for prefix, enum, _, _ in ORIGINS:
        emit(f"80 7a 01 {ord(prefix):02x}")   # compare prefix byte
        relative("0f 85", f"next_{prefix}")
        emit(f"41 b8 {enum:02x} 00 00 00")    # r8d = native effect enum
        relative("4c 8d 15", f"rows_{prefix}") # r10 = origin record
        relative("e9", "parse")
        mark(f"next_{prefix}")
    relative("e9", STOCK_ADD)
    mark("parse")
    emit("44 0f b6 4a 02 41 83 e9 30")      # remaining turns '0'..'9'
    emit("41 83 f9 09")
    relative("0f 87", STOCK_ADD)
    emit("80 7a 03 3a")                     # ':'
    relative("0f 85", STOCK_ADD)

    # Frame +0x20..0x30 is the outgoing stack-argument area. Keep the two
    # borrowed shared-reference pairs in their stock actor fields and pass
    # their addresses only within the synchronous Lua call.
    emit("48 83 ec 68 44 89 44 24 38 44 89 4c 24 3c")
    emit("4c 89 54 24 60")                  # origin record
    emit("48 83 c2 04 48 89 54 24 40")      # source name
    relative("e8", duration.FIND_ACTOR)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("48 05 b8 06 00 00 48 8b 08 48 85 c9")
    relative("0f 84", "done")
    emit("48 89 44 24 48 83 7c 24 3c 00")   # target pair, desired turns
    relative("0f 84", "remove")

    emit("48 8b 4c 24 40 80 39 00")         # require a live source for application
    relative("0f 84", "done")
    relative("e8", duration.FIND_ACTOR)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("48 05 b8 06 00 00 48 83 38 00")
    relative("0f 84", "done")
    emit("48 89 44 24 40 48 8b 54 24 60")   # source pair, origin record
    emit("48 8d 42 20")                     # attack string follows the 32-byte effect slot
    emit("48 89 44 24 58 48 8d 4c 24 50 41 b8 01 00 00 00")
    relative("e8", TO_FNAME)
    emit("48 8d 4c 24 50 ba 01 00 00 00")
    relative("e8", FIND_EFFECT_ROW)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("8b 4c 24 38 38 48 20")             # verify the resolved row's status enum
    relative("0f 85", "done")
    emit("48 89 44 24 50 48 8b 54 24 58 48 8d 4c 24 58 41 b8 01 00 00 00")
    relative("e8", TO_FNAME)
    emit("48 83 7c 24 58 00")
    relative("0f 84", "done")

    # Remove first so replacement has the requested source, origin and turns
    # without the native same-status refresh rules. Zero is removal only.
    mark("remove")
    emit("4c 8b 44 24 48 49 8b 08 48 81 c1 80 01 00 00 8b 54 24 38")
    relative("e8", REMOVE_EFFECT)
    emit("8b 44 24 3c 85 c0")
    relative("0f 84", "done")
    emit("83 e8 03 83 7c 24 38 03")         # poison and blind start at 3 turns
    relative("0f 85", "duration_delta")
    emit("ff c0")                           # sleep starts at 2 turns
    mark("duration_delta")
    emit("89 44 24 28")                     # native argument is additive
    emit("c7 44 24 20 00 00 00 00 48 8d 44 24 58 48 89 44 24 30")
    emit("4c 8b 4c 24 50 4c 8b 44 24 48 48 8b 54 24 40")
    emit("49 8b 08 48 81 c1 80 01 00 00")   # target status manager
    relative("e8", APPLY_EFFECT)
    mark("done")
    emit("48 83 c4 68 c3")

    for prefix, _, effect, attack in ORIGINS:
        mark(f"rows_{prefix}")
        effect_id = f"BATTLE_STATUSEFFECT_{effect}".encode("ascii")
        code.extend(effect_id.ljust(32, b"\0"))
        code.extend(f"BATTLE_ATTACKPARAM_ABILITY_{attack}".encode("ascii") + b"\0")
    for offset, target in relocations:
        target = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, offset, target - (STUB + offset + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    return (BINDING, callback(STOCK_ADD), callback(STUB)), (STUB, b"\xcc" * len(code), bytes(code))


def verify_base(executable, data, terrain_bridge, overheal_bridge):
    if terrain.isolated_path(executable) != "title-pvp-peer":
        raise ValueError("The status write bridge requires the isolated guest lab executable")
    terrain.apply_patches(data, duration.patches(), reverse=True)
    duration.verify_base(executable, data, False, terrain_bridge, overheal_bridge)


def patch_lab_copy(executable: Path, *, terrain_bridge=False, overheal_bridge=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    verify_base(executable, data[:], terrain_bridge, overheal_bridge)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_status_write_bridge(executable: Path, *, terrain_bridge=False, overheal_bridge=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    verify_base(executable, data, terrain_bridge, overheal_bridge)
