"""Expose the stock overheal HP setter in an isolated title PvP lab."""

from pathlib import Path
import struct
import tempfile

import optional_host as host
import terrain_lab as terrain


ENTRY = 0xED4454
STUB = 0x58D400
ADD_HP = 0xDDA4C0


def patches(stub_rva=STUB):
    # This replaces only the call inside AddHP. At entry RCX is the battle unit,
    # EDX is the integer Lua argument, and R8D already contains the stock false flag.
    # Reserve 65537..131071 for absolute positive HP. A tail call keeps the
    # original stack and return address on both branches.
    stub = bytes.fromhex(
        "8d 82 ff ff fe ff"      # lea eax, [rdx - 65537]
        "3d fe ff 00 00"         # cmp eax, 65534
        "77 0f"                  # ja stock tail call
        "8d 50 01"               # lea edx, [rax + 1]
        "2b 91 08 04 00 00"      # sub edx, [rcx + 0x408]
        "41 b8 01 00 00 00"      # mov r8d, 1
    )
    stub += host.jump(stub_rva + len(stub), ADD_HP)

    def call(target):
        return b"\xe8" + struct.pack("<i", target - (ENTRY + 5))

    return (ENTRY, call(ADD_HP), call(stub_rva)), (stub_rva, b"\xcc" * len(stub), stub)


def apply_patches(data, *, reverse=False):
    for rva, stock, patched in patches():
        expected, replacement = (patched, stock) if reverse else (stock, patched)
        offset = host.file_offset(data, rva)
        if data[offset:offset + len(expected)] != expected:
            raise ValueError(f"Unexpected overheal bridge bytes at RVA 0x{rva:x}")
        data[offset:offset + len(expected)] = replacement


def verify_base(executable, data, *, optional_host, terrain_bridge):
    mode = terrain.isolated_path(executable)
    if optional_host and mode != "title-pvp":
        raise ValueError("The native confirmation bridge requires the isolated host lab executable")
    if terrain_bridge:
        terrain.apply_patches(data, terrain.patches(), reverse=True)
    if optional_host:
        terrain.apply_patches(data, host.patches(), reverse=True)
    terrain.verify_stock(data)


def patch_lab_copy(executable: Path, *, optional_host=False, terrain_bridge=False):
    terrain.isolated_path(executable)
    original = bytearray(executable.read_bytes())
    verify_base(executable, original[:], optional_host=optional_host, terrain_bridge=terrain_bridge)
    apply_patches(original)
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(original)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_overheal_bridge(executable: Path, *, optional_host=False, terrain_bridge=False):
    terrain.isolated_path(executable)
    original = bytearray(executable.read_bytes())
    apply_patches(original, reverse=True)
    verify_base(executable, original, optional_host=optional_host, terrain_bridge=terrain_bridge)
