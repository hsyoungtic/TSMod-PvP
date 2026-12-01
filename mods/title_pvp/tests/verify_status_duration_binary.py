"""Check the duration query and its fallback against the stock executable."""

from pathlib import Path
import os
import struct
import sys
import tempfile

from capstone import CS_ARCH_X86, CS_MODE_64, Cs

MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
import optional_host as host
import overheal_lab as overheal
import status_duration_lab as status
import terrain_lab as terrain


def verify(stock):
    source = stock.read_bytes()
    terrain.verify_stock(source)
    binding, stub, live_slot, row_name, source_query, attack_query = status.patches()
    for rva, expected, _ in status.patches():
        offset = host.file_offset(source, rva)
        assert source[offset:offset + len(expected)] == expected
    entry, _, callback = binding
    assert entry + len(callback) + struct.unpack_from("<i", callback, 3)[0] == status.STUB
    start, _, code = stub
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, start))
    assert sum(i.size for i in instructions) == len(code)
    assert [int(i.op_str, 16) for i in instructions if i.mnemonic == "call"] == [
        status.FIND_ACTOR, status.REMAINING_TURNS,
    ]
    assert sum(i.mnemonic in ("je", "jne", "ja", "jae") and int(i.op_str, 16) == status.STOCK_COUNT
               for i in instructions) == 7
    assert all(any(i.mnemonic == "mov" and i.op_str == f"edx, {enum}" for i in instructions)
               for enum in (2, 3, 4))
    assert any(i.mnemonic == "lea" and i.op_str == "r8, [rsp + 0x24]" for i in instructions)
    assert any(i.mnemonic == "mov" and i.op_str == "eax, dword ptr [rsp + 0x24]" for i in instructions)
    assert any(i.mnemonic == "jmp" and int(i.op_str, 16) == status.LIVE_SLOT_STUB for i in instructions)
    assert any(i.mnemonic == "movabs" and i.op_str == f"r10, {sum(1 << n for n in status.NONSTACKING_ENUMS):#x}"
               for i in instructions)
    start, _, code = live_slot
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, start))
    assert sum(i.size for i in instructions) == len(code)
    assert [int(i.op_str, 16) for i in instructions if i.mnemonic == "call"] == [status.FIND_ACTOR]
    assert all(any(i.mnemonic == mnemonic and i.op_str == operands for i in instructions)
               for mnemonic, operands in (
                   ("cmp", "edx, r8d"),
                   ("dec", "r9d"),
                   ("mov", "edx, dword ptr [rcx + 0x38]"),
                   ("mov", "rcx, qword ptr [rcx + 0x18]"),
                   ("mov", "eax, dword ptr [rcx + 0x40]"),
                   ("mov", "rcx, qword ptr [rcx + 0x30]"),
                   ("mov", "eax, dword ptr [rcx + rdx*4 + 4]"),
               ))
    assert 12 in status.NONSTACKING_ENUMS and 10 not in status.NONSTACKING_ENUMS
    start, _, code = row_name
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, start))
    assert sum(i.size for i in instructions) == len(code)
    assert [int(i.op_str, 16) for i in instructions if i.mnemonic == "call"] == [
        status.TO_FNAME, status.FIND_EFFECT_ROW,
    ]
    assert any(i.mnemonic == "xor" and i.op_str == "r8d, r8d" for i in instructions)
    assert any(i.mnemonic == "mov" and i.op_str == "eax, dword ptr [rax + rcx*4 + 8]" for i in instructions)
    start, _, code = source_query
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, start))
    assert sum(i.size for i in instructions) == len(code)
    assert [i.op_str for i in instructions if i.mnemonic == "call"] == [
        hex(status.FIND_ACTOR), hex(status.FIND_ACTOR), hex(status.PIN_SOURCE),
        "qword ptr [rax]", "qword ptr [r8 + 8]",
    ]
    assert [(i.mnemonic, i.op_str) for i in instructions if i.mnemonic == "sub"] == [
        ("sub", "eax, 0x40"), ("sub", "rsp, 0x88"), ("sub", "dword ptr [rcx + 8], 1"),
        ("sub", "dword ptr [rcx + 0xc], 1"),
    ]
    start, _, code = attack_query
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, start))
    assert sum(i.size for i in instructions) == len(code)
    assert [int(i.op_str, 16) for i in instructions if i.mnemonic == "call"] == [
        status.FIND_ACTOR, status.GET_STATUS_ATTACK, status.TO_FNAME,
    ]
    for rva, enum in ((0x3E1B420, 2), (0x3E1B430, 3), (0x3E1B440, 4), (0x3E1B4A0, 10), (0x3E1B4C0, 12)):
        assert struct.unpack_from("<Q", source, host.file_offset(source, rva) + 8)[0] == enum

    try:
        status.patch_lab_copy(stock)
    except ValueError as error:
        assert "isolated title PvP" in str(error)
    else:
        raise AssertionError("the patch accepted the original installation path")

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        stock_copy = root / "stock.exe"
        stock_copy.write_bytes(source)
        for mode, with_host, with_terrain, with_overheal in (
            ("title-pvp-peer", False, False, False),
            ("title-pvp-peer", False, True, True),
            ("title-pvp", True, True, False),
        ):
            exe = (root / f"{mode}-{with_terrain}" / "pvp_lab" / mode / "runtime"
                   / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
            exe.parent.mkdir(parents=True)
            os.link(stock_copy, exe)
            if with_host:
                host.patch_lab_copy(exe)
            if with_terrain:
                terrain.patch_lab_copy(exe)
            if with_overheal:
                overheal.patch_lab_copy(exe, optional_host=with_host, terrain_bridge=with_terrain)
            options = dict(optional_host=with_host, terrain_bridge=with_terrain, overheal_bridge=with_overheal)
            status.patch_lab_copy(exe, **options)
            status.verify_status_duration_bridge(exe, **options)
        terrain.verify_stock(stock_copy.read_bytes())
    terrain.verify_stock(stock.read_bytes())


if __name__ == "__main__":
    exe = MOD.parents[2] / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE
    verify(exe)
    print("Verified the stock duration ABI, reflection enums, fallback, and isolated patch composition.")
