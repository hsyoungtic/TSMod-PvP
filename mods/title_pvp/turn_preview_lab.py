"""Read and align the native action timeline in the isolated PvP lab."""

import struct
import tempfile

from keystone import KS_ARCH_X86, KS_MODE_64, Ks

import optional_host
import terrain_lab


BINDING = 0x637F56
STUB = 0x58D500
TURN_BAR_DEFAULT = True
STOCK_COUNT = 0xEE5830
TIMELINE_MANAGER = 0x4E0F1D0
FIND_FNAME = 0x137A580
FIND_ACTOR = 0xEDEAE0
ENTRY_LAYOUTS = {0xD9FD40: 0x18, 0xD9FD20: 0x40, 0xD9F320: 0x58}
LIVE_UNIT_GETTER = 0xDE4FA0
PREDICTION_TEAM_STORE = 0xDE1BBA


def patches(peer=False, *, status_bridge=False, terrain_bridge=False):
    stub_rva, stub_limit, fallback = STUB, 0x58D900, STOCK_COUNT
    if status_bridge:
        from status_duration_lab import STUB as status_stub
        stub_rva, stub_limit, fallback = 0x58D180, status_stub, status_stub
    elif terrain_bridge:
        stub_rva, stub_limit = 0x58D600, 0x58D910
    layout_checks = []
    for getter, offset in ENTRY_LAYOUTS.items():
        layout_checks += [f"cmp r10, {getter}", f"je entry_{offset:x}"]
    layout_reads = []
    for offset in ENTRY_LAYOUTS.values():
        layout_reads += [f"entry_{offset:x}:", f"mov rax, qword ptr [rax + {offset}]", "jmp compare"]
    code = f"""
        test rcx, rcx
        jz {fallback}
        cmp byte ptr [rcx], 0x40
        jne {fallback}
        cmp byte ptr [rcx + 1], 0x41
        jne ct_prefix
        cmp byte ptr [rcx + 2], 0x54
        jne {fallback}
        cmp byte ptr [rcx + 3], 0x3a
        jne {fallback}
        cmp byte ptr [rcx + 4], 0
        jne query
        mov eax, -1
        ret
    query:
        sub rsp, 0x38
        lea rdx, [rcx + 4]
        lea rcx, [rsp + 0x20]
        xor r8d, r8d
        call {FIND_FNAME}
        mov r9, qword ptr [rsp + 0x20]
        test r9, r9
        jz unavailable
        lea r11, [rip + image_base]
        mov rax, qword ptr [r11 + {TIMELINE_MANAGER}]
        test rax, rax
        jz unavailable
        mov rax, qword ptr [rax + 0x428]
        test rax, rax
        jz unavailable
        mov rax, qword ptr [rax + 0x38]
        test rax, rax
        jz unavailable
        mov rax, qword ptr [rax + 8]
        test rax, rax
        jz unavailable
        cmp byte ptr [rax + 8], 0
        jne unavailable
        mov ecx, dword ptr [rax + 0x18]
        test ecx, ecx
        jle unavailable
        cmp ecx, dword ptr [rax + 0x1c]
        ja unavailable
        mov r8, qword ptr [rax + 0x10]
        test r8, r8
        jz unavailable
        mov eax, 6
        cmp ecx, eax
        cmova ecx, eax
        xor edx, edx
        xor eax, eax
        mov dword ptr [rsp + 0x28], eax
    entry:
        mov rax, qword ptr [r8]
        test rax, rax
        jz unavailable
        mov r10, qword ptr [rax]
        mov r10, qword ptr [r10 + 0x68]
        sub r10, r11
        cmp r10, {LIVE_UNIT_GETTER}
        je live_unit
        {chr(10).join(layout_checks)}
        jmp unavailable
        {chr(10).join(layout_reads)}
    live_unit:
        mov r10, qword ptr [rax - 0x410]
        test r10, r10
        jz next_entry
        cmp dword ptr [r10 + 8], 0
        jle next_entry
        mov rax, qword ptr [rax - 0x418]
    compare:
        test rax, rax
        jz next_entry
        cmp r9, qword ptr [rax + 0x68]
        jne next_entry
        bts dword ptr [rsp + 0x28], edx
    next_entry:
        add r8, 0x10
        inc edx
        cmp edx, ecx
        jb entry
        mov eax, dword ptr [rsp + 0x28]
        jmp done
    unavailable:
        mov eax, -2
    done:
        add rsp, 0x38
        ret
    ct_prefix:
        cmp byte ptr [rcx + 1], 0x43
        jne {fallback}
        cmp byte ptr [rcx + 3], 0x3a
        jne ct_invalidate
        movzx edx, byte ptr [rcx + 2]
        cmp edx, 0x57
        je ct_write_prefix
        cmp edx, 0x54
        je ct_main
        cmp edx, 0x52
        je ct_remainder
        cmp edx, 0x44
        jne {fallback}
        mov edx, 0x438
        jmp ct_lookup
    ct_remainder:
        mov edx, 0x434
        jmp ct_lookup
    ct_main:
        cmp byte ptr [rcx + 4], 0
        jne ct_main_lookup
        mov eax, -1
        ret
    ct_main_lookup:
        mov edx, 0x428
    ct_lookup:
        sub rsp, 0x38
        mov dword ptr [rsp + 0x20], edx
        add rcx, 4
        jmp ct_find
    ct_write_prefix:
        {'jmp ct_write' if peer else f'jmp {fallback}'}
    ct_write:
        sub rsp, 0x38
        mov dword ptr [rsp + 0x20], 0
        lea rcx, [rcx + 4]
        xor r8d, r8d
    ct_word:
        xor eax, eax
        mov r9d, 8
    ct_digit:
        movzx edx, byte ptr [rcx]
        sub edx, 0x30
        cmp edx, 9
        jbe ct_nibble
        sub edx, 0x31
        cmp edx, 5
        ja ct_fail
        add edx, 10
    ct_nibble:
        shl eax, 4
        or eax, edx
        inc rcx
        dec r9d
        jnz ct_digit
        cmp eax, 0x7f800000
        jae ct_fail
        mov dword ptr [rsp + r8 * 4 + 0x24], eax
        inc r8d
        cmp r8d, 3
        jb ct_word
        cmp byte ptr [rcx], 0x3a
        jne ct_fail
        inc rcx
    ct_find:
        call {FIND_ACTOR}
        test rax, rax
        jz ct_fail
        mov rax, qword ptr [rax + 0x6b8]
        test rax, rax
        jz ct_fail
        cmp qword ptr [rax + 0x448], 0
        jne ct_fail
        cmp byte ptr [rax + 0x43c], 0
        jne ct_fail
        mov edx, dword ptr [rsp + 0x20]
        test edx, edx
        jz ct_store
        mov eax, dword ptr [rax + rdx]
        jmp ct_return
    ct_store:
        mov edx, dword ptr [rsp + 0x24]
        mov dword ptr [rax + 0x428], edx
        mov edx, dword ptr [rsp + 0x28]
        mov dword ptr [rax + 0x434], edx
        mov edx, dword ptr [rsp + 0x2c]
        mov dword ptr [rax + 0x438], edx
        xor eax, eax
        jmp ct_return
    ct_fail:
        mov eax, -2
    ct_return:
        add rsp, 0x38
        ret
    ct_missing:
        mov eax, -2
        ret
    ct_invalidate:
        cmp byte ptr [rcx + 2], 0x54
        jne {fallback}
        {'jmp ct_dirty' if peer else f'jmp {fallback}'}
    ct_dirty:
        cmp word ptr [rcx + 3], 0x21
        jne {fallback}
        lea r11, [rip]
        mov rax, qword ptr [r11 + {TIMELINE_MANAGER}]
        test rax, rax
        jz ct_missing
        mov rax, qword ptr [rax + 0x428]
        test rax, rax
        jz ct_missing
        mov rax, qword ptr [rax + 0x38]
        test rax, rax
        jz ct_missing
        mov rax, qword ptr [rax + 8]
        test rax, rax
        jz ct_missing
        mov byte ptr [rax + 8], 1
        xor eax, eax
        ret
    """
    # Replace the RIP displacement for the module base after assembly.
    marker = b"\x4c\x8d\x1d\x00\x00\x00\x00"
    code = code.replace("[rip + image_base]", "[rip]")
    assembler = Ks(KS_ARCH_X86, KS_MODE_64)
    stub = bytearray(assembler.asm(code, stub_rva, as_bytes=True)[0])
    position = 0
    for _ in range(2):
        position = stub.index(marker, position)
        struct.pack_into("<i", stub, position + 3, -(stub_rva + position + len(marker)))
        position += len(marker)
    def binding(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    team_patch = ()
    if peer:
        team_stub = stub_rva + len(stub)
        team_stock = bytes.fromhex("88 46 10 48 8b c6")
        # Both seats make their own units Team A. Only the prediction
        # record uses the host's team order when breaking equal CT scores.
        stub.extend(assembler.asm(f"""
            cmp al, 1
            ja store_team
            xor al, 1
        store_team:
            mov byte ptr [rsi + 0x10], al
            mov rax, rsi
            jmp {PREDICTION_TEAM_STORE + len(team_stock)}
        """, team_stub, as_bytes=True)[0])
        team_patch = ((PREDICTION_TEAM_STORE, team_stock,
                       optional_host.jump(PREDICTION_TEAM_STORE, team_stub) + b"\x90"),)
    if stub_rva + len(stub) > stub_limit:
        raise ValueError("Turn preview bridge exceeds reserved executable padding")
    return ((BINDING, binding(fallback), binding(stub_rva)),
            (stub_rva, b"\xcc" * len(stub), bytes(stub))) + team_patch


def verify_base(data, *, optional_targeting, peer, status_bridge, terrain_bridge, field_objects, buff_read):
    if terrain_bridge and status_bridge:
        raise ValueError("Action bar supports separate terrain and status runtimes")
    if field_objects and peer:
        from wall_hp_lab import patches as wall_patches
        terrain_lab.apply_patches(data, wall_patches(), reverse=True)
    if status_bridge:
        from status_duration_lab import patches as duration_patches
        if peer:
            from inventory_lab import remove_combined_code
            from status_write_lab import data_patches, patches as write_patches
            terrain_lab.apply_patches(data, (*write_patches(), data_patches()), reverse=True)
            remove_combined_code(data)
        terrain_lab.apply_patches(data, duration_patches(), reverse=True)
    if buff_read:
        from buff_read_lab import patches as buff_patches
        terrain_lab.apply_patches(data, buff_patches(write=peer, status_bridge=status_bridge), reverse=True)
    if terrain_bridge:
        terrain_lab.apply_patches(data, terrain_lab.patches(), reverse=True)
    if optional_targeting:
        terrain_lab.apply_patches(data, optional_host.patches(), reverse=True)
    terrain_lab.verify_stock(data)


def patch_lab_copy(executable, *, optional_targeting=False, peer=False, status_bridge=False,
                   terrain_bridge=False, field_objects=False, buff_read=False):
    if terrain_lab.isolated_path(executable) != ("title-pvp-peer" if peer else "title-pvp"):
        raise ValueError("Turn preview requires the corresponding isolated executable")
    data = bytearray(executable.read_bytes())
    verify_base(data[:], optional_targeting=optional_targeting, peer=peer, status_bridge=status_bridge,
                terrain_bridge=terrain_bridge, field_objects=field_objects, buff_read=buff_read)
    terrain_lab.apply_patches(data, patches(peer, status_bridge=status_bridge, terrain_bridge=terrain_bridge))
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = executable.parent / stream.name
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_turn_preview_bridge(executable, *, optional_targeting=False, peer=False, status_bridge=False,
                               terrain_bridge=False, field_objects=False, buff_read=False):
    if terrain_lab.isolated_path(executable) != ("title-pvp-peer" if peer else "title-pvp"):
        raise ValueError("Pass the corresponding isolated turn preview executable")
    data = bytearray(executable.read_bytes())
    terrain_lab.apply_patches(data, patches(peer, status_bridge=status_bridge, terrain_bridge=terrain_bridge),
                              reverse=True)
    verify_base(data, optional_targeting=optional_targeting, peer=peer, status_bridge=status_bridge,
                terrain_bridge=terrain_bridge, field_objects=field_objects, buff_read=buff_read)
