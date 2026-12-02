"""Reserve an RX section for field bridges on the supported Win64 image."""

import struct
from pathlib import Path
import tempfile

import inventory_lab as inventory
import optional_host as host


RVA = 0x58AB000
RAW = 0x529A000
SECTION_HEADER = 0x468
FILE_ALIGNMENT = 0x200
SECTION_ALIGNMENT = 0x1000
CERTIFICATE_SIZE = 0x2858
NAME = b".pvpfg\0\0"
PROTECTION = 0x60000020  # readable, executable, contains code
BRIDGE_SIZE = 0x2200
COMBINED_BRIDGE_SIZE = 0x2800
ALL_SKILLS_SUPPORTED = True


def start(status_bridge=False):
    if status_bridge:
        return RVA + ((inventory.COMBINED_SIZE + SECTION_ALIGNMENT - 1) & -SECTION_ALIGNMENT)
    return RVA


def _layout(size, status_bridge):
    if not 0 < size <= 0x10000:
        raise ValueError("Field bridge section size is out of range")
    existing_size = inventory.COMBINED_SIZE if status_bridge else 0
    section_count = 10 if status_bridge else 9
    header_offset = SECTION_HEADER + (40 if status_bridge else 0)
    section_rva = start(status_bridge)
    section_raw = RAW + existing_size
    raw_size = (size + FILE_ALIGNMENT - 1) & -FILE_ALIGNMENT
    image_size = section_rva + ((size + SECTION_ALIGNMENT - 1) & -SECTION_ALIGNMENT)
    header = struct.pack("<8sIIIIIIHHI", NAME, size, section_rva, raw_size, section_raw, 0, 0, 0, 0, PROTECTION)
    base_code_size = 0x3A6A400 + existing_size
    fields = (
        (0x1FE, "<H", section_count, section_count + 1),       # COFF NumberOfSections
        (0x214, "<I", base_code_size, base_code_size + raw_size),  # PE32+ SizeOfCode
        (0x248, "<I", section_rva, image_size),              # PE32+ SizeOfImage
        (0x2A0, "<I", section_raw, section_raw + raw_size),  # Security directory file pointer
    )
    return section_raw, raw_size, header_offset, header, fields


def _check_layout(data, size, *, installed, status_bridge):
    section_raw, raw_size, header_offset, header, fields = _layout(size, status_bridge)
    expected_inserted = raw_size if installed else 0
    if (len(data) != section_raw + CERTIFICATE_SIZE + expected_inserted
            or data[0x1F8:0x1FC] != b"PE\0\0"
            or struct.unpack_from("<I", data, 0x3C)[0] != 0x1F8
            or struct.unpack_from("<II", data, 0x230) != (SECTION_ALIGNMENT, FILE_ALIGNMENT)
            or struct.unpack_from("<I", data, 0x24C)[0] != 0x600
            or struct.unpack_from("<I", data, 0x2A4)[0] != CERTIFICATE_SIZE):
        raise ValueError("Unexpected field bridge PE layout")
    if status_bridge:
        combined_header = inventory._combined_header()
        if data[SECTION_HEADER:SECTION_HEADER + len(combined_header)] != combined_header:
            raise ValueError("Expected the existing inventory and status section")
    expected_header = header if installed else bytes(len(header))
    if data[header_offset:header_offset + len(header)] != expected_header:
        raise ValueError("Unexpected field bridge section header")
    for offset, encoding, stock, patched in fields:
        if struct.unpack_from(encoding, data, offset)[0] != (patched if installed else stock):
            raise ValueError(f"Unexpected field bridge PE field at file offset 0x{offset:x}")
    return section_raw, raw_size, header_offset, header, fields


def add(data, size, *, status_bridge=False):
    """Prepare empty space after the existing sections and before the certificate."""
    section_raw, raw_size, header_offset, header, fields = _check_layout(
        data, size, installed=False, status_bridge=status_bridge)
    data[header_offset:header_offset + len(header)] = header
    for offset, encoding, _, patched in fields:
        struct.pack_into(encoding, data, offset, patched)
    data[section_raw:section_raw] = b"\xcc" * raw_size


def remove(data, size, *, status_bridge=False):
    """Restore the original layout after reversing each bridge's own patches."""
    section_raw, raw_size, header_offset, header, fields = _check_layout(
        data, size, installed=True, status_bridge=status_bridge)
    if data[section_raw:section_raw + raw_size] != b"\xcc" * raw_size:
        raise ValueError("Field bridge section still contains installed code")
    del data[section_raw:section_raw + raw_size]
    data[header_offset:header_offset + len(header)] = bytes(len(header))
    for offset, encoding, stock, _ in fields:
        struct.pack_into(encoding, data, offset, stock)


def missing_preview_patches(stub):
    from keystone import KS_ARCH_X86, KS_MODE_64, Ks

    entry = 0x10A9548
    stock = bytes.fromhex("80 b8 a5 00 00 00 00")
    # The stock null branch already zeroes the predicted HP and TP deltas.
    # Supply neutral preview flags and magnitude, then use its common cleanup.
    code, _ = Ks(KS_ARCH_X86, KS_MODE_64).asm(f"""
        test rax, rax
        jz missing
        cmp byte ptr [rax+0xa5], 0
        jmp {entry + len(stock):#x}
    missing:
        xor ecx, ecx
        xorps xmm0, xmm0
        jmp 0x10A957A
    """, stub, as_bytes=True)
    return (
        (entry, stock, host.jump(entry, stub) + b"\x90" * 2),
        (stub, b"\xcc" * len(code), code),
    )


def battle_patches(peer, *, turn_preview=False, status_bridge=False, buff_read=False,
                   field_objects=True, field_bridges=True, inventory_bridge=False, overheal_bridge=False):
    import ladder_read_lab as ladder_read
    import ladder_write_lab as ladder_write
    import trap_direction_lab as trap_direction
    import trap_read_lab as trap_read
    import trap_write_lab as trap_write
    import turret_read_lab as turret_read
    import turret_replica_lab as turret_replica
    import turn_preview_lab as timeline
    import status_duration_lab as status
    import buff_read_lab as buffs
    import wall_hp_lab as wall
    import overheal_lab as overheal

    base = start((peer and status_bridge) or inventory_bridge)
    modifications = []
    if peer:
        modifications.append(missing_preview_patches(base + 0x400))
    if buff_read:
        modifications.append(buffs.patches(write=peer, status_bridge=status_bridge,
                                           stub=base + BRIDGE_SIZE, limit=base + 0x2450))
    if peer and field_objects:
        wall_stub = base + 0x2450
        modifications.append(wall.patches(wall_stub, base + 0x2600))
    if peer and overheal_bridge:
        modifications.append(overheal.patches(base + 0x2600))
    if not field_bridges:
        return tuple(modifications)
    fallback = status.STUB if status_bridge else ladder_read.STOCK_COUNT
    if turn_preview:
        fallback = timeline.patches(peer, status_bridge=status_bridge, terrain_bridge=True)[1][0]
    if inventory_bridge:
        fallback = inventory.COMBINED_STUB
    ladder_slot, trap_slot = base, base + 0x200
    ladder_writer, trap_writer, direction = base + 0x600, base + 0xC00, base + 0x1200
    turret_slot, turret_writer = base + 0x1800, base + 0x1B40
    modifications.extend((
        ladder_read.patches(ladder_slot, trap_slot, fallback),
        trap_read.patches(trap_slot, base + 0x400),
        turret_read.patches(stub=turret_slot, limit=turret_writer, read_hp=True),
        ladder_write.patches(ladder_writer, trap_writer, ladder_slot),
    ))
    if peer:
        modifications.append(trap_write.patches(trap_writer, direction, trap_slot))
    modifications.append(trap_direction.patches(direction, turret_slot, trap_writer if peer else trap_slot))
    if peer:
        modifications.append(turret_replica.patches(stub=turret_writer, limit=base + BRIDGE_SIZE,
                                                    read_stub=turret_slot))
    return tuple(modifications)


def inventory_fallback(peer, *, status_bridge, turn_preview):
    import status_duration_lab as status
    import turn_preview_lab as timeline

    if turn_preview:
        return timeline.patches(peer, status_bridge=status_bridge, terrain_bridge=True)[1][0]
    return status.STUB if status_bridge else status.STOCK_COUNT


def verify_battle_base(data, peer, *, optional_targeting, turn_preview, status_bridge, legacy):
    import terrain_lab as terrain
    import turn_preview_lab as timeline

    if turn_preview:
        terrain.apply_patches(data, timeline.patches(peer, status_bridge=status_bridge, terrain_bridge=True),
                              reverse=True)
    timeline.verify_base(data, optional_targeting=optional_targeting, peer=peer, status_bridge=status_bridge,
                         terrain_bridge=True, field_objects=legacy, buff_read=False)


def patch_lab_copy(executable, *, optional_targeting=False, turn_preview=False, status_bridge=False,
                   buff_read=False, field_objects=None, field_bridges=True, inventory_bridge=False,
                   overheal_bridge=False):
    import terrain_lab as terrain

    peer = terrain.isolated_path(executable) == "title-pvp-peer"
    data = bytearray(executable.read_bytes())
    legacy = field_objects is None
    verify_battle_base(data[:], peer, optional_targeting=optional_targeting, turn_preview=turn_preview,
                       status_bridge=status_bridge, legacy=legacy)
    if inventory_bridge:
        fallback = inventory_fallback(peer, status_bridge=status_bridge, turn_preview=turn_preview)
        inventory.apply_inventory_patches(data, status_bridge=True, fallback=fallback)
    add(data, BRIDGE_SIZE if legacy else COMBINED_BRIDGE_SIZE,
        status_bridge=(peer and status_bridge) or inventory_bridge)
    for patches in battle_patches(peer, turn_preview=turn_preview, status_bridge=status_bridge,
                                  buff_read=buff_read, field_objects=field_objects, field_bridges=field_bridges,
                                  inventory_bridge=inventory_bridge, overheal_bridge=overheal_bridge):
        terrain.apply_patches(data, patches)
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_battle_bridge(executable, *, optional_targeting=False, turn_preview=False, status_bridge=False,
                         buff_read=False, field_objects=None, field_bridges=True, inventory_bridge=False,
                         overheal_bridge=False):
    import terrain_lab as terrain

    peer = terrain.isolated_path(executable) == "title-pvp-peer"
    data = bytearray(executable.read_bytes())
    legacy = field_objects is None
    for patches in reversed(battle_patches(peer, turn_preview=turn_preview, status_bridge=status_bridge,
                                           buff_read=buff_read, field_objects=field_objects,
                                           field_bridges=field_bridges, inventory_bridge=inventory_bridge,
                                           overheal_bridge=overheal_bridge)):
        terrain.apply_patches(data, patches, reverse=True)
    remove(data, BRIDGE_SIZE if legacy else COMBINED_BRIDGE_SIZE,
           status_bridge=(peer and status_bridge) or inventory_bridge)
    if inventory_bridge:
        fallback = inventory_fallback(peer, status_bridge=status_bridge, turn_preview=turn_preview)
        inventory.apply_inventory_patches(data, reverse=True, status_bridge=True, fallback=fallback)
    verify_battle_base(data, peer, optional_targeting=optional_targeting, turn_preview=turn_preview,
                       status_bridge=status_bridge, legacy=legacy)
