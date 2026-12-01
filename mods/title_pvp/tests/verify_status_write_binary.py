"""Check the guest write adapter's stock entry points and isolated deployment."""

import os
from pathlib import Path
import struct
import sys
import tempfile

from capstone import CS_ARCH_X86, CS_MODE_64, Cs


MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
import optional_host as host
import status_duration_lab as duration
import status_write_lab as status
import terrain_lab as terrain


def verify(stock):
    source = stock.read_bytes()
    terrain.verify_stock(source)
    binding, stub = status.patches()
    for address, expected, _ in (binding, stub):
        offset = host.file_offset(source, address)
        assert source[offset:offset + len(expected)] == expected
    address, _, callback = binding
    assert address + len(callback) + struct.unpack_from("<i", callback, 3)[0] == status.STUB
    start, _, code = stub
    instruction_bytes, marker, rows = code.partition(b"BATTLE_STATUSEFFECT_POISON\0")
    assert marker and rows
    instructions = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(instruction_bytes, start))
    assert sum(i.size for i in instructions) == len(instruction_bytes)
    selectors = ("P", "S", "B", "T", "K", "G")
    expected_rows = (
        (2, b"POISON", b"POISON_THROW"),
        (3, b"SLEEP", b"SLEEPY_DAGGER"),
        (4, b"BLIND", b"BLIND_ARROW"),
        (3, b"SLEEP", b"TRANQUILIZER"),
        (3, b"SLEEP", b"BREAK_SKULL"),
        (2, b"POISON", b"POISON_DANCE"),
    )
    for index, (prefix, (enum, effect, attack)) in enumerate(zip(selectors, expected_rows)):
        compare, skip, set_enum, load_rows, accept = instructions[4 + 5 * index:9 + 5 * index]
        assert (compare.mnemonic, compare.bytes) == ("cmp", bytes((0x80, 0x7A, 1, ord(prefix))))
        assert skip.mnemonic == "jne" and int(skip.op_str, 16) == accept.address + accept.size
        assert (set_enum.mnemonic, set_enum.op_str) == ("mov", f"r8d, {enum}")
        assert load_rows.mnemonic == "lea" and load_rows.op_str.startswith("r10, [rip + ")
        row_offset = load_rows.address + load_rows.size - start + struct.unpack_from("<i", load_rows.bytes, 3)[0]
        assert code[row_offset:row_offset + 32].rstrip(b"\0") == b"BATTLE_STATUSEFFECT_" + effect
        assert code[row_offset + 32:].split(b"\0", 1)[0] == b"BATTLE_ATTACKPARAM_ABILITY_" + attack
    calls = [int(i.op_str, 16) for i in instructions if i.mnemonic == "call"]
    assert calls == [duration.FIND_ACTOR, duration.FIND_ACTOR, status.TO_FNAME,
                     status.FIND_EFFECT_ROW, status.TO_FNAME, status.REMOVE_EFFECT, status.APPLY_EFFECT]
    assert sum(i.mnemonic in ("je", "jne", "ja", "jmp") and int(i.op_str, 16) == status.STOCK_ADD
               for i in instructions) == 5
    assert any(i.mnemonic == "sub" and i.op_str == "eax, 3" for i in instructions)
    assert any(i.mnemonic == "inc" and i.op_str == "eax" for i in instructions)
    assert [(i.mnemonic, i.op_str) for i in instructions[-9:]] == [
        ("mov", "qword ptr [rsp + 0x30], rax"),
        ("mov", "r9, qword ptr [rsp + 0x50]"),
        ("mov", "r8, qword ptr [rsp + 0x48]"),
        ("mov", "rdx, qword ptr [rsp + 0x40]"),
        ("mov", "rcx, qword ptr [r8]"),
        ("add", "rcx, 0x180"),
        ("call", hex(status.APPLY_EFFECT)),
        ("add", "rsp, 0x68"),
        ("ret", ""),
    ]

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "pvp_lab"
        stock_copy = root.parent / "stock.exe"
        stock_copy.write_bytes(source)
        for mode in ("title-pvp", "title-pvp-peer"):
            exe = (root / mode / "runtime" / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
            exe.parent.mkdir(parents=True)
            os.link(stock_copy, exe)
            duration.patch_lab_copy(exe)
            if mode == "title-pvp":
                try:
                    status.patch_lab_copy(exe)
                except ValueError as error:
                    assert "isolated guest" in str(error)
                else:
                    raise AssertionError("the write patch accepted the host")
            else:
                status.patch_lab_copy(exe)
                status.verify_status_write_bridge(exe)
        terrain.verify_stock(stock_copy.read_bytes())
    terrain.verify_stock(stock.read_bytes())


if __name__ == "__main__":
    exe = MOD.parents[2] / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE
    verify(exe)
    print("Verified the guest status write ABI, status rows, stock fallback, and isolation.")
