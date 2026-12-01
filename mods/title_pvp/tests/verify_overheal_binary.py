"""Check the isolated overheal adapter against the stock Windows executable."""

import os
from pathlib import Path
import struct
import sys
import tempfile

from capstone import CS_ARCH_X86, CS_MODE_64, Cs


MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
import optional_host as host
import overheal_lab as overheal
import terrain_lab as terrain


def verify(stock):
    source = stock.read_bytes()
    terrain.verify_stock(source)
    try:
        overheal.patch_lab_copy(stock)
    except ValueError as error:
        assert "isolated title PvP" in str(error)
    else:
        raise AssertionError("the patch accepted the original installation path")

    entry, adapter = overheal.patches()
    for rva, expected, _ in (entry, adapter):
        offset = host.file_offset(source, rva)
        assert source[offset:offset + len(expected)] == expected
    rva, _, call = entry
    assert rva + len(call) + struct.unpack_from("<i", call, 1)[0] == overheal.STUB
    code_rva, _, code = adapter
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, code_rva))
    assert sum(i.size for i in instructions) == len(code)
    decode, ceiling, normal, hp, delta, flag, tail = instructions
    assert (decode.mnemonic, decode.op_str) == ("lea", "eax, [rdx - 0x10001]")
    assert (ceiling.mnemonic, ceiling.op_str) == ("cmp", "eax, 0xfffe")
    assert normal.mnemonic == "ja" and int(normal.op_str, 16) == tail.address
    assert (hp.mnemonic, hp.op_str) == ("lea", "edx, [rax + 1]")
    assert (delta.mnemonic, delta.op_str) == ("sub", "edx, dword ptr [rcx + 0x408]")
    assert (flag.mnemonic, flag.op_str) == ("mov", "r8d, 1")
    assert tail.mnemonic == "jmp" and int(tail.op_str, 16) == overheal.ADD_HP

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        stock_copy = root / "stock.exe"
        stock_copy.write_bytes(source)
        for mode, with_host, with_terrain in (
            ("title-pvp-peer", False, False),
            ("title-pvp-peer", False, True),
            ("title-pvp", True, True),
        ):
            executable = (root / f"{mode}-{with_terrain}" / "pvp_lab" / mode / "runtime"
                          / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
            executable.parent.mkdir(parents=True)
            os.link(stock_copy, executable)
            if with_host:
                host.patch_lab_copy(executable)
            if with_terrain:
                terrain.patch_lab_copy(executable)
            overheal.patch_lab_copy(executable, optional_host=with_host, terrain_bridge=with_terrain)
            overheal.verify_overheal_bridge(executable, optional_host=with_host, terrain_bridge=with_terrain)
        terrain.verify_stock(stock_copy.read_bytes())
    terrain.verify_stock(stock.read_bytes())


if __name__ == "__main__":
    exe = MOD.parents[2] / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE
    verify(exe)
    print("Verified stock signatures, overheal ABI, ordinary AddHP, and isolated patch composition.")
