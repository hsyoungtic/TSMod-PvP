"""Check the terrain patch against the installed stock PE and native call sites."""

from pathlib import Path
import struct
import sys
import tempfile

from capstone import CS_ARCH_X86, CS_MODE_64, Cs


MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
import optional_host
import terrain_lab as terrain


def verifies(stock):
    source = bytearray(stock.read_bytes())
    terrain.verify_stock(source)
    try:
        terrain.patch_lab_copy(stock)
    except ValueError as error:
        assert "isolated title PvP" in str(error)
    else:
        raise AssertionError("the patch accepted the original installation path")

    patch_entry, patch_stub, cursor_guard = terrain.patches()
    for rva, expected, _ in (patch_entry, patch_stub, cursor_guard):
        offset = terrain.file_offset(source, rva)
        assert source[offset:offset + len(expected)] == expected
    entry, _, callback = patch_entry
    assert entry + len(callback) + struct.unpack_from("<i", callback, 3)[0] == terrain.STUB
    disassembler = Cs(CS_ARCH_X86, CS_MODE_64)
    cursor_rva, cursor_stock, cursor_code = cursor_guard
    assert len(cursor_stock) == len(cursor_code)
    assert [(i.mnemonic, i.op_str) for i in disassembler.disasm(cursor_code, cursor_rva)] == [
        ("test", "rax, rax"), ("je", "0x10ac494"), ("lea", "rcx, [rax + 0x68]"),
        ("lea", "rdx, [rsp + 0x40]"), ("nop", ""),
    ]
    call = terrain.file_offset(source, cursor_rva + len(cursor_code))
    assert source[call:call + 5] == bytes.fromhex("e8 58 a8 2d 00")
    start, _, code = patch_stub
    instructions = list(disassembler.disasm(code, start))
    assert sum(instruction.size for instruction in instructions) == len(code)
    assert [int(i.op_str, 16) for i in instructions if i.mnemonic == "call"] == [
        0xF5BD40, 0xF77CF0, 0xF8CE90, 0x11ECDD0, 0xF73B40, 0xF77C40, 0xD689B0, 0xCF1A50,
        0xF77670, 0x1187A60, 0xF77670, 0xF77C40, 0x11E2150, 0xF77C40,
        0xF77CF0, 0x11ECDD0, 0xF77CF0,
    ]
    assert sum(i.mnemonic == "ja" and i.op_str == "0xf0c550" for i in instructions) == 2
    decoded = [(i.mnemonic, i.op_str) for i in instructions]
    assert ("lea", "r8d, [rcx - 0xc350]") in decoded
    assert ("lea", "r8d, [rcx - 0xea60]") in decoded
    assert ("lea", "r8d, [rcx - 0x11170]") in decoded
    assert ("lea", "r8d, [rcx - 0x13880]") in decoded
    assert ("cmp", "edx, 3") in decoded
    clear = decoded.index(("call", "0xd689b0"))
    read = decoded.index(("call", "0xcf1a50"))
    assert decoded[clear - 3:clear] == decoded[read - 3:read] == [
        ("mov", "rcx, qword ptr [rsp + 0x30]"),
        ("mov", "edx, dword ptr [rsp + 0x20]"),
        ("mov", "r8d, dword ptr [rsp + 0x24]"),
    ]
    assert decoded[read + 1:read + 3] == [("test", "al, al"), ("sete", "al")]

    with tempfile.TemporaryDirectory() as directory:
        for mode, with_host_patch in (("title-pvp", True), ("title-pvp-peer", False)):
            executable = (Path(directory) / "pvp_lab" / mode / "runtime"
                          / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
            executable.parent.mkdir(parents=True)
            executable.write_bytes(source)
            if with_host_patch:
                optional_host.patch_lab_copy(executable)
            terrain.patch_lab_copy(executable)
            terrain.verify_terrain_bridge(executable, optional_host=with_host_patch)
        try:
            terrain.verify_terrain_bridge(executable, optional_host=True)
        except ValueError as error:
            assert "isolated host" in str(error)
        else:
            raise AssertionError("the guest accepted the optional host variant")
    terrain.verify_stock(stock.read_bytes())


if __name__ == "__main__":
    stock_exe = MOD.parents[2] / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE
    verifies(stock_exe)
    print("Verified stock signatures, terrain call routes, and isolated host/guest patch round trips.")
