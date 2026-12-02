"""Check the guest write adapter's stock entry points and isolated deployment."""

import os
from pathlib import Path
import re
import struct
import sys
import tempfile

from capstone import CS_AC_WRITE, CS_ARCH_X86, CS_MODE_64, Cs
from capstone.x86 import X86_OP_MEM, X86_REG_RSP


MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
import buff_read_lab as buff
import inventory_lab as inventory
import optional_host as host
import status_duration_lab as duration
import status_write_lab as status
import terrain_lab as terrain


def verify(stock):
    source = stock.read_bytes()
    terrain.verify_stock(source)
    binding, stub, context_stub = status.patches()
    for address, expected, _ in (binding, stub, *duration.patches()):
        offset = host.file_offset(source, address)
        assert source[offset:offset + len(expected)] == expected
    address, _, callback = binding
    assert address + len(callback) + struct.unpack_from("<i", callback, 3)[0] == status.STUB
    start, _, code = stub
    selector_lea = 10
    assert code[selector_lea:selector_lea + 3] == b"\x4c\x8d\x15"
    selector_target = start + selector_lea + 7 + struct.unpack_from("<i", code, selector_lea + 3)[0]
    assert selector_target == status.SELECTOR_DATA
    disassembler = Cs(CS_ARCH_X86, CS_MODE_64)
    disassembler.detail = True
    instructions = list(disassembler.disasm(code, start))
    assert sum(i.size for i in instructions) == len(code)
    context_start, _, context_code = context_stub
    context = list(disassembler.disasm(context_code, context_start))
    assert sum(i.size for i in context) == len(context_code)
    assert context_start + len(context_code) <= status.CONTEXT_LIMIT
    selectors = "PSBTKGMDRIVFAEYJLXZHNUOWaQgcqiosehm"
    assert len(set(selectors)) == len(selectors)
    expected_rows = (
        (2, b"POISON", b"POISON_THROW"),
        (3, b"SLEEP", b"SLEEPY_DAGGER"),
        (4, b"BLIND", b"BLIND_ARROW"),
        (3, b"SLEEP", b"TRANQUILIZER"),
        (3, b"SLEEP", b"BREAK_SKULL"),
        (2, b"POISON", b"POISON_DANCE"),
        (2, b"POISON_P019", b"AUTO_POSION"),
        (4, b"BLIND", b"DARKNESS_ARROW"),
        (30, b"REGENE", b"REGEN"),
        (8, b"IMMOVABLE", b""),
        (7, b"STEALTH", b""),
        (22, b"ABSORB_FIRE", b""),
        (1, b"PARALYSIS", b""),
        (5, b"SILENCE", b""),
        (14, b"AMBUSH_BY_BOW", b""),
        (9, b"COUNTER_FIRE", b""),
        (34, b"DELAY_DAMAGE_1T", b""),
        (1, b"PARALYSIS", b"SPARK"),
        (1, b"PARALYSIS", b"LIGHTNING"),
        (11, b"INVINCIBLE_COUNT", b""),
        (13, b"REFLECT_ICE", b""),
        (48, b"INVINCIBLE_COUNT_REFLECT_ICE", b""),
        (29, b"AUTO_REVIVE", b""),
        (1, b"PARALYSIS_1T", b""),
        (1, b"PARALYSIS_1T", b"ANGRY_SKY"),
        (6, b"ANGRY", b""),
        (31, b"TEMPTATION", b""),
        (31, b"TEMPTATION_1T", b""),
        (6, b"ANGRY_1T", b""),
        (12, b"INVINCIBLE_TURN_1", b""),
        (35, b"CHANGE_AROUND_UNIT_PARAM", b"GUARDIAN"),
        (41, b"STOP", b""),
        (36, b"COVER", b"COVER_P001"),
        (36, b"COVER", b"COVER"),
        (44, b"COVER_MASTER", b""),
    )
    data = status.selector_layout()[0]
    data_start = status.SELECTOR_DATA
    assert data_start + len(data) <= status.SELECTOR_LIMIT
    assert instructions[6].op_str == f"r8d, {len(selectors):#x}"
    assert [(i.mnemonic, i.op_str) for i in instructions[7:14] if i.mnemonic in ("cmp", "add", "dec")] == [
        ("cmp", "al, byte ptr [r10]"), ("add", "r10, 8"), ("dec", "r8d"),
    ]
    assert int(instructions[8].op_str, 16) == instructions[14].address
    assert int(instructions[11].op_str, 16) == instructions[7].address
    assert instructions[14].op_str == "r8d, byte ptr [r10 + 1]"
    assert [i.op_str for i in instructions[15:20]] == [
        "r11d, byte ptr [r10 + 2]", "rax, word ptr [r10 + 4]", "rax, r10",
        "r9, word ptr [r10 + 6]", "r10, r9",
    ]

    def name_at(pointer):
        return data[pointer - data_start:].split(b"\0", 1)[0]

    for index, (prefix, (enum, effect, attack)) in enumerate(zip(selectors, expected_rows, strict=True)):
        entry = 8 * index
        tag, effect_enum, base_field, relative_row, relative_attack = struct.unpack_from("<BBBxhh", data, entry)
        assert (tag, effect_enum, base_field) == (ord(prefix), enum, 0x34 if prefix in "HNUO" else 0x30)
        assert name_at(data_start + entry + relative_row) == b"BATTLE_STATUSEFFECT_" + effect
        assert name_at(data_start + entry + relative_attack) == (b"BATTLE_ABILITY_" + attack if attack else b"")

    lua = (MOD / "src" / "steam_match.lua").read_text(encoding="utf-8")
    slots = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', re.search(
        r"local statusSlotSelectors = \{([^}]*)\}", lua).group(1)))
    rows = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', re.search(
        r"local statusRowCodes = \{([^}]*)\}", lua).group(1)))
    kinds = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', re.search(
        r"local statusSlotByRow = \{([^}]*)\}", lua).group(1)))
    for prefix, enum, row, _ in status.ORIGINS[-5:]:
        if prefix != "h":
            assert rows[row] == prefix
        assert slots[kinds[rows[row]]] == chr(enum + 0x40)
        assert enum in duration.NONSTACKING_ENUMS
    calls = [int(i.op_str, 16) for i in instructions
             if i.mnemonic == "call" and not context_start <= int(i.op_str, 16) < status.CONTEXT_LIMIT]
    assert calls == [duration.FIND_ACTOR, duration.FIND_ACTOR, status.TO_FNAME,
                     status.FIND_EFFECT_ROW, status.TO_FNAME, status.REMOVE_EFFECT, status.APPLY_EFFECT]
    stock_fallback = instructions[12]
    assert stock_fallback.mnemonic == "jmp" and int(stock_fallback.op_str, 16) == status.STOCK_ADD
    assert sum(i.mnemonic in ("je", "jne", "ja") and int(i.op_str, 16) == stock_fallback.address
               for i in instructions) == 2
    assert any(i.mnemonic == "sub" and i.op_str == "eax, dword ptr [rcx + rdx]" for i in instructions)
    assert any(i.mnemonic == "imul" and i.op_str == "r9d, r9d, 0xa" for i in instructions)
    assert [i.op_str for i in instructions if i.mnemonic == "movups"] == [
        "xmm0, xmmword ptr [rcx + 0x110]", "xmmword ptr [rsp + 0x90], xmm0",
        "xmm0, xmmword ptr [rsp + 0x80]", "xmmword ptr [rcx + 0x110], xmm0",
        "xmm0, xmmword ptr [rsp + 0x90]", "xmmword ptr [rcx + 0x110], xmm0",
    ]
    context_calls = [i.op_str for i in context if i.mnemonic == "call"]
    assert [int(name, 16) for name in context_calls
            if name.startswith("0x") and not context_start <= int(name, 16) < status.CONTEXT_LIMIT] == [
        status.FIND_ABILITY_INDEX, status.GET_BATTLE_CONTROLLER, status.CREATE_ABILITY_ATTACK,
        duration.FIND_ACTOR, duration.PIN_SOURCE,
    ]
    assert "qword ptr [rax + 0x120]" in context_calls
    assert [(i.mnemonic, i.op_str) for i in context if i.op_str.startswith("dword ptr [rcx + 0x40]")] == [
        ("mov", "dword ptr [rcx + 0x40], eax"),
    ]
    # The FName argument is two dwords. A byte store at +0x5F silently changes
    # its number from zero to 0x01000000 even if the factory reported a match.
    attack_arg = [(i.mnemonic, i.op_str) for i in instructions
                  if i.op_str in ("rax, [rsp + 0x58]", "qword ptr [rsp + 0x30], rax")]
    assert attack_arg == [("lea", "rax, [rsp + 0x58]"), ("mov", "qword ptr [rsp + 0x30], rax")]
    attack_writes = [(i.mnemonic, i.op_str) for i in (*instructions, *context) for operand in i.operands
                     if operand.type == X86_OP_MEM and operand.access & CS_AC_WRITE
                     and operand.mem.base == X86_REG_RSP and operand.mem.disp < 0x60
                     and operand.mem.disp + operand.size > 0x58]
    assert attack_writes == [("mov", "qword ptr [rsp + 0x58], 0")]
    targets = {i.address for i in (*instructions, *context)}
    for instruction in (*instructions, *context):
        if instruction.mnemonic.startswith("j") and instruction.op_str != hex(status.STOCK_ADD):
            assert int(instruction.op_str, 16) in targets

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        stock_copy = root / "stock.exe"
        stock_copy.write_bytes(source)
        for mode, with_terrain, with_buffs in (
            ("title-pvp", False, False),
            ("title-pvp-peer", False, False),
            ("title-pvp-peer", True, False),
            ("title-pvp-peer", False, True),
        ):
            exe = (root / f"{with_terrain}-{with_buffs}" / "pvp_lab" / mode / "runtime" / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
            exe.parent.mkdir(parents=True)
            os.link(stock_copy, exe)
            if with_terrain:
                terrain.patch_lab_copy(exe)
            duration.patch_lab_copy(exe, terrain_bridge=with_terrain)
            if mode == "title-pvp":
                try:
                    status.patch_lab_copy(exe)
                except ValueError as error:
                    assert "isolated guest" in str(error)
                else:
                    raise AssertionError("the write patch accepted the host")
            else:
                if with_buffs:
                    buff.patch_lab_copy(exe, write=True, status_bridge=True)
                status.patch_lab_copy(exe, terrain_bridge=with_terrain, buff_read=with_buffs)
                status.verify_status_write_bridge(exe, terrain_bridge=with_terrain, buff_read=with_buffs)
                patched = exe.read_bytes()
                offset = host.file_offset(patched, context_start)
                assert patched[offset:offset + len(context_code)] == context_code
        for mode in ("title-pvp", "title-pvp-peer"):
            exe = (root / "inventory" / "pvp_lab" / mode / "runtime"
                   / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
            exe.parent.mkdir(parents=True)
            os.link(stock_copy, exe)
            optional_host = mode == "title-pvp"
            if optional_host:
                host.patch_lab_copy(exe)
            duration.patch_lab_copy(exe, optional_host=optional_host)
            if not optional_host:
                status.patch_lab_copy(exe)
            status_only = exe.read_bytes()
            inventory.patch_lab_copy(exe, optional_host=optional_host, status_bridge=True)
            inventory.verify_inventory_bridge(exe, optional_host=optional_host, status_bridge=True)
            combined = bytearray(exe.read_bytes())
            binding, _, installed = inventory.patches(status_bridge=True)[0]
            assert binding + len(installed) + struct.unpack_from("<i", installed, 3)[0] == inventory.COMBINED_STUB
            callback = host.file_offset(combined, inventory.COMBINED_STUB)
            dispatch = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(combined[callback:callback + 29],
                                                            inventory.COMBINED_STUB))
            assert [int(i.op_str, 16) for i in dispatch if i.mnemonic in ("je", "jne")] == [duration.STUB] * 3
            inventory.apply_inventory_patches(combined, reverse=True, status_bridge=True)
            assert combined == status_only
        exe = (root / "host-buffs" / "pvp_lab" / "title-pvp" / "runtime"
               / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
        exe.parent.mkdir(parents=True)
        os.link(stock_copy, exe)
        host.patch_lab_copy(exe)
        duration.patch_lab_copy(exe, optional_host=True)
        buff.patch_lab_copy(exe, optional_host=True, status_bridge=True)
        buff.verify_buff_read_bridge(exe, optional_host=True, status_bridge=True)
        terrain.verify_stock(stock_copy.read_bytes())
    terrain.verify_stock(stock.read_bytes())


if __name__ == "__main__":
    exe = (Path(sys.argv[1]) if len(sys.argv) > 1 else
           MOD.parents[2] / "TRIANGLE_STRATEGY" / "Binaries" / "Win64" / terrain.EXE)
    verify(exe)
    print("Verified status ABI, exact rows, stock fallback, and reversible inventory/status composition.")
