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
SELECTOR_LIMIT = SELECTOR_DATA + 0x800
STOCK_ADD = 0xED40B0
TO_FNAME = 0x137A580
FIND_EFFECT_ROW = 0xC9F9B0
REMOVE_EFFECT = 0xDD4790
APPLY_EFFECT = 0xDD10D0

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
    ("Q", 6, "ANGRY", ""),
    ("g", 31, "TEMPTATION", ""),
    ("c", 31, "TEMPTATION_1T", ""),
    ("q", 6, "ANGRY_1T", ""),
    ("i", 12, "INVINCIBLE_TURN_1", ""),
    ("e", 36, "COVER", ""),
    ("h", 44, "COVER_MASTER", ""),
    ("o", 35, "CHANGE_AROUND_UNIT_PARAM", ""),
    ("s", 41, "STOP", ""),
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
        relocations.append((len(code), target, size))
        code.extend(b"\0" * size)

    def mark(label):
        labels[label] = STUB + len(code)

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
    mark("selected")
    emit("45 0f b6 42 01")                  # r8d = entry's native effect enum
    emit("45 0f b6 5a 02")                  # r11d = native base value field offset
    emit("49 0f bf 42 04 4c 01 d0")          # rax = effect row name
    emit("4d 0f bf 4a 06 4d 01 ca")          # r10 = attack name
    emit("44 0f b6 4a 02 41 83 e9 30")      # remaining turns '0'..'9'
    emit("41 83 f9 09")
    relative("77", "stock", 1)
    emit("80 7a 03 3a")                     # ':'
    relative("75", "stock", 1)

    # Frame +0x20..0x30 is the outgoing stack-argument area. Keep the two
    # borrowed shared-reference pairs in their stock actor fields and pass
    # their addresses only within the synchronous Lua call.
    emit("48 83 ec 78 44 89 44 24 38 44 89 4c 24 3c")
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
    emit("80 39 21 0f 94 44 24 5f")        # '!' requests the stock empty attack FName
    emit("0f b6 54 24 5f 48 01 d1")         # skip the marker before resolving the source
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
    emit("48 89 44 24 50 80 7c 24 5f 00")
    relative("75", "empty_attack", 1)
    emit("48 8b 54 24 70")
    emit("48 8d 4c 24 58 41 b8 01 00 00 00")
    relative("e8", TO_FNAME)
    emit("48 83 7c 24 58 00")
    relative("74", "done", 1)
    relative("eb", "remove", 1)
    mark("empty_attack")
    emit("48 c7 44 24 58 00 00 00 00")

    # Remove first so replacement has the requested source, origin and turns
    # without the native same-status refresh rules. Zero is removal only.
    mark("remove")
    emit("4c 8b 44 24 48 49 8b 08 48 81 c1 80 01 00 00 8b 54 24 38")
    relative("e8", REMOVE_EFFECT)
    emit("8b 44 24 3c 85 c0")
    relative("74", "done", 1)
    emit("48 8b 4c 24 50 8b 54 24 34 2b 04 11")  # subtract base turns or uses
    emit("89 44 24 28")                     # native argument is additive
    emit("c7 44 24 20 00 00 00 00 48 8d 44 24 58 48 89 44 24 30")
    emit("4c 8b 4c 24 50 4c 8b 44 24 48 48 8b 54 24 40")
    emit("49 8b 08 48 81 c1 80 01 00 00")   # target status manager
    relative("e8", APPLY_EFFECT)
    mark("done")
    emit("48 83 c4 78 c3")

    for offset, target, size in relocations:
        target = labels[target] if isinstance(target, str) else target
        struct.pack_into("<b" if size == 1 else "<i", code, offset, target - (STUB + offset + size))

    def callback(target):
        return b"\x48\x8d\x05" + struct.pack("<i", target - (BINDING + 7))

    if STUB + len(code) > duration.ATTACK_STUB:
        raise ValueError("Status writer exceeds its reserved executable space")
    return (
        (BINDING, callback(STOCK_ADD), callback(STUB)),
        (STUB, b"\xcc" * len(code), bytes(code)),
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
