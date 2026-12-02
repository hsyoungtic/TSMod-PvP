"""Native turret replica bridge for the supported isolated Win64 executable.

Install this bridge after turret_read_lab. All commands use the actor ID read
from the local turret manager, never an ID published by the other seat.
@U:W returns the feature marker. @U:X accepts eight decimal actor-ID digits
and four decimal HP digits. @U:Y accepts the actor ID and a five-digit angle
in hundredths of a degree offset by 18000. @U:R removes the local actor.
"""

import argparse
from pathlib import Path
import struct
import tempfile

from keystone import KS_ARCH_X86, KS_MODE_64, Ks

import optional_host as host
import terrain_lab as terrain
import turret_read_lab as reader


SPAWN_CALL = 0xF1EC17
QUEUE_ENTRY = 0xD50A20
GRID_LOOKUP = 0xEDED62
STUB = 0x58D800
STUB_END = 0x58DE00
MARKER = -27123
REMOVED = -27124
REPLICA_NAME = "TSMOD_TURRET_MIRROR"


def patches(*, stub=STUB, limit=STUB_END, read_stub=reader.STUB):
    # Use the original SpawnUnit argument marshaller and fire only for the
    # reserved actor name. The map-gimmick constructor shares that ABI.
    # The call adds an eight-byte return address to the 0x88-byte frame,
    # so the original stack arguments at +0x20 through +0x38 are +0xb0 through +0xc8.
    source = f"""
    origin:
        jmp spawn
        .long control - origin
        .long queue_entry - origin
        .long grid_lookup - origin
    spawn:
        sub rsp, 0x88
        mov [rsp+0x40], rcx
        mov [rsp+0x48], rdx
        mov [rsp+0x50], r8
        mov [rsp+0x58], r9
        lea rcx, [rsp+0x60]
        call replica_name
        mov rcx, [rsp+0x40]
        test rax, rax
        je stock_spawn
        cmp rax, [rcx]
        jne stock_spawn
        lea rcx, [rsp+0x60]
        lea rdx, [rip+master_bytes]
        xor r8d, r8d
        call 0x137A580
        mov rdx, [rsp+0x48]
        mov rax, [rax]
        test rax, rax
        je unconstructed
        cmp rax, [rdx]
        jne unconstructed
        call 0xF8C730
        test rax, rax
        je unconstructed
        cmp dword ptr [rax+0x48], 0
        jne unconstructed
        mov rax, [rsp+0xb0]
        mov [rsp+0x20], rax
        mov rax, [rsp+0xb8]
        mov [rsp+0x28], rax
        mov rax, [rsp+0xc0]
        mov [rsp+0x30], rax
        mov rax, [rsp+0xc8]
        mov [rsp+0x38], rax
        mov rcx, [rsp+0x40]
        mov rdx, [rsp+0x48]
        mov r8, [rsp+0x50]
        mov r9, [rsp+0x58]
        call 0xCCEE60
        test rax, rax
        je finish_spawn
        mov [rsp+0x78], rax
        call 0x11DD5A0
        mov rdx, [rsp+0x78]
        mov r8, [rdx+0x10]
        movsxd rcx, dword ptr [rax+0x38]
        cmp ecx, [r8+0x38]
        jg invalid_actor
        mov r8, [r8+0x30]
        lea rax, [rax+0x30]
        cmp [r8+rcx*8], rax
        jne invalid_actor
        jmp finish_spawn
    invalid_actor:
        mov rcx, rdx
        call 0x11DDF70
        jmp finish_spawn
    unconstructed:
        mov rcx, [rsp+0xc0]
        mov rcx, [rcx]
        test rcx, rcx
        je finish_spawn
        call 0x1280000
    finish_spawn:
        lea rcx, [rip+empty]
        call 0xF221A0
        add rsp, 0x90
        jmp 0xF1EC70
    stock_spawn:
        mov rdx, [rsp+0x48]
        mov r8, [rsp+0x50]
        mov r9, [rsp+0x58]
        add rsp, 0x88
        jmp 0xCCF260

    replica_name:
        sub rsp, 0x28
        lea rdx, [rip+name_bytes]
        xor r8d, r8d
        call 0x137A580
        mov rax, [rax]
        add rsp, 0x28
        ret
    lookup_replica:
        sub rsp, 0x38
        mov [rsp+0x20], edx
        call 0xF8C730
        test rax, rax
        je lookup_done
        cmp dword ptr [rax+0x48], 1
        jne lookup_missing
        mov rax, [rax+0x40]
        test rax, rax
        je lookup_done
        mov rax, [rax]
        test rax, rax
        je lookup_done
        mov edx, [rsp+0x20]
        cmp [rax+0xc], edx
        jne lookup_missing
        mov [rsp+0x28], rax
        mov rcx, rax
        call has_replica_name
        test eax, eax
        je lookup_missing
        mov rax, [rsp+0x28]
    lookup_done:
        add rsp, 0x38
        ret
    lookup_missing:
        xor eax, eax
        jmp lookup_done

    has_replica_name:
        sub rsp, 0x38
        mov r8, [rcx+0x130]
        test r8, r8
        je name_missing
        add r8, 0x1d0
        lea rcx, [rsp+0x20]
        call 0xF88090
        mov ecx, [rsp+0x20]
        mov edx, [rsp+0x24]
        call 0xEE0F90
        test rax, rax
        je name_missing
        lea r10, [rip+name_bytes]
        xor r11d, r11d
    test_name:
        mov dl, [rax+r11]
        cmp dl, [r10+r11]
        jne name_missing
        inc r11d
        test dl, dl
        jne test_name
        mov eax, 1
        add rsp, 0x38
        ret
    name_missing:
        xor eax, eax
        add rsp, 0x38
        ret

    control:
        test rcx, rcx
        je stock_read
        cmp byte ptr [rcx], 0x40
        jne stock_read
        cmp byte ptr [rcx+1], 0x55
        jne stock_read
        cmp byte ptr [rcx+2], 0x3a
        jne stock_read
        cmp byte ptr [rcx+3], 0x57
        je marker
        movzx r11d, byte ptr [rcx+3]
        cmp r11b, 0x47
        je parse_actor_id
        cmp r11b, 0x58
        je parse_actor_id
        cmp r11b, 0x59
        je parse_actor_id
        cmp r11b, 0x52
        jne stock_read
    parse_actor_id:
        xor edx, edx
        mov r8d, 8
        lea r9, [rcx+4]
    actor_digit:
        movzx eax, byte ptr [r9]
        sub eax, 0x30
        cmp eax, 9
        ja stock_read
        imul edx, edx, 10
        add edx, eax
        inc r9
        dec r8d
        jne actor_digit
        test edx, edx
        je stock_read
        cmp r11b, 0x58
        je hp_request
        cmp r11b, 0x59
        je direction_request
        cmp byte ptr [r9], 0
        jne stock_read
        cmp r11b, 0x47
        jne remove_actor
        xor r11d, r11d
        jmp update_hp
    remove_actor:
        sub rsp, 0x28
        call lookup_replica
        test rax, rax
        je control_done
        mov rcx, rax
        call 0x11DDF70
        mov eax, {REMOVED}
    control_done:
        add rsp, 0x28
        ret
    marker:
        cmp byte ptr [rcx+4], 0
        jne stock_read
        mov eax, {MARKER}
        ret
    hp_request:
        xor r11d, r11d
        mov r8d, 4
    hp_digit:
        movzx eax, byte ptr [r9]
        sub eax, 0x30
        cmp eax, 9
        ja stock_read
        imul r11d, r11d, 10
        add r11d, eax
        inc r9
        dec r8d
        jne hp_digit
        cmp byte ptr [r9], 0
        jne stock_read
        test r11d, r11d
        jne update_hp
    stock_read:
        jmp {read_stub:#x}
    direction_request:
        xor r11d, r11d
        mov r8d, 5
    direction_digit:
        movzx eax, byte ptr [r9]
        sub eax, 0x30
        cmp eax, 9
        ja stock_read
        imul r11d, r11d, 10
        add r11d, eax
        inc r9
        dec r8d
        jne direction_digit
        cmp byte ptr [r9], 0
        jne stock_read
        cmp r11d, 36000
        ja stock_read
        sub r11d, 18000
        sub rsp, 0x38
        mov [rsp+0x20], r11d
        call lookup_replica
        test rax, rax
        je no_direction
        mov rcx, rax
        mov dword ptr [rsp+0x28], 0
        movss xmm0, dword ptr [rip+hundredth]
        cvtsi2ss xmm1, dword ptr [rsp+0x20]
        mulss xmm1, xmm0
        movss dword ptr [rsp+0x2c], xmm1
        lea rdx, [rsp+0x28]
        call 0xCF8340
        mov eax, 1
    no_direction:
        add rsp, 0x38
        ret

    update_hp:
        sub rsp, 0x58
        mov [rsp+0x30], r11d
        mov dword ptr [rsp+0x34], -1
        call lookup_replica
        test rax, rax
        je hp_done
        xor edx, edx
        mov [rsp+0x20], rdx
        mov [rsp+0x28], rdx
        lea rcx, [rax+0x220]
        mov rax, [rcx]
        lea rdx, [rsp+0x20]
        call [rax+0x48]
        mov rcx, [rsp+0x20]
        test rcx, rcx
        je release_hp_refs
        mov rax, [rcx]
        call [rax+0xb0]
        mov [rsp+0x34], eax
        mov edx, [rsp+0x30]
        test edx, edx
        je release_hp_refs
        sub edx, eax
        mov rcx, [rsp+0x20]
        mov r8d, 1
        call 0xDDA4C0
        mov [rsp+0x34], eax
    release_hp_refs:
        mov rcx, [rsp+0x28]
        test rcx, rcx
        je hp_done
        sub dword ptr [rcx+8], 1
        jne hp_done
        mov rax, [rcx]
        call [rax]
        mov rcx, [rsp+0x28]
        sub dword ptr [rcx+0xc], 1
        jne hp_done
        mov rax, [rcx]
        mov edx, 1
        call [rax+8]
    hp_done:
        mov eax, [rsp+0x34]
        add rsp, 0x58
        ret

    queue_entry:
        cmp byte ptr [rcx+0x14], 0
        je stock_queue
        mov r10, [rcx-8]
        test r10, r10
        je stock_queue
        cmp dword ptr [r10+8], 0
        je stock_queue
        mov r10, [rcx-0x10]
        test r10, r10
        je stock_queue
        sub rsp, 0x58
        mov [rsp+0x28], rcx
        mov [rsp+0x30], rdx
        mov [rsp+0x38], r8
        mov [rsp+0x40], r9
        mov r10d, [r10+0x50]
        mov [rsp+0x48], r10d
        lea rcx, [rsp+0x20]
        call replica_name
        test rax, rax
        je restore_queue
        cmp eax, [rsp+0x48]
        je suppress_queue
        call 0xF8C730
        test rax, rax
        je restore_queue
        mov rcx, rax
        mov edx, [rsp+0x48]
        call 0xF8BE90
        test rax, rax
        je restore_queue
        mov rcx, rax
        call has_replica_name
        test eax, eax
        je restore_queue
    suppress_queue:
        xor eax, eax
        add rsp, 0x58
        ret
    restore_queue:
        mov rcx, [rsp+0x28]
        mov rdx, [rsp+0x30]
        mov r8, [rsp+0x38]
        mov r9, [rsp+0x40]
        add rsp, 0x58
    stock_queue:
        .byte 0x40, 0x55, 0x57, 0x41, 0x54
        jmp {QUEUE_ENTRY + 5:#x}
    grid_lookup:
        test rbx, rbx
        je 0xEDEDC0
        lea rdx, [rsp+0x20]
        mov rcx, rbx
        jmp 0xEDED6A
    name_bytes:
        .asciz "{REPLICA_NAME}"
    master_bytes:
        .asciz "UNIT_MASTER_OBJ_TURRET"
    hundredth:
        .float 0.01
    empty:
        .byte 0, 0
    """
    assembler = Ks(KS_ARCH_X86, KS_MODE_64)
    code, _ = assembler.asm(source, stub, as_bytes=True)
    if code[0] != 0xeb:
        raise ValueError("Unexpected turret bridge entry encoding")
    control_offset, queue_offset, grid_offset = struct.unpack_from("<III", code, 2)
    if stub + len(code) > limit:
        raise ValueError("Turret replica probe exceeds its reserved space")

    def transfer(opcode, address, destination):
        return opcode + struct.pack("<i", destination - address - len(opcode) - 4)

    return (
        (SPAWN_CALL, transfer(b"\xe8", SPAWN_CALL, 0xCCF260), transfer(b"\xe8", SPAWN_CALL, stub)),
        (QUEUE_ENTRY, bytes.fromhex("40 55 57 41 54"), host.jump(QUEUE_ENTRY, stub + queue_offset)),
        # The stock slow path checks each candidate's class. Its failed cast
        # must advance the iterator before dereferencing the battle unit.
        (GRID_LOOKUP, bytes.fromhex("48 8d 54 24 20 48 8b cb"),
         host.jump(GRID_LOOKUP, stub + grid_offset) + b"\x90" * 3),
        (reader.BINDING, transfer(b"\x48\x8d\x05", reader.BINDING, read_stub),
         transfer(b"\x48\x8d\x05", reader.BINDING, stub + control_offset)),
        (stub, b"\xcc" * len(code), code),
    )


def patch_lab_copy(executable: Path, *, optional_host=False, trap_read=False):
    reader.verify_turret_read_bridge(executable, optional_host=optional_host, trap_read=trap_read)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    options = parser.parse_args()
    patch_lab_copy(options.executable)
