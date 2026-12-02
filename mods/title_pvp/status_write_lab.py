"""Mirror authoritative native status slots in the isolated PvP guest."""

from pathlib import Path
import struct
import tempfile

import buff_read_lab as buff
import inventory_lab as inventory
import overheal_lab as overheal
import status_duration_lab as duration
import terrain_lab as terrain


BINDING = 0x637F3A
STUB = 0x58D600
SELECTOR_DATA = inventory.COMBINED_STATUS_DATA
SELECTOR_LIMIT = SELECTOR_DATA + 0x600
CONTEXT_STUB = SELECTOR_LIMIT
CONTEXT_LIMIT = inventory.COMBINED_STUB + inventory.COMBINED_SIZE
STOCK_ADD = 0xED40B0
TO_FNAME = 0x137A580
FIND_EFFECT_ROW = 0xC9F9B0
REMOVE_EFFECT = 0xDD4790
APPLY_EFFECT = 0xDD10D0
GET_BATTLE_CONTROLLER = 0xDE3B60
FIND_ABILITY_INDEX = 0xDED4D0
CREATE_ABILITY_ATTACK = 0xD9BBD0
COVER = 36
COVER_MASTER = 44

ORIGINS = (
    ("P", 2, "POISON", "POISON_THROW"),
    ("S", 3, "SLEEP", "SLEEPY_DAGGER"),
    ("B", 4, "BLIND", "BLIND_ARROW"),
    ("T", 3, "SLEEP", "TRANQUILIZER"),
    ("K", 3, "SLEEP", "BREAK_SKULL"),
    ("G", 2, "POISON", "POISON_DANCE"),
    ("M", 2, "POISON_P019", "AUTO_POSION"),
    ("D", 4, "BLIND", "DARKNESS_ARROW"),
    ("R", 30, "REGENE", "REGEN"),
    ("I", 8, "IMMOVABLE", ""),
    ("V", 7, "STEALTH", ""),
    ("F", 22, "ABSORB_FIRE", ""),
    ("A", 1, "PARALYSIS", ""),
    ("E", 5, "SILENCE", ""),
    ("Y", 14, "AMBUSH_BY_BOW", ""),
    ("J", 9, "COUNTER_FIRE", ""),
    ("L", 34, "DELAY_DAMAGE_1T", ""),
    ("X", 1, "PARALYSIS", "SPARK"),
    ("Z", 1, "PARALYSIS", "LIGHTNING"),
    ("H", 11, "INVINCIBLE_COUNT", ""),
    ("N", 13, "REFLECT_ICE", ""),
    ("U", 48, "INVINCIBLE_COUNT_REFLECT_ICE", ""),
    ("O", 29, "AUTO_REVIVE", ""),
    ("W", 1, "PARALYSIS_1T", ""),
    ("a", 1, "PARALYSIS_1T", "ANGRY_SKY"),
    ("Q", 6, "ANGRY", ""),
    ("g", 31, "TEMPTATION", ""),
    ("c", 31, "TEMPTATION_1T", ""),
    ("q", 6, "ANGRY_1T", ""),
    ("i", 12, "INVINCIBLE_TURN_1", ""),
    ("o", 35, "CHANGE_AROUND_UNIT_PARAM", "GUARDIAN"),
    ("s", 41, "STOP", ""),
    ("e", COVER, "COVER", "COVER_P001"),
    ("h", COVER, "COVER", "COVER"),
    ("m", COVER_MASTER, "COVER_MASTER", ""),
)
COUNTED_ENUMS = (11, 13, 29, 48)


def selector_layout():
    """Build the selector table and NUL-terminated row names in the shared section."""
    effect_names = dict.fromkeys(effect for _, _, effect, _ in ORIGINS)
    attack_names = dict.fromkeys(attack for _, _, _, attack in ORIGINS)
    names = {effect: f"BATTLE_STATUSEFFECT_{effect}" for effect in effect_names}
    names.update({f"attack_{attack}": f"BATTLE_ABILITY_{attack}" if attack else ""
                  for attack in attack_names})
    blob = bytearray(len(ORIGINS) * struct.calcsize("<BBBxhh"))
    labels = {}
    for label, name in sorted(names.items(), key=lambda entry: -len(entry[1])):
        record = name.encode("ascii") + b"\0"
        labels[label] = SELECTOR_DATA + len(blob)
        blob.extend(record)
    for index, (prefix, enum, effect, attack) in enumerate(ORIGINS):
        entry = SELECTOR_DATA + index * struct.calcsize("<BBBxhh")
        base_field = 0x34 if enum in COUNTED_ENUMS else 0x30
        struct.pack_into("<BBBxhh", blob, index * struct.calcsize("<BBBxhh"),
                         ord(prefix), enum, base_field,
                         labels[effect] - entry, labels[f"attack_{attack}"] - entry)
    if SELECTOR_DATA + len(blob) > SELECTOR_LIMIT:
        raise ValueError("Status selector data exceeds its reserved section space")
    return bytes(blob), labels


def data_patches():
    blob = selector_layout()[0]
    return SELECTOR_DATA, b"\xcc" * len(blob), blob


def patches():
    code = bytearray()
    segment = STUB
    labels = {}
    relocations = []
    _, selector_labels = selector_layout()
    labels["POISON"] = selector_labels["POISON"]
    labels["POISON_P019"] = selector_labels["POISON_P019"]
    labels["selectors"] = SELECTOR_DATA

    def emit(text):
        code.extend(bytes.fromhex(text))

    def relative(opcode, target, size=4):
        emit(opcode)
        relocations.append((code, segment, len(code), target, size))
        code.extend(b"\0" * size)

    def mark(label):
        labels[label] = segment + len(code)

    # AddBuffDebuffToUnit's typed callback receives two NUL-terminated strings.
    # A stock parameter must reach the stock callback with RCX and RDX intact.
    emit("48 85 d2")
    relative("74", "stock", 1)
    emit("80 3a 40")                         # '@'
    relative("75", "stock", 1)
    relative("4c 8d 15", "selectors")
    emit("0f b6 42 01")                     # eax = selector
    emit("41 b8")
    code.extend(struct.pack("<I", len(ORIGINS)))
    mark("find_selector")
    emit("41 3a 02")                        # al against entry's selector
    relative("74", "selected", 1)
    emit("49 83 c2 08 41 ff c8")             # advance the entry, decrement the count
    relative("75", "find_selector", 1)
    mark("stock")
    relative("e9", STOCK_ADD)
    mark("reject")
    emit("c3")                               # recognized but unsupported request
    mark("selected")
    emit("45 0f b6 42 01")                  # r8d = entry's native effect enum
    emit("45 0f b6 5a 02")                  # r11d = native base value field offset
    emit("49 0f bf 42 04 4c 01 d0")          # rax = effect row name
    emit("4d 0f bf 4a 06 4d 01 ca")          # r10 = attack name
    emit("44 0f b6 4a 02 41 83 e9 30")
    emit("41 83 f9 09")
    relative("77", "reject", 1)
    emit("80 7a 03 3a")
    relative("74", "single_digit", 1)
    # COVER is a permanent link while its paired COVER_MASTER counts down.
    emit(f"41 83 f8 {COVER:02x}")
    relative("75", "reject", 1)
    emit("45 85 c9")
    relative("74", "reject", 1)
    emit("80 7a 03 30")
    relative("72", "reject", 1)
    emit("80 7a 03 39")
    relative("77", "reject", 1)
    emit("80 7a 04 3a")
    relative("75", "reject", 1)
    emit("45 6b c9 0a 44 02 4a 03 41 80 e9 30 48 ff c2")
    relative("eb", "request", 1)
    mark("single_digit")
    emit("45 85 c9")
    relative("74", "request", 1)
    emit(f"41 83 f8 {COVER_MASTER:02x}")
    relative("75", "request", 1)
    emit("41 83 f9 02")
    relative("77", "reject", 1)
    mark("request")

    # Frame +0x20..0x30 is the outgoing stack-argument area. Keep the two
    # borrowed shared-reference pairs in their stock actor fields and pass
    # their addresses only within the synchronous Lua call.
    # +0x30 holds the request flag until APPLY_EFFECT reuses it for argument 7.
    # Keep the flag outside the complete attack FName at +0x58..+0x5f.
    emit("48 81 ec b8 00 00 00 44 89 44 24 38 44 89 4c 24 3c")
    emit("48 c7 44 24 78 00 00 00 00")       # temporary Cover controller, if prepared
    emit("44 89 5c 24 34 48 89 44 24 50")    # base value field and effect row
    emit("4c 89 54 24 70")                  # attack name
    emit("48 83 c2 04 48 89 54 24 40")      # source name
    relative("e8", duration.FIND_ACTOR)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("48 05 b8 06 00 00 48 8b 08 48 85 c9")
    relative("0f 84", "done")
    emit("48 89 44 24 48 83 7c 24 3c 00")   # target pair, desired turns
    relative("0f 84", "remove")
    emit(f"83 7c 24 38 {COVER_MASTER:02x}")
    relative("0f 84", "update_master")

    emit("48 8b 4c 24 40")                 # source name
    emit("83 7c 24 38 02")
    relative("75", "effect_row", 1)
    emit("80 39 2b")                        # '+' selects the Medina poison row
    relative("75", "normal_row", 1)
    relative("48 8d 05", "POISON_P019")
    relative("eb", "skip_row_selector", 1)
    mark("normal_row")
    emit("80 39 2d")                        # '-' selects the ordinary poison row
    relative("75", "effect_row", 1)
    relative("48 8d 05", "POISON")
    mark("skip_row_selector")
    emit("48 ff c1 48 89 44 24 50")
    mark("effect_row")
    emit("80 39 21 0f 94 44 24 30")        # '!' requests the stock empty attack FName
    emit("0f b6 54 24 30 48 01 d1")         # skip the marker before resolving the source
    emit("80 39 00")
    relative("74", "empty_source", 1)
    relative("e8", duration.FIND_ACTOR)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("48 05 b8 06 00 00 48 83 38 00")
    relative("0f 84", "done")
    relative("eb", "save_source", 1)
    mark("empty_source")
    emit("31 c0 48 89 44 24 60 48 89 44 24 68 48 8d 44 24 60")
    mark("save_source")
    emit("48 89 44 24 40")                  # source pair
    emit("48 8b 54 24 50 48 8d 4c 24 50 41 b8 01 00 00 00")
    relative("e8", TO_FNAME)
    emit("48 8d 4c 24 50 ba 01 00 00 00")
    relative("e8", FIND_EFFECT_ROW)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("8b 4c 24 38 38 48 20")             # verify the resolved row's status enum
    relative("0f 85", "done")
    emit("48 89 44 24 50 80 7c 24 30 00")
    relative("75", "empty_attack", 1)
    emit("48 8b 54 24 70")
    emit("48 8d 4c 24 58 41 b8 01 00 00 00")
    relative("e8", TO_FNAME)
    emit("48 83 7c 24 58 00")
    relative("0f 84", "done")
    relative("eb", "prepare", 1)
    mark("empty_attack")
    emit("48 c7 44 24 58 00 00 00 00")

    mark("prepare")
    emit(f"83 7c 24 38 {COVER:02x}")
    relative("0f 84", "prepare_cover")

    # Remove first so replacement has the requested source, origin and turns
    # without the native same-status refresh rules. Zero is removal only.
    mark("remove")
    emit("4c 8b 44 24 48 49 8b 08 48 81 c1 80 01 00 00 8b 54 24 38")
    relative("e8", REMOVE_EFFECT)
    emit("8b 44 24 3c 85 c0")
    relative("0f 84", "done")
    # Move the original pair aside without dropping its reference. The
    # temporary pair is owned by this callback for the synchronous write.
    emit("48 8b 4c 24 78 48 85 c9")
    relative("74", "apply", 1)
    emit("0f 10 81 10 01 00 00 0f 11 84 24 90 00 00 00")
    emit("0f 10 84 24 80 00 00 00 0f 11 81 10 01 00 00")
    mark("apply")
    emit("8b 44 24 3c")
    emit("48 8b 4c 24 50 8b 54 24 34 2b 04 11")  # subtract base turns or uses
    emit("89 44 24 28")                     # native argument is additive
    emit("c7 44 24 20 00 00 00 00 48 8d 44 24 58 48 89 44 24 30")
    emit("4c 8b 4c 24 50 4c 8b 44 24 48 48 8b 54 24 40")
    emit("49 8b 08 48 81 c1 80 01 00 00")   # target status manager
    relative("e8", APPLY_EFFECT)
    emit("48 8b 4c 24 78 48 85 c9")
    relative("74", "done", 1)
    emit("0f 10 84 24 90 00 00 00 0f 11 81 10 01 00 00")
    mark("release_attack")
    emit("48 8b 8c 24 88 00 00 00")
    relative("e8", "release_shared")
    mark("done")
    emit("48 81 c4 b8 00 00 00 c3")

    main_code = code
    code = bytearray()
    segment = CONTEXT_STUB

    mark("prepare_cover")
    emit("48 83 7c 24 58 00")
    relative("74", "cover_rejected", 1)
    emit("48 8b 44 24 40 48 8b 08 48 85 c9")
    relative("74", "cover_rejected", 1)
    emit("48 8b 44 24 48 48 3b 08")
    relative("74", "cover_rejected", 1)
    emit("48 8d 54 24 58")
    relative("e8", FIND_ABILITY_INDEX)
    emit("85 c0")
    relative("78", "cover_rejected", 1)
    relative("e8", GET_BATTLE_CONTROLLER)
    emit("48 85 c0")
    relative("75", "controller_found", 1)
    mark("cover_rejected")
    relative("e9", "done")
    mark("controller_found")
    emit("48 89 44 24 78 48 8d 8c 24 80 00 00 00 48 8b 54 24 40")
    emit("41 b8 01 00 00 00 4c 8d 4c 24 58")
    relative("e8", CREATE_ABILITY_ATTACK)
    emit("48 8b 8c 24 80 00 00 00 48 85 c9")
    relative("0f 84", "release_attack")
    emit("48 83 bc 24 88 00 00 00 00")
    relative("0f 84", "release_attack")
    # An owned ability returns its original parameter pair at vtable +0x120.
    emit("48 8b 01 48 8d 94 24 a0 00 00 00 ff 90 20 01 00 00")
    emit("48 8b 00 48 85 c0")
    relative("74", "release_params", 1)
    emit("48 8b 40 20 48 85 c0")
    relative("74", "release_params", 1)
    emit("48 8b 40 18 48 85 c0")
    relative("74", "release_params", 1)
    emit("48 8b 4c 24 58 48 39 08 0f 94 c0")
    relative("eb", "release_params_result", 1)
    mark("release_params")
    emit("31 c0")
    mark("release_params_result")
    emit("88 44 24 30 48 8b 8c 24 a8 00 00 00")
    relative("e8", "release_shared")
    emit("80 7c 24 30 00")
    relative("0f 84", "release_attack")
    relative("e9", "remove")

    # Update only a live master slot whose source is the requested protected unit.
    # Use the same slot lookup and +0x40 duration field as the exact read bridge.
    mark("update_master")
    emit("48 8b 4c 24 40")
    relative("e8", duration.FIND_ACTOR)
    emit("48 85 c0")
    relative("0f 84", "done")
    emit("48 8b 80 b8 06 00 00 48 85 c0")
    relative("0f 84", "done")
    emit("48 89 44 24 40 48 8b 44 24 48 48 8b 00 48 05 80 01 00 00")
    emit("48 89 44 24 50 44 8b 40 30 44 3b 40 5c")
    relative("0f 84", "done")
    emit("44 8b 48 70 45 85 c9")
    relative("0f 8e", "done")
    emit(f"41 ff c9 41 83 e1 {COVER_MASTER:02x}")
    emit("48 8d 50 60 48 8b 4a 08 48 85 c9 48 0f 44 ca")
    emit("42 8b 14 89 4c 8b 58 28 4d 85 db")
    relative("74", "master_rejected", 1)
    emit("45 89 c1")
    mark("find_master")
    emit("44 39 c2")
    relative("73", "master_rejected", 1)
    emit("41 ff c9")
    relative("78", "master_rejected", 1)
    emit("48 63 ca 48 c1 e1 06 4c 01 d9")
    emit(f"80 39 {COVER_MASTER:02x}")
    relative("74", "found_master", 1)
    emit("8b 51 38")
    relative("eb", "find_master", 1)
    mark("found_master")
    emit("48 8b 49 18 48 85 c9")
    relative("74", "master_rejected", 1)
    emit("48 89 4c 24 78 48 8b 4c 24 50 48 8d 54 24 60")
    emit(f"41 b8 {COVER_MASTER:02x} 00 00 00")
    relative("e8", duration.PIN_SOURCE)
    emit("48 8b 00 48 3b 44 24 40 0f 94 44 24 30")
    emit("48 8b 4c 24 68")
    relative("e8", "release_shared")
    emit("80 7c 24 30 00")
    relative("74", "master_rejected", 1)
    emit("48 8b 4c 24 78 8b 44 24 3c 89 41 40")
    mark("master_rejected")
    relative("e9", "done")

    mark("release_shared")
    emit("48 85 c9")
    relative("74", "release_return", 1)
    emit("83 69 08 01")
    relative("75", "release_return", 1)
    emit("48 83 ec 28 48 89 4c 24 20 48 8b 01 ff 10")
    emit("48 8b 4c 24 20 83 69 0c 01")
    relative("75", "release_frame", 1)
    emit("48 8b 01 ba 01 00 00 00 ff 50 08")
    mark("release_frame")
    emit("48 83 c4 28")
    mark("release_return")
    emit("c3")

    for chunk, address, offset, target, size in relocations:
        target = labels[target] if isinstance(target, str) else target
        struct.pack_into("<b" if size == 1 else "<i", chunk, offset, target - (address + offset + size))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    if STUB + len(main_code) > duration.ATTACK_STUB:
        raise ValueError("Status writer exceeds its reserved executable space")
    if CONTEXT_STUB + len(code) > CONTEXT_LIMIT:
        raise ValueError("Status context writer exceeds its reserved section space")
    return (
        (BINDING, callback(STOCK_ADD), callback(STUB)),
        (STUB, b"\xcc" * len(main_code), bytes(main_code)),
        (CONTEXT_STUB, b"\xcc" * len(code), bytes(code)),
    )


def verify_base(executable, data, terrain_bridge, overheal_bridge, buff_read):
    if terrain.isolated_path(executable) != "title-pvp-peer":
        raise ValueError("The status write bridge requires the isolated guest lab executable")
    if buff_read:
        terrain.apply_patches(data, buff.patches(write=True, status_bridge=True), reverse=True)
    terrain.apply_patches(data, duration.patches(), reverse=True)
    duration.verify_base(executable, data, False, terrain_bridge, overheal_bridge)


def patch_lab_copy(executable: Path, *, terrain_bridge=False, overheal_bridge=False, buff_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    verify_base(executable, data[:], terrain_bridge, overheal_bridge, buff_read)
    inventory.ensure_combined_code(data)
    terrain.apply_patches(data, (*patches(), data_patches()))
    with tempfile.NamedTemporaryFile(dir=executable.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(executable)
    finally:
        temporary.unlink(missing_ok=True)


def verify_status_write_bridge(executable: Path, *, terrain_bridge=False, overheal_bridge=False, buff_read=False):
    terrain.isolated_path(executable)
    data = bytearray(executable.read_bytes())
    terrain.apply_patches(data, (*patches(), data_patches()), reverse=True)
    inventory.remove_combined_code(data)
    verify_base(executable, data, terrain_bridge, overheal_bridge, buff_read)
