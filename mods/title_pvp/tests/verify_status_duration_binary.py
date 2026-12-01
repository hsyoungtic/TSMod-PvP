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
    binding, stub = status.patches()
    for rva, expected, _ in (binding, stub):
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
    assert sum(i.mnemonic in ("je", "jne") and int(i.op_str, 16) == status.STOCK_COUNT
               for i in instructions) == 4
    assert all(any(i.mnemonic == "mov" and i.op_str == f"edx, {enum}" for i in instructions)
               for enum in (2, 3, 4))
    assert any(i.mnemonic == "lea" and i.op_str == "r8, [rsp + 0x24]" for i in instructions)
    assert any(i.mnemonic == "mov" and i.op_str == "eax, dword ptr [rsp + 0x24]" for i in instructions)
    for rva, enum in ((0x3E1B420, 2), (0x3E1B430, 3), (0x3E1B440, 4)):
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
