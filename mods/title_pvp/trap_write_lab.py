"""Install the guest-only formal-trap mirror alongside the trap reader."""

from pathlib import Path
import struct
import tempfile

from keystone import KS_ARCH_X86, KS_MODE_64, Ks

import terrain_lab as terrain
import trap_read_lab as reader


STUB = 0x58D800
STUB_END = 0x58DD00
GET_MANAGER = reader.GET_MANAGER
FIND_TRAP = reader.FIND_TRAP
FIND_NAME = reader.FIND_NAME
CHECK_OUTER = 0x1566F80
OUTER_DIAGNOSTIC = 0x3A9C9C0
TRAP_CLASS = 0x11EEFB0
INIT_OBJECT_PARAMS = 0x15640A0
NEW_OBJECT = 0x157C730
SPAWN_ACTOR = 0xF97040
REGISTER_ACTOR = 0xF976D0
REGISTER_DAMAGE = 0xF99EF0
REGISTER_SPRING = 0xF9A2F0
REMOVE_TRAP = 0xF939B0


def patches(stub=STUB, limit=STUB_END, fallback=None):
    if fallback is None:
        fallback = reader.STUB
    # CheckTrapOnMap entry preserves both stock and @T: requests. @W: forwards
    # @W:+xxxYYYKDS:Owner (kind, direction, native side) and @W:-xxxYYY:Owner.
    source = f"""
        test rcx, rcx
        jz {fallback}
        cmp byte ptr [rcx], '@'
        jne {fallback}
        cmp byte ptr [rcx + 1], 'W'
        jne {fallback}
        cmp byte ptr [rcx + 2], ':'
        jne {fallback}
        cmp byte ptr [rcx + 3], 0
        jne command
        mov eax, -27121
        ret

    command:
        push rbx
        push rsi
        push rdi
        push r12
        push r13
        sub rsp, 0x90
        xor eax, eax
        mov qword ptr [rsp + 0x68], rax
        mov qword ptr [rsp + 0x70], rax
        mov qword ptr [rsp + 0x78], rax
        mov qword ptr [rsp + 0x80], rax

        mov al, byte ptr [rcx + 3]
        cmp al, '-'
        je parse_coordinates
        cmp al, '+'
        jne invalid
        mov byte ptr [rsp + 0x68], 1
    parse_coordinates:
        lea rdi, [rcx + 4]
        call coordinate
        cmp eax, 255
        ja invalid
        mov dword ptr [rsp + 0x60], eax
        call coordinate
        cmp eax, 255
        ja invalid
        mov dword ptr [rsp + 0x64], eax

        cmp byte ptr [rsp + 0x68], 0
        je parse_owner
        movzx eax, byte ptr [rdi]
        sub eax, '0'
        cmp eax, 1
        ja invalid
        mov byte ptr [rsp + 0x69], al
        movzx eax, byte ptr [rdi + 1]
        sub eax, '0'
        cmp eax, 7
        ja invalid
        mov byte ptr [rsp + 0x6a], al
        movzx eax, byte ptr [rdi + 2]
        sub eax, '0'
        cmp eax, 1
        ja invalid
        mov byte ptr [rsp + 0x6b], al
        add rdi, 3

    parse_owner:
        cmp byte ptr [rdi], ':'
        jne invalid
        inc rdi
        mov rdx, rdi
        xor r8d, r8d
    owner_character:
        movzx eax, byte ptr [rdi]
        test al, al
        jz owner_end
        cmp r8d, 64
        jae invalid
        lea r9d, [rax - '0']
        cmp r9d, 9
        jbe owner_next
        cmp al, '_'
        je owner_next
        or al, 0x20
        sub al, 'a'
        cmp al, 25
        ja invalid
    owner_next:
        inc rdi
        inc r8d
        jmp owner_character
    owner_end:
        test r8d, r8d
        jz invalid
        lea rcx, [rsp + 0x70]
        xor r8d, r8d
        call {FIND_NAME}
        mov r12, qword ptr [rsp + 0x70]
        test r12, r12
        jz owner_mismatch

        call {GET_MANAGER}
        test rax, rax
        jz unavailable
        mov rbx, rax
        cmp qword ptr [rbx + 0x28], 0
        je unavailable
        cmp byte ptr [rbx + 0xe8], 0
        jne busy
        cmp byte ptr [rbx + 0x100], 0
        jne busy

        // The stock remover compares the age float. In the guest mirror it
        // doubles as a per-cell identity, distinct from native battle time.
        mov eax, dword ptr [rsp + 0x60]
        shl eax, 8
        add eax, dword ptr [rsp + 0x64]
        add eax, 65536
        neg eax
        cvtsi2ss xmm0, eax
        movd r13d, xmm0
        call find_cell
        mov rsi, rax
        cmp byte ptr [rsp + 0x68], 0
        je remove
        test rsi, rsi
        jz create

        // Permit a repeated write only if it describes the same mirror.
        cmp qword ptr [rsi + 0x54], r12
        jne owner_mismatch
        cmp dword ptr [rsi + 0x40], r13d
        jne occupied
        movzx eax, byte ptr [rsp + 0x69]
        cmp byte ptr [rsi + 0x30], al
        jne occupied
        movzx eax, word ptr [rsp + 0x6a]
        cmp word ptr [rsi + 0x3c], ax
        jne occupied
        cmp word ptr [rsi + 0xb0], 0
        jne occupied
        jmp success

    create:
        // The native insertion may evict the oldest same-owner object.
        // An authoritative delta must retire it before adding the replacement.
        call scan_array
        jc collision
        cmp r10d, dword ptr [rbx + 0x30 + rax * 4]
        jge busy

        lea rdx, [rip + damage_spawn]
        cmp byte ptr [rsp + 0x69], 0
        je find_spawn
        lea rdx, [rip + spring_spawn]
    find_spawn:
        lea rcx, [rsp + 0x78]
        xor r8d, r8d
        call {FIND_NAME}
        cmp qword ptr [rsp + 0x78], 0
        je native_failed
        lea rdx, [rip + damage_active]
        cmp byte ptr [rsp + 0x69], 0
        je find_activation
        lea rdx, [rip + spring_active]
    find_activation:
        lea rcx, [rsp + 0x80]
        xor r8d, r8d
        call {FIND_NAME}
        cmp qword ptr [rsp + 0x80], 0
        je native_failed

        mov rcx, rbx
        lea rdx, [rip + 0x11223344]
        call {CHECK_OUTER}
        call {TRAP_CLASS}
        mov rdx, rax
        lea rcx, [rsp + 0x20]
        call {INIT_OBJECT_PARAMS}
        lea rcx, [rsp + 0x20]
        mov qword ptr [rsp + 0x28], rbx
        call {NEW_OBJECT}
        test rax, rax
        jz native_failed
        mov rsi, rax
        mov al, byte ptr [rsp + 0x69]
        mov byte ptr [rsi + 0x30], al
        mov rax, qword ptr [rsp + 0x60]
        mov qword ptr [rsi + 0x34], rax
        mov ax, word ptr [rsp + 0x6a]
        mov word ptr [rsi + 0x3c], ax
        mov dword ptr [rsi + 0x40], r13d
        mov rax, qword ptr [rsp + 0x78]
        mov qword ptr [rsi + 0x44], rax
        mov rax, qword ptr [rsp + 0x80]
        mov qword ptr [rsi + 0x4c], rax
        mov qword ptr [rsi + 0x54], r12
        mov word ptr [rsi + 0xb0], 0

        mov rcx, rsi
        mov rdx, qword ptr [rbx + 0x28]
        call {SPAWN_ACTOR}
        test rax, rax
        jz native_failed
        mov rcx, rsi
        mov rdx, qword ptr [rbx + 0x28]
        call {REGISTER_ACTOR}
        mov rcx, rbx
        mov rdx, rsi
        cmp byte ptr [rsp + 0x69], 0
        jne register_spring
        call {REGISTER_DAMAGE}
        jmp verify_creation
    register_spring:
        call {REGISTER_SPRING}
    verify_creation:
        call find_cell
        cmp rax, rsi
        jne native_failed
        jmp success

    remove:
        test rsi, rsi
        jz success
        cmp qword ptr [rsi + 0x54], r12
        jne owner_mismatch
        cmp dword ptr [rsi + 0x40], r13d
        jne occupied
        cmp qword ptr [rsi + 0x28], 0
        je native_failed
        movzx eax, byte ptr [rsi + 0x30]
        cmp eax, 1
        ja occupied
        mov byte ptr [rsp + 0x69], al
        call scan_array
        jc collision
        mov rcx, rbx
        mov rdx, rsi
        call {REMOVE_TRAP}
        call find_cell
        test rax, rax
        jnz native_failed
    success:
        mov eax, 1
        jmp done
    invalid:
        mov eax, -2
        jmp done
    unavailable:
        mov eax, -3
        jmp done
    owner_mismatch:
        mov eax, -4
        jmp done
    occupied:
        mov eax, -5
        jmp done
    busy:
        mov eax, -6
        jmp done
    native_failed:
        mov eax, -7
        jmp done
    collision:
        mov eax, -8
    done:
        add rsp, 0x90
        pop r13
        pop r12
        pop rdi
        pop rsi
        pop rbx
        ret

    find_cell:
        mov rcx, rbx
        mov edx, dword ptr [rsp + 0x68]
        mov r8d, dword ptr [rsp + 0x6c]
        jmp {FIND_TRAP}

    coordinate:
        xor eax, eax
        mov ecx, 3
    digit:
        movzx edx, byte ptr [rdi]
        sub edx, '0'
        cmp edx, 9
        ja bad_digit
        imul eax, eax, 10
        add eax, edx
        inc rdi
        dec ecx
        jnz digit
        ret
    bad_digit:
        mov eax, -1
        ret

    // Keep EAX as kind and R10D as the number of objects owned by R12.
    // The stock remover treats NaN as equal, so reject it as well as a
    // duplicate marker. RSI is null on create or the sole removal target.
    scan_array:
        movzx eax, byte ptr [rsp + 0x71]
        mov ecx, eax
        shl ecx, 4
        lea rcx, [rbx + rcx + 0xa8]
        mov r8, qword ptr [rcx]
        mov ecx, dword ptr [rcx + 8]
        xor r10d, r10d
        test ecx, ecx
        jle scan_done
    scan_next:
        mov rdx, qword ptr [r8]
        cmp rdx, rsi
        je next_entry
        mov r9d, dword ptr [rdx + 0x40]
        cmp r9d, r13d
        je scan_collision
        and r9d, 0x7fffffff
        cmp r9d, 0x7f800000
        ja scan_collision
        cmp qword ptr [rdx + 0x54], r12
        jne next_entry
        inc r10d
    next_entry:
        add r8, 8
        dec ecx
        jnz scan_next
    scan_done:
        clc
        ret
    scan_collision:
        stc
        ret

    damage_spawn: .ascii "BATTLE_TRAP_DAMAGE"
        .byte 0
    spring_spawn: .ascii "BATTLE_TRAP_SPRING"
        .byte 0
    damage_active: .ascii "BATTLE_ABILITY_BOOBY_TRAP_EXEC"
        .byte 0
    spring_active: .ascii "BATTLE_ABILITY_SPRINGBOARD_EXEC"
        .byte 0
    """
    assembly = "\n".join(line.split("//", 1)[0] for line in source.splitlines())
    code = bytearray(Ks(KS_ARCH_X86, KS_MODE_64).asm(assembly, stub)[0])
    if stub + len(code) > limit:
        raise ValueError("Trap write bridge exceeds its reserved executable padding")
    displacement = bytes.fromhex("44 33 22 11")
    if code.count(displacement) != 1:
        raise ValueError("Expected one native trap constructor diagnostic relocation")
    offset = code.index(displacement)
    struct.pack_into("<i", code, offset, OUTER_DIAGNOSTIC - (stub + offset + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (reader.BINDING + 7))

    return (
        (reader.BINDING, callback(fallback), callback(stub)),
        (stub, b"\xcc" * len(code), bytes(code)),
    )


def _verify_base(executable, data, extra_read_patches):
    if terrain.isolated_path(executable) != "title-pvp-peer":
        raise ValueError("Trap write bridge requires an isolated title PvP guest")
    for modifications in extra_read_patches:
        terrain.apply_patches(data, modifications, reverse=True)
    terrain.apply_patches(data, reader.patches(), reverse=True)
    terrain.verify_stock(data)


def verify_trap_write_bridge(executable: Path, *, extra_read_patches=()):
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    _verify_base(executable, data, extra_read_patches)


def patch_lab_copy(executable: Path, *, extra_read_patches=()):
    data = bytearray(executable.read_bytes())
    _verify_base(executable, data[:], extra_read_patches)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
