"""Read the stock MOVABLE flag in isolated title PvP movement probes."""

from pathlib import Path
import struct
import tempfile

import terrain_lab as terrain
from overheal_lab import verify_base


STUB = 0x58D180
MAP_MANAGER = 0xF5BDA0
CELL_HAS_FLAG = 0xF5E780


def patches():
    code = bytearray()

    def emit(hex_bytes):
        code.extend(bytes.fromhex(hex_bytes))

    def relative(opcode, target):
        emit(opcode)
        code.extend(struct.pack("<i", target - (STUB + len(code) + 4)))

    # IsFreezing(90000, 0) is the probe marker. For a cell, use
    # (91000 + X, 256 * Z + Y), with byte-sized X and Y and signed Z.
    emit("81 f9 90 5f 01 00 75 06 85 d2 0f 94 c0 c3")
    emit("44 8d 81 88 9c fe ff 41 81 f8 ff 00 00 00")
    relative("0f 87", terrain.IS_FREEZING)
    emit("48 83 ec 38")
    emit("44 89 44 24 20 0f b6 c2 89 44 24 24 c1 fa 08 89 54 24 28")
    relative("e8", MAP_MANAGER)
    emit("48 85 c0 74 18 48 89 c1 48 8d 54 24 20 41 b8 02 00 00 00 45 31 c9")
    relative("e8", CELL_HAS_FLAG)
    emit("eb 02 31 c0 48 83 c4 38 c3")

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (terrain.BINDING + 7))

    return (
        (terrain.BINDING, callback(terrain.IS_FREEZING), callback(STUB)),
        (STUB, b"\xcc" * len(code), bytes(code)),
        terrain.CURSOR_GUARD,
    )


def verify_base_image(executable, data, *, optional_host, buff_read):
    if buff_read:
        from buff_read_lab import patches as buff_patches
        terrain.apply_patches(data, buff_patches(write=terrain.isolated_path(executable) == "title-pvp-peer"),
                              reverse=True)
    verify_base(executable, data, optional_host=optional_host, terrain_bridge=False)


def verify_move_read_bridge(executable: Path, *, optional_host=False, buff_read=False):
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    verify_base_image(executable, data, optional_host=optional_host, buff_read=buff_read)


def patch_lab_copy(executable: Path, *, optional_host=False, buff_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    verify_base_image(executable, data[:], optional_host=optional_host, buff_read=buff_read)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        stream.write(data)
        temporary = Path(stream.name)
    try:
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
