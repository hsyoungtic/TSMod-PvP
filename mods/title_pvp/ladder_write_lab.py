"""Mirror native ladder registrations in an isolated title PvP peer."""

from pathlib import Path
import struct
import tempfile

from keystone import KS_ARCH_X86, KS_MODE_64, Ks

import ladder_read_lab as ladder
import terrain_lab as terrain


STUB = 0x58D800
STUB_END = 0x58E000
MARKER = -27132
FIND_NAME = 0x137A580
FIND_ACTOR = 0xEDEAE0
ACTOR_UNIT_NAME = 0xCEE370
MISSING_TILE = 0x4BAFDC0
FIND_LADDER = 0xF5BFD0
CREATE_LADDER = 0xF5A410
REMOVE_LADDER = 0xF6BFC0
REMOVE_LINKS = 0xF57080
GET_PATH_MANAGER = 0xF38830
REFRESH_PATHS = 0xF40E80
UNVERIFIED = -20005


def patches(stub=STUB, limit=STUB_END, fallback=ladder.STUB):
    # @L+1xxxYYYxxxYYY:actor creates, @L- and @L? remove and inspect.
    # The four three-digit coordinates are X, Y, X, Y. Stock ladders use Z = 0.
    source = f"""
        test rcx, rcx
        jz {fallback}
        cmp byte ptr [rcx], 0x40
        jne {fallback}
        cmp byte ptr [rcx + 1], 0x4c
        jne {fallback}
        movzx eax, byte ptr [rcx + 2]
        cmp al, 0x2b
        je command
        cmp al, 0x2d
        je command
        cmp al, 0x3f
        jne {fallback}
        cmp byte ptr [rcx + 3], 0
        jne command
        mov eax, {MARKER}
        ret
    command:
        sub rsp, 0x98
        mov dword ptr [rsp + 0x38], eax
        movzx eax, byte ptr [rcx + 3]
        sub eax, 0x31
        cmp eax, 1
        ja invalid
        inc eax
        mov dword ptr [rsp + 0x3c], eax
        add rcx, 4
        lea r10, [rsp + 0x40]
        mov dword ptr [r10 + 8], 0
        mov dword ptr [r10 + 0x14], 0
        mov r11d, 2
    coordinate_pair:
        mov r8d, 2
    coordinate:
        xor eax, eax
        mov r9d, 3
    digit:
        movzx edx, byte ptr [rcx]
        sub edx, 0x30
        cmp edx, 9
        ja invalid
        imul eax, eax, 10
        add eax, edx
        inc rcx
        dec r9d
        jnz digit
        mov dword ptr [r10], eax
        add r10, 4
        dec r8d
        jnz coordinate
        add r10, 4
        dec r11d
        jnz coordinate_pair

        cmp byte ptr [rsp + 0x38], 0x2b
        je source_name
        cmp byte ptr [rcx], 0
        jne invalid
        jmp endpoints
    source_name:
        cmp byte ptr [rcx], 0x3a
        jne invalid
        inc rcx
        mov qword ptr [rsp + 0x58], rcx
        xor r8d, r8d
    source_character:
        movzx eax, byte ptr [rcx + r8]
        test eax, eax
        jz end_source
        cmp r8d, 64
        jae invalid
        cmp al, 0x5f
        je source_next
        lea edx, [rax - 0x30]
        cmp edx, 9
        jbe source_next
        or al, 0x20
        sub al, 0x61
        cmp al, 25
        ja invalid
    source_next:
        inc r8d
        jmp source_character
    end_source:
        test r8d, r8d
        jz invalid
    endpoints:
        mov eax, dword ptr [rsp + 0x40]
        sub eax, dword ptr [rsp + 0x4c]
        cdq
        xor eax, edx
        sub eax, edx
        mov ecx, dword ptr [rsp + 0x44]
        sub ecx, dword ptr [rsp + 0x50]
        mov edx, ecx
        sar edx, 31
        xor ecx, edx
        sub ecx, edx
        add eax, ecx
        cmp eax, 1
        jne invalid
        lea rcx, [rsp + 0x40]
        call {terrain.MAP_TILE}
        lea r11, [rip]
        cmp rax, r11
        je invalid
        test rax, rax
        jz invalid
        mov qword ptr [rsp + 0x60], rax
        lea rcx, [rsp + 0x4c]
        call {terrain.MAP_TILE}
        lea r11, [rip]
        cmp rax, r11
        je invalid
        test rax, rax
        jz invalid
        mov qword ptr [rsp + 0x68], rax
        cmp byte ptr [rsp + 0x38], 0x2b
        jne find_manager
        mov rcx, qword ptr [rsp + 0x60]
        movsx ecx, byte ptr [rcx]
        movsx eax, byte ptr [rax]
        sub eax, ecx
        cdq
        xor eax, edx
        sub eax, edx
        sub eax, 2
        cmp eax, 8
        ja invalid
    find_manager:
        call {ladder.GET_MANAGER}
        test rax, rax
        jz unavailable
        cmp qword ptr [rax + 0x28], 0
        je unavailable
        mov qword ptr [rsp + 0x70], rax
        mov edx, dword ptr [rsp + 0x3c]
        shl edx, 4
        add rax, rdx
        mov ecx, dword ptr [rax + 0x48]
        cmp ecx, 1
        ja layout
        cmp ecx, dword ptr [rax + 0x4c]
        ja layout
        test ecx, ecx
        jz find_entry
        mov rax, qword ptr [rax + 0x40]
        test rax, rax
        jz layout
        cmp qword ptr [rax], 0
        je layout
    find_entry:
        mov dword ptr [rsp + 0x90], ecx
        call find_ladder
        mov qword ptr [rsp + 0x78], rax
        test rax, rax
        jnz match_entry
        cmp byte ptr [rsp + 0x38], 0x2b
        jne absent
        cmp dword ptr [rsp + 0x90], 0
        jne layout
        jmp create
    match_entry:
        cmp qword ptr [rax + 0x28], 0
        je unverified
        mov rdx, qword ptr [rsp + 0x40]
        cmp qword ptr [rax + 0x34], rdx
        jne layout
        movzx eax, byte ptr [rax + 0x30]
        cmp eax, dword ptr [rsp + 0x3c]
        jne unverified
        call registered_links
        test eax, eax
        jz unverified
        cmp byte ptr [rsp + 0x38], 0x2d
        je remove
        jmp success

    create:
        mov rcx, qword ptr [rsp + 0x58]
        call {FIND_ACTOR}
        test rax, rax
        jz unavailable
        mov rcx, rax
        mov qword ptr [rsp + 0x30], 0
        lea rdx, [rsp + 0x30]
        call {ACTOR_UNIT_NAME}
        cmp qword ptr [rsp + 0x30], 0
        je unavailable
        lea rdx, [rip + asset_one]
        cmp dword ptr [rsp + 0x3c], 1
        je asset_name
        lea rdx, [rip + asset_two]
    asset_name:
        mov qword ptr [rsp + 0x20], 0
        lea rcx, [rsp + 0x20]
        xor r8d, r8d
        call {FIND_NAME}
        cmp qword ptr [rsp + 0x20], 0
        je unavailable
        lea rdx, [rip + tag_one]
        cmp dword ptr [rsp + 0x3c], 1
        je tag_name
        lea rdx, [rip + tag_two]
    tag_name:
        mov qword ptr [rsp + 0x28], 0
        lea rcx, [rsp + 0x28]
        xor r8d, r8d
        call {FIND_NAME}
        cmp qword ptr [rsp + 0x28], 0
        je unavailable
        mov rcx, qword ptr [rsp + 0x70]
        mov edx, dword ptr [rsp + 0x3c]
        lea r8, [rsp + 0x40]
        lea r9, [rsp + 0x4c]
        call {CREATE_LADDER}
        test rax, rax
        jz unavailable
        mov qword ptr [rsp + 0x78], rax
        call find_ladder
        cmp rax, qword ptr [rsp + 0x78]
        jne rollback_unregistered
        cmp qword ptr [rax + 0x28], 0
        je unverified
        call registered_links
        test eax, eax
        jz rollback_registered
        call refresh_paths
        jmp success
    rollback_registered:
        mov rcx, qword ptr [rsp + 0x70]
        mov rdx, qword ptr [rsp + 0x78]
        call {REMOVE_LADDER}
        call refresh_paths
        jmp unverified
    rollback_unregistered:
        test rax, rax
        jnz unverified
        mov rcx, qword ptr [rsp + 0x78]
        cmp qword ptr [rcx + 0x28], 0
        jne unverified
        cmp dword ptr [rcx + 0x58], 0
        jle unverified
        cmp dword ptr [rcx + 0x5c], 0
        jle unverified
        call {REMOVE_LINKS}
        call refresh_paths
        jmp unverified

    remove:
        mov rcx, qword ptr [rsp + 0x70]
        mov rdx, qword ptr [rsp + 0x78]
        call {REMOVE_LADDER}
        call refresh_paths
        call find_ladder
        test rax, rax
        jnz unverified
        mov rcx, qword ptr [rsp + 0x60]
        mov edx, dword ptr [rsp + 0x88]
        call find_link
        test rax, rax
        jnz unverified
        mov rcx, qword ptr [rsp + 0x68]
        mov edx, dword ptr [rsp + 0x8c]
        call find_link
        test rax, rax
        jnz unverified
    success:
        mov eax, 1
        jmp done
    absent:
        xor eax, eax
        jmp done
    invalid:
        mov eax, {ladder.INVALID}
        jmp done
    unavailable:
        mov eax, {ladder.UNAVAILABLE}
        jmp done
    layout:
        mov eax, {ladder.LAYOUT}
        jmp done
    unverified:
        mov eax, {UNVERIFIED}
    done:
        add rsp, 0x98
        ret

    # These tail calls see the return address above the caller's frame.
    find_ladder:
        mov rcx, qword ptr [rsp + 0x78]
        lea rdx, [rsp + 0x48]
        lea r8, [rsp + 0x54]
        mov r9d, dword ptr [rsp + 0x44]
        jmp {FIND_LADDER}
    refresh_paths:
        sub rsp, 0x28
        call {GET_PATH_MANAGER}
        test rax, rax
        jz refreshed
        mov rcx, rax
        call {REFRESH_PATHS}
    refreshed:
        add rsp, 0x28
        ret

    # Inspect the stock map cells' warp hash for both LadderData IDs. The
    # descriptor layout is shared by native F875B0, F93500 and F9F110.
    registered_links:
        sub rsp, 0x38
        mov rax, qword ptr [rsp + 0xb8]
        mov edx, dword ptr [rax + 0x58]
        mov dword ptr [rsp + 0xc8], edx
        mov r8d, dword ptr [rax + 0x5c]
        mov dword ptr [rsp + 0xcc], r8d
        mov rcx, qword ptr [rsp + 0xa0]
        call find_link
        cmp rax, 0
        jle bad_links
        mov rcx, qword ptr [rsp + 0x8c]
        cmp qword ptr [rax + 0x0c], rcx
        jne bad_links
        cmp dword ptr [rax + 0x14], 0
        jne bad_links
        cmp byte ptr [rax + 8], 3
        jne bad_links
        cmp dword ptr [rax + 0x18], 200
        jne bad_links
        mov rcx, qword ptr [rsp + 0xa8]
        mov edx, dword ptr [rsp + 0xcc]
        call find_link
        cmp rax, 0
        jle bad_links
        mov r8, qword ptr [rsp + 0x80]
        cmp qword ptr [rax + 0x0c], r8
        jne bad_links
        cmp dword ptr [rax + 0x14], 0
        jne bad_links
        cmp byte ptr [rax + 8], 3
        jne bad_links
        cmp dword ptr [rax + 0x18], 200
        jne bad_links
        mov eax, 1
        jmp links_done
    bad_links:
        xor eax, eax
    links_done:
        add rsp, 0x38
        ret

    find_link:
        test edx, edx
        jle no_link
        mov eax, dword ptr [rcx + 0x48]
        cmp eax, dword ptr [rcx + 0x74]
        je no_link
        mov r11d, dword ptr [rcx + 0x88]
        test r11d, r11d
        jz unknown_link
        dec r11d
        and r11d, edx
        lea r10, [rcx + 0x78]
        cmp qword ptr [r10 + 8], 0
        cmovne r10, qword ptr [r10 + 8]
        mov r11d, dword ptr [r10 + r11 * 4]
        mov r10, qword ptr [rcx + 0x40]
        test r10, r10
        jz unknown_link
        mov ecx, eax
        mov r9d, eax
    link_entry:
        cmp r11d, -1
        je no_link
        cmp r11d, ecx
        jae unknown_link
        imul r11, r11, 0x50
        lea rax, [r10 + r11]
        cmp dword ptr [rax], edx
        je link_found
        mov r11d, dword ptr [rax + 0x48]
        dec r9d
        jnz link_entry
    unknown_link:
        mov rax, -1
        ret
    no_link:
        xor eax, eax
    link_found:
        ret

    asset_one: .asciz "BATTLE_LADDER"
    asset_two: .asciz "BATTLE_LADDER_2"
    tag_one: .asciz "AbilityLadder"
    tag_two: .asciz "AbilityLadder2"
    """
    code = bytearray(Ks(KS_ARCH_X86, KS_MODE_64).asm(source, stub)[0])
    if stub + len(code) > limit:
        raise ValueError("Ladder write bridge exceeds its executable padding")
    rip_placeholder = b"\x4c\x8d\x1d\0\0\0\0"
    if code.count(rip_placeholder) != 2:
        raise ValueError("Expected two map sentinel references")
    for _ in range(2):
        position = code.index(rip_placeholder)
        struct.pack_into("<i", code, position + 3, MISSING_TILE - (stub + position + 7))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (ladder.BINDING + 7))

    return (ladder.BINDING, callback(fallback), callback(stub)), (stub, b"\xcc" * len(code), bytes(code))


def _verify_base(executable, data):
    if terrain.isolated_path(executable) != "title-pvp-peer":
        raise ValueError("Ladder writes require the isolated title PvP peer")
    terrain.apply_patches(data, ladder.patches(), reverse=True)
    terrain.verify_stock(data)


def verify_ladder_write_bridge(executable: Path):
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    _verify_base(executable, data)


def patch_lab_copy(executable: Path):
    data = bytearray(executable.read_bytes())
    _verify_base(executable, data[:])
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
