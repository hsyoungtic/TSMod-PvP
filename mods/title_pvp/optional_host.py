"""Prepare the native confirmation bridge in a disposable Win64 lab copy."""

import hashlib
from pathlib import Path
import struct
import tempfile


STOCK_SHA256 = "20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889"
ENTRY = 0xEDCFA9
STUB = 0x58D140
NATIVE_AI = 0xDEA9F0
NATIVE_CONFIRM = 0xDF5790


def jump(rva, target):
    return b"\xE9" + struct.pack("<i", target - (rva + 5))


def patches():
    # Both jumps are tail calls with the stock RCX and stack layout.
    test_modes = bytes.fromhex("80 b9 e8 00 00 00 0d 74 0e 80 b9 e8 00 00 00 20 74 05")
    stub = (test_modes + jump(STUB + len(test_modes), NATIVE_AI)
            + bytes.fromhex("b2 0f") + jump(STUB + len(test_modes) + 7, NATIVE_CONFIRM))
    return (ENTRY, jump(ENTRY, NATIVE_AI), jump(ENTRY, STUB)), (STUB, b"\xCC" * len(stub), stub)


def file_offset(data, rva):
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("Invalid PE signature")
    count = struct.unpack_from("<H", data, pe + 6)[0]
    header_size = struct.unpack_from("<H", data, pe + 20)[0]
    table = pe + 24 + header_size
    for index in range(count):
        section = table + 40 * index
        _, address, raw_size, raw_offset = struct.unpack_from("<IIII", data, section + 8)
        if address <= rva < address + raw_size:
            return raw_offset + rva - address
    raise ValueError(f"Missing file data at RVA 0x{rva:x}")


def patch_lab_copy(executable: Path):
    expected = ("pvp_lab", "title-pvp", "runtime", "TRIANGLE_STRATEGY", "Binaries", "Win64",
                "TRIANGLE_STRATEGY-Win64-Shipping.exe")
    if tuple(part.lower() for part in executable.resolve().parts[-len(expected):]) != tuple(
            part.lower() for part in expected):
        raise ValueError("The native confirmation bridge requires the isolated host lab copy")
    original = executable.read_bytes()
    if hashlib.sha256(original).hexdigest() != STOCK_SHA256:
        raise ValueError("The host lab executable differs from the supported Steam build")
    modified = bytearray(original)
    for rva, expected_bytes, replacement in patches():
        offset = file_offset(original, rva)
        if original[offset:offset + len(expected_bytes)] != expected_bytes:
            raise ValueError(f"Unexpected host bridge bytes at RVA 0x{rva:x}")
        modified[offset:offset + len(replacement)] = replacement
    # Replace this file by rename, so an existing hard link cannot alter stock.
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(modified)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_host_bridge(path: Path):
    data = bytearray(path.read_bytes())
    for rva, expected_bytes, replacement in patches():
        offset = file_offset(data, rva)
        if data[offset:offset + len(replacement)] != replacement:
            raise ValueError("Start the host lab with --optional-host before enabling --optional-targets")
        data[offset:offset + len(expected_bytes)] = expected_bytes
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256:
        raise ValueError("The host bridge does not match the supported Steam build")
