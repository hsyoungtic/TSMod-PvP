"""Verify relocation into a reserved RX section and map it as a Windows image."""

import ctypes
from pathlib import Path
import struct
import sys
import tempfile

from verify_ladder_read_probe import MOD, ROOT, expect_rejected

sys.path.insert(0, str(MOD))
import field_bridge_section as section
import buff_read_lab as buffs
import inventory_lab as inventory
import ladder_read_lab as ladder_read
import ladder_write_lab as ladder
import optional_host
import status_duration_lab as status_duration
import status_write_lab as status_write
import terrain_lab as terrain
import turn_preview_lab as timeline


def verify_mapping(path, writer_rva, *, combined=False, turn_preview=True):
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileMappingW.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                          wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR)
    kernel.CreateFileMappingW.restype = wintypes.HANDLE
    kernel.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.DWORD, ctypes.c_size_t)
    kernel.MapViewOfFile.restype = ctypes.c_void_p
    kernel.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        mapping = kernel.CreateFileMappingW(handle, None, 0x1000002, 0, 0, None)  # SEC_IMAGE | PAGE_READONLY
        if not mapping:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            address = kernel.MapViewOfFile(mapping, 4, 0, 0, 0)
            if not address:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                image_binding = address + ladder_read.BINDING
                instruction = ctypes.string_at(image_binding, 7)
                assert instruction[:3] == b"\x48\x8d\x05"
                callback_address = image_binding + 7 + struct.unpack_from("<i", instruction, 3)[0]
                assert callback_address == address + writer_rva
                # Capability branches do not invoke game methods before initialization.
                read_marker = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_char_p)(callback_address)
                assert read_marker(b"@L?") == ladder.MARKER
                assert read_marker(b"@L:") == ladder_read.MARKER
                if turn_preview:
                    assert read_marker(b"@AT:") == -1
                if combined:
                    assert read_marker(b"@Q:") == -1
                    for binding, signature, marker in (
                        (buffs.BINDING, b"@V:", -1),
                    ):
                        instruction = ctypes.string_at(address + binding, 7)
                        callback = address + binding + 7 + struct.unpack_from("<i", instruction, 3)[0]
                        assert ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_char_p)(callback)(signature) == marker
            finally:
                kernel.UnmapViewOfFile(address)
        finally:
            kernel.CloseHandle(mapping)
    finally:
        kernel.CloseHandle(handle)


def verify_section(status_bridge):
    stock = ROOT.parent / "TRIANGLE_STRATEGY/Binaries/Win64" / terrain.EXE
    size = 0x2000
    data = bytearray(stock.read_bytes())
    terrain.verify_stock(data)
    certificate = data[section.RAW:]
    if status_bridge:
        inventory.ensure_combined_code(data)
        terrain.apply_patches(data, status_duration.patches())
        terrain.apply_patches(data, (*status_write.patches(), status_write.data_patches()))
    timeline_patches = timeline.patches(peer=True, status_bridge=status_bridge)
    terrain.apply_patches(data, timeline_patches)
    regular_callback = timeline_patches[1][0]
    rva = section.start(status_bridge)
    raw = section.RAW + (inventory.COMBINED_SIZE if status_bridge else 0)
    section.add(data, size, status_bridge=status_bridge)
    assert data[raw + size:] == certificate
    assert optional_host.file_offset(data, rva) == raw
    expect_rejected(lambda: section.add(data, size, status_bridge=status_bridge))
    expect_rejected(lambda: section.remove(data, size + 1, status_bridge=status_bridge))
    reader = ladder_read.patches(stub=rva, limit=rva + 0x200, fallback=regular_callback)
    writer = ladder.patches(stub=rva + 0x200, limit=rva + size, fallback=rva)
    terrain.apply_patches(data, reader)
    terrain.apply_patches(data, writer)
    expect_rejected(lambda: section.remove(data, size, status_bridge=status_bridge))
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        disposable = Path(folder) / terrain.EXE
        disposable.write_bytes(data)
        verify_mapping(disposable, writer[1][0])
    terrain.apply_patches(data, writer, reverse=True)
    terrain.apply_patches(data, reader, reverse=True)
    section.remove(data, size, status_bridge=status_bridge)
    terrain.apply_patches(data, timeline_patches, reverse=True)
    if status_bridge:
        terrain.apply_patches(data, (*status_write.patches(), status_write.data_patches()), reverse=True)
        terrain.apply_patches(data, status_duration.patches(), reverse=True)
        inventory.remove_combined_code(data)
    terrain.verify_stock(data)


def verify_combination(peer, turn_preview):
    stock = ROOT.parent / "TRIANGLE_STRATEGY/Binaries/Win64" / terrain.EXE
    mode = "title-pvp-peer" if peer else "title-pvp"
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        exe = Path(folder) / "pvp_lab" / mode / "runtime/TRIANGLE_STRATEGY/Binaries/Win64" / terrain.EXE
        exe.parent.mkdir(parents=True)
        exe.write_bytes(stock.read_bytes())
        if not peer:
            optional_host.patch_lab_copy(exe)
        terrain.patch_lab_copy(exe)
        status_duration.patch_lab_copy(exe, optional_host=not peer, terrain_bridge=True)
        if peer:
            status_write.patch_lab_copy(exe, terrain_bridge=True)
        if turn_preview:
            timeline.patch_lab_copy(exe, optional_targeting=not peer, peer=peer, status_bridge=True,
                                    terrain_bridge=True)
        options = dict(optional_targeting=not peer, turn_preview=turn_preview, status_bridge=True,
                       buff_read=True, field_objects=peer, inventory_bridge=True, overheal_bridge=peer)
        section.patch_lab_copy(exe, **options)
        if turn_preview:
            from steam_game import verify_all_skills_runtime
            verify_all_skills_runtime(exe.parent, peer=peer)
            expect_rejected(lambda: verify_all_skills_runtime(exe.parent, peer=not peer))
        else:
            section.verify_battle_bridge(exe, **options)
        verify_mapping(exe, section.start(True) + 0x600, combined=True, turn_preview=turn_preview)


if __name__ == "__main__":
    for status_enabled in (False, True):
        verify_section(status_enabled)
    for peer in (False, True):
        for turn_preview in (False, True):
            verify_combination(peer, turn_preview)
    print("Windows mapped the field section with regular and combined status bridges. Ladder and timeline markers passed and the stock hash was restored.")
