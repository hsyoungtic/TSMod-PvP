"""Read and replay Springboard's secondary confirmation in the native cursor."""

from pathlib import Path
import struct
import tempfile

from keystone import KS_ARCH_X86, KS_MODE_64, Ks

import optional_host as host
import terrain_lab as terrain
import trap_read_lab as reader


STUB = 0x58DD00
STUB_END = 0x58E000
GET_CONTROLLER = 0xDE3B60
GET_CURSOR_ROOT = 0xCEFD00
DIRECTION_ROTATOR = 0xF88140
ROTATOR_QUATERNION = 0x1301A90
NATIVE_CONFIRM = 0xDF5790


def patches(stub=STUB, limit=STUB_END, fallback=None):
    if fallback is None:
        fallback = reader.STUB
    source = f"""
        test rcx, rcx
        jz {fallback}
        cmp byte ptr [rcx], '@'
        jne {fallback}
        cmp byte ptr [rcx + 1], 'D'
        jne {fallback}
        cmp byte ptr [rcx + 2], ':'
        jne {fallback}
        mov al, byte ptr [rcx + 3]
        test al, al
        jz marker
        cmp al, 'R'
        je parse_read
        cmp al, 'C'
        jne invalid
        movzx eax, byte ptr [rcx + 4]
        sub eax, '0'
        cmp eax, 7
        ja invalid
        cmp byte ptr [rcx + 5], 0
        jne invalid
        jmp controller
    parse_read:
        cmp byte ptr [rcx + 4], 0
        jne invalid
        mov eax, -1
    controller:
        sub rsp, 0x78
        mov dword ptr [rsp + 0x68], eax
        call {GET_CONTROLLER}
        test rax, rax
        jz unavailable
        mov qword ptr [rsp + 0x58], rax
        mov rcx, qword ptr [rax + 0x38]
        test rcx, rcx
        jz unavailable
        mov qword ptr [rsp + 0x60], rcx
        cmp dword ptr [rsp + 0x68], 0
        jl read_direction

        cmp byte ptr [rax + 0xe8], 0x1d
        jne wrong_mode
        call {GET_CURSOR_ROOT}
        test rax, rax
        jz unavailable
        mov rax, qword ptr [rax + 0x130]
        test rax, rax
        jz unavailable
        mov qword ptr [rsp + 0x50], rax
        movups xmm0, xmmword ptr [rax + 0x1c0]
        movaps xmmword ptr [rsp + 0x40], xmm0

        lea rcx, [rsp + 0x20]
        mov edx, dword ptr [rsp + 0x68]
        call {DIRECTION_ROTATOR}
        lea rcx, [rsp + 0x20]
        lea rdx, [rsp + 0x30]
        call {ROTATOR_QUATERNION}
        mov rax, qword ptr [rsp + 0x50]
        movaps xmm0, xmmword ptr [rsp + 0x30]
        movups xmmword ptr [rax + 0x1c0], xmm0
        mov rcx, qword ptr [rsp + 0x58]
        mov dl, 0x0f
        call {NATIVE_CONFIRM}

        mov rax, qword ptr [rsp + 0x58]
        cmp byte ptr [rax + 0xe8], 0x1d
        je restore_cursor
        cmp byte ptr [rax + 0xe8], 0x1e
        jne failed_confirmation
        mov rcx, qword ptr [rax + 0x38]
        cmp rcx, qword ptr [rsp + 0x60]
        jne failed_confirmation
        movzx eax, byte ptr [rcx + 0x6c]
        cmp eax, dword ptr [rsp + 0x68]
        jne failed_confirmation
        jmp done

    restore_cursor:
        mov rax, qword ptr [rsp + 0x50]
        movaps xmm0, xmmword ptr [rsp + 0x40]
        movups xmmword ptr [rax + 0x1c0], xmm0
        jmp failed_confirmation
    read_direction:
        cmp byte ptr [rax + 0xe8], 0x1e
        jne wrong_mode
        movzx eax, byte ptr [rcx + 0x6c]
        cmp eax, 7
        jbe done
    failed_confirmation:
        mov eax, -5
        jmp done
    wrong_mode:
        mov eax, -4
        jmp done
    unavailable:
        mov eax, -3
    done:
        add rsp, 0x78
        ret
    invalid:
        mov eax, -2
        ret
    marker:
        mov eax, -27122
        ret
    """
    code = bytes(Ks(KS_ARCH_X86, KS_MODE_64).asm(source, stub)[0])
    if stub + len(code) > limit:
        raise ValueError("Trap direction bridge exceeds its reserved executable padding")

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (reader.BINDING + 7))

    return (
        (reader.BINDING, callback(fallback), callback(stub)),
        (stub, b"\xcc" * len(code), code),
    )


def _verify_base(executable, data, optional_host):
    mode = terrain.isolated_path(executable)
    terrain.apply_patches(data, reader.patches(), reverse=True)
    if optional_host:
        if mode != "title-pvp":
            raise ValueError("Native confirmation requires the isolated title PvP host")
        terrain.apply_patches(data, host.patches(), reverse=True)
    terrain.verify_stock(data)


def verify_trap_direction_bridge(executable: Path, *, optional_host=False):
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, patches(), reverse=True)
    _verify_base(executable, data, optional_host)


def patch_lab_copy(executable: Path, *, optional_host=False):
    data = bytearray(executable.read_bytes())
    _verify_base(executable, data[:], optional_host)
    terrain.apply_patches(data, patches())
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
