"""Read and reconcile an isolated team's native battle item inventory."""

from pathlib import Path
import struct
import tempfile

import overheal_lab as overheal
import optional_host as host
import status_duration_lab as status
import terrain_lab as terrain


STUB = 0x58D200
STUB_END = 0x58D800
ROUTE_STUB = 0x58D800
ROUTE_STUB_END = 0x58E000
# The status bridge occupies both stock executable padding ranges. Combined
# builds place inventory and the status writer's selector data in a
# read/execute section immediately before the stock certificate table.
COMBINED_STUB = 0x58AB000
COMBINED_ROUTE_STUB = COMBINED_STUB + 0x600
COMBINED_STATUS_DATA = COMBINED_STUB + 0xC00
COMBINED_SIZE = 0x1400
COMBINED_ROUTE_END = COMBINED_STUB + 0xC00
COMBINED_RAW = 0x529A000
COMBINED_SECTION_HEADER = 0x468
# Keep mutable state in the writable .msvcjmc section. Its original eight
# bytes remain untouched. Extending VirtualSize maps verified zero padding.
STATE_SECTION_VSIZE = 0x3D0
STATE = 0x56EB010
STATE_SIZE = 0x40
GET_TEAM = 0xD55310
STOCK_INVENTORY = 0xD55540
GAME_GLOBAL = 0x4E0F1D0
GET_GAME_DATA_PAIR = 0xD2E160
GET_ITEM_DATA_CONTEXT = 0xE02810
FIND_ITEM_ROW = 0xEF6FE0
COUNT_ITEM = 0xF38380
FORMAT_ITEM_COUNT_CALL = 0x110A56F
VALIDATE_ITEM_COUNT_CALL = 0xFC6322
SNAPSHOT = 0xFCBDF0
FREE = 0x1280000
CHANGE_COUNT = 0xD0CE00


def patches(*, status_bridge=False, fallback=None):
    stub = COMBINED_STUB if status_bridge else STUB
    route_stub = COMBINED_ROUTE_STUB if status_bridge else ROUTE_STUB
    if fallback is None:
        fallback = status.STUB if status_bridge else status.STOCK_COUNT
    code = bytearray()
    labels = {}
    references = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(name):
        labels[name] = stub + len(code)

    def branch(opcode, target):
        emit(opcode)
        references.append((len(code), target))
        code.extend(b"\0" * 4)

    # Route only the inventory namespace here. Status and ordinary actor
    # queries use the original callback chain for this configuration.
    emit("48 85 c9")
    branch("0f 84", fallback)
    emit("80 39 40")
    branch("0f 85", fallback)
    emit("80 79 01 49")
    branch("0f 85", fallback)
    for symbol in ("+", "-"):
        emit(f"80 79 02 {ord(symbol):02x}")
        branch("0f 84", f"route_{symbol}")
    emit("80 79 02 3a")
    branch("0f 85", "operation")
    emit("80 79 03 00")
    branch("0f 85", "bad_input")
    emit("b8 ff ff ff ff c3")                  # @I:

    for symbol in ("+", "-"):
        mark(f"route_{symbol}")
        emit("80 79 03 00")
        branch("0f 85", "bad_input")
        emit(f"b9 {int(symbol == '+'):02x} 00 00 00")
        branch("e9", route_stub)

    mark("operation")
    emit("41 ba ff ff ff ff")                  # desired = -1 for read
    emit("80 79 02 52")
    branch("0f 84", "side")
    emit("80 79 02 57")
    branch("0f 85", "bad_input")
    emit("45 31 d2")                           # distinguish a write while parsing the side
    mark("side")
    emit("44 0f b6 59 03 41 83 eb 30 41 83 fb 01")
    branch("0f 87", "bad_input")
    emit("48 8d 51 04 45 85 d2")
    branch("0f 88", "separator")
    emit("44 0f b6 12 41 83 ea 30 41 83 fa 09")
    branch("0f 87", "bad_input")
    emit("0f b6 42 01 83 e8 30 83 f8 09")
    branch("0f 87", "bad_input")
    emit("45 6b d2 0a 41 01 c2 48 83 c2 02")
    mark("separator")
    emit("80 3a 3a")
    branch("0f 85", "bad_input")
    emit("48 ff c2")
    for offset, char in enumerate(b"ITEM_"):
        emit(f"80 7a {offset:02x} {char:02x}")
        branch("0f 85", "bad_input")
    emit("48 8d 4a 05 80 39 00")
    branch("0f 84", "bad_input")
    emit("41 b8 3b 00 00 00")                  # 59 suffix bytes maximum
    mark("item_char")
    emit("0f b6 01 84 c0")
    branch("0f 84", "query")
    emit("41 ff c8")
    branch("0f 88", "bad_input")
    emit("3c 5f")
    branch("0f 84", "next_char")
    emit("83 e8 41 83 f8 19")
    branch("0f 86", "next_char")
    emit("83 c0 11 83 f8 09")
    branch("0f 87", "bad_input")
    mark("next_char")
    emit("48 ff c1")
    branch("e9", "item_char")
    mark("bad_input")
    emit("b8 fe ff ff ff c3")

    # Frame offsets after the ordinary Win64 shadow space. The team pair owns
    # a strong reference for the entire call and keeps its item map alive.
    # 0x20 team pair, 0x30 map, 0x38 FName, 0x40 result, 0x44 side,
    # 0x48 requested count, 0x4c pending delta, 0x50 snapshot, 0x60 item text.
    mark("query")
    emit("48 83 ec 68 48 89 54 24 60 44 89 5c 24 44")
    emit("44 89 54 24 48 44 89 54 24 4c")
    emit("c7 44 24 40 fe ff ff ff 31 c0 48 89 44 24 20 48 89 44 24 28")
    # D310C0 indexes the team array without checking its current size.
    branch("48 8b 05", GAME_GLOBAL)
    emit("48 85 c0")
    branch("0f 84", "return")
    emit("48 8b 80 28 04 00 00 48 85 c0")
    branch("0f 84", "return")
    emit("48 8b 40 38 48 85 c0")
    branch("0f 84", "return")
    emit("44 39 58 50")
    branch("0f 8e", "return")
    emit("48 83 78 48 00")
    branch("0f 84", "return")
    emit("44 89 da 48 8d 4c 24 20")
    branch("e8", GET_TEAM)
    emit("48 8b 44 24 20 48 8b 4c 24 28 48 85 c0")
    branch("0f 84", "release")
    emit("48 85 c9")
    branch("0f 84", "return")
    emit("83 79 08 00")
    branch("0f 8e", "return")
    emit("48 39 41 10")
    branch("0f 85", "release")
    emit("8b 54 24 44 38 10")                   # team[0] is the side enum
    branch("0f 85", "release")
    emit("48 8b 50 08 48 8b 48 10 48 85 d2")
    branch("0f 84", "release")
    emit("48 85 c9")
    branch("0f 84", "release")
    emit("83 79 08 00")
    branch("0f 8e", "release")
    emit("48 39 51 10")
    branch("0f 85", "release")
    emit("48 89 54 24 30")
    branch("e8", GET_GAME_DATA_PAIR)
    emit("48 85 c0")
    branch("0f 84", "release")
    emit("48 8b 00 48 85 c0")
    branch("0f 84", "release")
    emit("48 8b 80 d8 07 00 00 48 85 c0")
    branch("0f 84", "release")
    emit("48 8b 40 10 48 85 c0")
    branch("0f 84", "release")
    emit("48 39 44 24 30")
    branch("0f 84", "release")

    # Look up the process-local FName without inserting arbitrary names.
    # The item-row accessor rejects IDs absent from the stock item table.
    emit("48 8b 54 24 60 48 8d 4c 24 38 45 31 c0")
    branch("e8", status.TO_FNAME)
    emit("48 83 7c 24 38 00")
    branch("0f 84", "release")
    branch("e8", GET_ITEM_DATA_CONTEXT)
    emit("48 85 c0")
    branch("0f 84", "release")
    emit("48 83 78 68 00")
    branch("0f 84", "release")
    emit("48 8d 4c 24 38")
    branch("e8", FIND_ITEM_ROW)
    emit("48 85 c0")
    branch("0f 84", "release")

    mark("snapshot")
    emit("31 d2 48 89 54 24 50 48 89 54 24 58")
    emit("48 8b 4c 24 30 4c 8d 44 24 50")
    branch("e8", SNAPSHOT)
    emit("48 8b 4c 24 50 8b 54 24 58 4c 8b 44 24 38 31 c0")
    emit("3b 54 24 5c")
    branch("0f 87", "bad_snapshot")
    emit("48 85 c9")
    branch("0f 85", "scan_snapshot")
    emit("85 d2")
    branch("0f 85", "release")
    branch("e9", "count_ready")
    mark("scan_snapshot")
    emit("49 89 c9 85 d2")
    branch("0f 8e", "free_snapshot")
    mark("item_loop")
    emit("4d 39 01")
    branch("0f 84", "found")
    emit("49 83 c1 0c ff ca")
    branch("0f 85", "item_loop")
    branch("e9", "free_snapshot")
    mark("found")
    emit("41 8b 41 08")
    branch("e9", "free_snapshot")
    mark("bad_snapshot")
    emit("48 85 c9")
    branch("0f 84", "release")
    emit("b8 fe ff ff ff")
    mark("free_snapshot")
    emit("89 44 24 60")
    branch("e8", FREE)
    emit("8b 44 24 60")
    mark("count_ready")
    emit("83 f8 63")
    branch("0f 87", "release")
    emit("44 8b 44 24 4c 45 85 c0")
    branch("0f 88", "check_readback")
    emit("41 29 c0")                           # delta = desired - current
    branch("0f 84", "save_count")
    emit("c7 44 24 4c ff ff ff ff")            # perform at most one mutation
    emit("48 8b 4c 24 30 48 8d 54 24 38")
    branch("e8", CHANGE_COUNT)
    branch("e9", "snapshot")
    mark("check_readback")
    emit("83 7c 24 48 ff")
    branch("0f 84", "save_count")
    emit("39 44 24 48")
    branch("0f 85", "release")
    mark("save_count")
    emit("89 44 24 40")

    mark("release")
    emit("48 8b 4c 24 28 48 85 c9")
    branch("0f 84", "return")
    emit("83 79 08 00")
    branch("0f 8e", "return")
    emit("83 69 08 01")
    branch("0f 85", "return")
    emit("48 8b 01 ff 10 48 8b 4c 24 28 83 69 0c 01")
    branch("0f 85", "return")
    emit("48 8b 01 ba 01 00 00 00 ff 50 08")
    mark("return")
    emit("8b 44 24 40 48 83 c4 68 c3")

    for offset, target in references:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, offset, address - (stub + offset + 4))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (status.BINDING + 7))

    if len(code) > STUB_END - STUB:
        raise ValueError("Inventory bridge exceeds its reserved executable space")
    return (
        (status.BINDING, callback(fallback), callback(stub)),
        (stub, b"\xcc" * len(code), bytes(code)),
        *route_patches(route_stub),
    )


def route_patches(route_stub=ROUTE_STUB):
    code = bytearray()
    labels = {}
    references = []

    def emit(instructions):
        code.extend(bytes.fromhex(instructions))

    def mark(name):
        labels[name] = route_stub + len(code)

    def branch(opcode, target):
        emit(opcode)
        references.append((len(code), target))
        code.extend(b"\0" * 4)

    def load_state():
        branch("4c 8d 05", STATE)               # r8 = route state

    # State layout: armed at +0, collection at +8, array at +0x10, then
    # (team, map) per side starting at +0x18. It owns no engine references.
    # All routes are synchronous stock battle Lua/UI/sequence callbacks.
    mark("toggle")
    load_state()
    emit("85 c9")
    branch("0f 85", "arm")
    emit("41 c6 00 00 49 c7 40 08 00 00 00 00 b8 ff ff ff ff c3")
    mark("arm")
    emit("48 83 ec 48")
    branch("e8", "collection")
    emit("48 85 c0")
    branch("0f 84", "toggle_error")
    emit("48 89 44 24 20 31 d2")
    branch("e8", "pair")
    emit("48 85 c0")
    branch("0f 84", "toggle_error")
    emit("48 89 44 24 38 4c 89 5c 24 30 ba 01 00 00 00")
    branch("e8", "pair")
    emit("48 85 c0")
    branch("0f 84", "toggle_error")
    emit("48 39 44 24 38")
    branch("0f 84", "toggle_error")
    emit("4d 89 58 28 49 89 40 30")
    emit("48 8b 44 24 30 49 89 40 18 48 8b 44 24 38 49 89 40 20")
    emit("48 8b 44 24 20 49 89 40 08 4d 89 48 10 41 c6 00 01")
    emit("b8 ff ff ff ff 48 83 c4 48 c3")
    mark("toggle_error")
    emit("b8 fe ff ff ff 48 83 c4 48 c3")

    # Resolve the same collection and side array used by D2E120/D310C0.
    # RAX = collection, R9 = array. Preserve RCX (the stock out-pair) and EDX.
    mark("collection")
    branch("48 8b 05", GAME_GLOBAL)
    emit("48 85 c0")
    branch("0f 84", "null")
    emit("48 8b 80 28 04 00 00 48 85 c0")
    branch("0f 84", "null")
    emit("4c 8b 48 40 48 8b 40 38 48 85 c0")
    branch("0f 84", "null")
    emit("4d 85 c9")
    branch("0f 84", "null")
    emit("41 83 79 08 00")
    branch("0f 8e", "null")
    emit("49 39 41 10")
    branch("0f 85", "null")
    emit("83 78 50 02")
    branch("0f 8c", "null")
    emit("4c 8b 48 48 4d 85 c9")
    branch("0f 84", "null")
    emit("c3")

    # Input R9=side array and EDX=side. Returns RAX=map, R10=map control
    # block and R11=team. The current collection owns the team on this thread.
    mark("pair")
    emit("44 8b d2 41 c1 e2 04 4f 8b 1c 11 4f 8b 54 11 08 4d 85 db")
    branch("0f 84", "null")
    emit("4d 85 d2")
    branch("0f 84", "null")
    emit("41 83 7a 08 00")
    branch("0f 8e", "null")
    emit("4d 39 5a 10")
    branch("0f 85", "null")
    emit("41 38 13")
    branch("0f 85", "null")
    emit("49 8b 43 08 4d 8b 53 10 48 85 c0")
    branch("0f 84", "null")
    emit("4d 85 d2")
    branch("0f 84", "null")
    emit("41 83 7a 08 00")
    branch("0f 8e", "null")
    emit("49 39 42 10")
    branch("0f 85", "null")
    # Confirm the persistent map identity with the stock D2E160 field chain.
    branch("4c 8b 1d", GAME_GLOBAL)
    emit("4d 8b 9b 28 04 00 00 4d 8b 5b 18 4d 85 db")
    branch("0f 84", "null")
    emit("4d 8b 9b d8 07 00 00 4d 85 db")
    branch("0f 84", "null")
    emit("4d 8b 5b 10 4d 85 db")
    branch("0f 84", "null")
    emit("4c 39 d8")
    branch("0f 84", "null")
    emit("44 8b da 41 c1 e3 04 4f 8b 1c 19 c3")
    mark("null")
    emit("31 c0 c3")

    # Stock D55540 entry. Armed queries use the verified map or a canonical
    # empty map because some stock callers immediately dereference the result.
    mark("lookup")
    load_state()
    emit("41 80 38 00")
    branch("0f 84", "lookup_stock")
    emit("80 fa 01")
    branch("0f 87", "lookup_stock")
    emit("0f b6 d2 48 83 ec 28")
    branch("e8", "collection")
    emit("48 85 c0")
    branch("0f 84", "lookup_empty")
    emit("49 39 40 08")
    branch("0f 85", "lookup_empty")
    emit("4d 39 48 10")
    branch("0f 85", "lookup_empty")
    branch("e8", "pair")
    emit("48 85 c0")
    branch("0f 84", "lookup_empty")
    emit("c1 e2 04 4d 39 5c 10 18")
    branch("0f 85", "lookup_empty")
    emit("49 39 44 10 20")
    branch("0f 85", "lookup_empty")
    emit("41 ff 42 08")
    branch("e9", "lookup_return")
    mark("lookup_empty")
    branch("48 8d 05", "empty_map")
    emit("45 31 d2")
    mark("lookup_return")
    emit("48 89 01 4c 89 51 08 48 8b c1 48 83 c4 28 c3")
    mark("lookup_stock")
    emit("48 89 5c 24 08")
    branch("e9", STOCK_INVENTORY + 5)

    # Original battle reset invalidates an armed identity even if its
    # allocator reuses every pointer. Keep it armed so stock cannot fall back.
    mark("reset")
    load_state()
    emit("49 39 48 08")
    branch("0f 85", "reset_stock")
    emit("49 c7 40 08 00 00 00 00")
    mark("reset_stock")
    emit("48 89 5c 24 08")
    branch("e9", 0xD2AAC5)

    # Both TEAM_A consumption paths have independently persistent statistics.
    mark("skill_statistics")
    load_state()
    emit("41 80 38 00")
    branch("0f 85", 0xD95573)
    emit("48 8b 45 f7 48 8b 40 20")
    branch("e9", 0xD95519)
    mark("item_statistics")
    load_state()
    emit("41 80 38 00")
    branch("0f 85", 0xEDA7C7)
    branch("e8", GET_GAME_DATA_PAIR)
    branch("e9", 0xEDA774)

    # Shared stock item-effect commit. Several callers bypass the Lua binding.
    mark("reflect")
    load_state()
    emit("41 80 38 00")
    branch("0f 84", "reflect_stock")
    emit("31 c0 c3")                            # report zero persistent changes
    mark("reflect_stock")
    emit("48 89 5c 24 18")
    branch("e9", 0xF68315)

    # The battle command tooltip passes its actor pair as the formatter's
    # fifth argument. Non-battle descriptions pass an empty pair.
    mark("tooltip_count")
    emit("48 8b 45 7f 48 85 c0")
    branch("0f 84", COUNT_ITEM)
    emit("48 8b 00")
    branch("e9", "actor_count")
    # The command validator passes its actor pair in R13 at FC6322.
    mark("validate_count")
    emit("49 8b 45 00")
    mark("actor_count")
    load_state()
    emit("41 80 38 00")
    branch("0f 84", COUNT_ITEM)
    emit("48 85 c0")
    branch("0f 84", COUNT_ITEM)
    emit("48 83 ec 48 48 89 54 24 30")
    emit("48 8d 88 00 04 00 00 48 8b 01 ff 50 68")
    emit("3c 01")
    branch("0f 87", "actor_count_empty")
    emit("0f b6 d0 48 8d 4c 24 20")
    branch("e8", "lookup")
    emit("48 8b 08 48 8b 54 24 30")
    branch("e8", COUNT_ITEM)
    emit("89 44 24 38 48 8b 4c 24 28 48 85 c9")
    branch("0f 84", "actor_count_return")
    emit("83 69 08 01")
    branch("0f 85", "actor_count_return")
    emit("48 8b 01 ff 10 48 8b 4c 24 28 83 69 0c 01")
    branch("0f 85", "actor_count_return")
    emit("48 8b 01 ba 01 00 00 00 ff 50 08")
    mark("actor_count_return")
    emit("8b 44 24 38 48 83 c4 48 c3")
    mark("actor_count_empty")
    emit("31 c0 48 83 c4 48 c3")
    while len(code) % 16:
        emit("cc")
    mark("empty_map")
    empty_map = bytearray(0x50)
    struct.pack_into("<Ii", empty_map, 0x2C, 0x80, -1)
    code.extend(empty_map)

    for offset, target in references:
        address = labels[target] if isinstance(target, str) else target
        struct.pack_into("<i", code, offset, address - (route_stub + offset + 4))

    def hook(address, expected, label):
        original = bytes.fromhex(expected)
        redirect = host.jump(address, labels[label]).ljust(len(original), b"\x90")
        return address, original, redirect

    def count_call(address, label):
        original = COUNT_ITEM - (address + 5)
        redirected = labels[label] - (address + 5)
        return address, b"\xe8" + struct.pack("<i", original), b"\xe8" + struct.pack("<i", redirected)

    end = ROUTE_STUB_END if route_stub == ROUTE_STUB else COMBINED_ROUTE_END
    if route_stub + len(code) > end:
        raise ValueError("Inventory route exceeds its reserved executable space")
    return (
        (route_stub, b"\xcc" * len(code), bytes(code)),
        hook(STOCK_INVENTORY, "48 89 5c 24 08", "lookup"),
        hook(0xD2AAC0, "48 89 5c 24 08", "reset"),
        hook(0xD95511, "48 8b 45 f7 48 8b 40 20", "skill_statistics"),
        hook(0xEDA76F, "e8 ec 39 e5 ff", "item_statistics"),
        hook(0xF68310, "48 89 5c 24 18", "reflect"),
        count_call(FORMAT_ITEM_COUNT_CALL, "tooltip_count"),
        count_call(VALIDATE_ITEM_COUNT_CALL, "validate_count"),
    )


def _combined_fields():
    return (
        (0x1FE, "<H", 9, 10),                              # NumberOfSections
        (0x214, "<I", 0x3A6A400, 0x3A6A400 + COMBINED_SIZE),  # SizeOfCode
        (0x248, "<I", COMBINED_STUB, COMBINED_STUB + 0x2000),  # SizeOfImage
        (0x2A0, "<I", COMBINED_RAW, COMBINED_RAW + COMBINED_SIZE),  # Certificate offset
    )


def _combined_header():
    return struct.pack("<8sIIIIIIHHI", b".tsinv", COMBINED_SIZE, COMBINED_STUB,
                       COMBINED_SIZE, COMBINED_RAW, 0, 0, 0, 0, 0x60000020)


def ensure_combined_code(data):
    """Map the shared inventory/status section, leaving an existing one alone."""
    header = _combined_header()
    if data[COMBINED_SECTION_HEADER:COMBINED_SECTION_HEADER + 6] == b".tsinv":
        for offset, layout, _, patched in _combined_fields():
            if struct.unpack_from(layout, data, offset)[0] != patched:
                raise ValueError("Unexpected PE layout for combined inventory and status bridges")
        if struct.unpack_from("<40s", data, COMBINED_SECTION_HEADER)[0] != header:
            raise ValueError("Unexpected combined section header")
        return
    for offset, layout, stock, patched in _combined_fields():
        if struct.unpack_from(layout, data, offset)[0] != stock:
            raise ValueError("Unexpected PE layout for combined inventory and status bridges")
        struct.pack_into(layout, data, offset, patched)
    struct.pack_into("<40s", data, COMBINED_SECTION_HEADER, header)
    data[COMBINED_RAW:COMBINED_RAW] = b"\xcc" * COMBINED_SIZE


def remove_combined_code(data):
    """Unmap the shared section after every patch inside it has been reversed."""
    if data[COMBINED_SECTION_HEADER:COMBINED_SECTION_HEADER + 6] != b".tsinv":
        return
    for offset, layout, stock, patched in _combined_fields():
        if struct.unpack_from(layout, data, offset)[0] != patched:
            raise ValueError("Unexpected PE layout for combined inventory and status bridges")
        struct.pack_into(layout, data, offset, stock)
    struct.pack_into("<40s", data, COMBINED_SECTION_HEADER, bytes(40))
    end = COMBINED_RAW + COMBINED_SIZE
    if data[COMBINED_RAW:end] != b"\xcc" * COMBINED_SIZE:
        raise ValueError("Unexpected data in the combined inventory section")
    del data[COMBINED_RAW:end]


def apply_inventory_patches(data, *, reverse=False, status_bridge=False, fallback=None):
    original = struct.pack("<I", 8)
    expanded = struct.pack("<I", STATE + STATE_SIZE - 0x56EB000)
    expected, replacement = (expanded, original) if reverse else (original, expanded)
    if data[STATE_SECTION_VSIZE:STATE_SECTION_VSIZE + 4] != expected:
        raise ValueError("Unexpected writable section size for the inventory route")
    offset = host.file_offset(data, STATE)
    if any(data[offset:offset + STATE_SIZE]):
        raise ValueError("Inventory route state must be zero-initialized")
    if status_bridge and not reverse:
        ensure_combined_code(data)
    terrain.apply_patches(data, patches(status_bridge=status_bridge, fallback=fallback), reverse=reverse)
    if status_bridge and reverse:
        offset = host.file_offset(data, COMBINED_STATUS_DATA)
        size = COMBINED_STUB + COMBINED_SIZE - COMBINED_STATUS_DATA
        if data[offset:offset + size] == b"\xcc" * size:
            remove_combined_code(data)
    data[STATE_SECTION_VSIZE:STATE_SECTION_VSIZE + 4] = replacement


def verify_base(executable, data, *, optional_host, status_bridge):
    mode = terrain.isolated_path(executable)
    if status_bridge:
        if mode == "title-pvp-peer":
            from status_write_lab import patches as write_patches, data_patches
            terrain.apply_patches(data, (*write_patches(), data_patches()), reverse=True)
        terrain.apply_patches(data, status.patches(), reverse=True)
        remove_combined_code(data)
    overheal.verify_base(executable, data, optional_host=optional_host, terrain_bridge=False)


def verify_inventory_bridge(executable: Path, *, optional_host=False, status_bridge=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    apply_inventory_patches(data, reverse=True, status_bridge=status_bridge)
    verify_base(executable, data, optional_host=optional_host, status_bridge=status_bridge)


def patch_lab_copy(executable: Path, *, optional_host=False, status_bridge=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    verify_base(executable, data[:], optional_host=optional_host, status_bridge=status_bridge)
    apply_inventory_patches(data, status_bridge=status_bridge)
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        stream.write(data)
        temporary = Path(stream.name)
    try:
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)
