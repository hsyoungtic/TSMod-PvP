"""Export original presentation metadata for the isolated animation build."""
import json
import struct

import dtparse


class SequenceTags(dtparse.Parser):
    def value(self, prop_type, size, extra):
        if prop_type == "ArrayProperty" or (
                prop_type == "StructProperty" and extra["struct"] != "FrameRate"):
            return None
        return super().value(prop_type, size, extra)


def property_bytes(data, prop):
    return data[prop["off"]:prop["off"] + prop["size"]]


def event_endpoints(names, data, imports, exports, export_data):
    props = SequenceTags(names, data).props()
    ticks_raw = property_bytes(data, props["KeyTimes"])
    keys_raw = property_bytes(data, props["KeyValues"])
    count, = struct.unpack_from("<i", ticks_raw)
    if count < 0 or len(ticks_raw) != 53 + 4 * count or struct.unpack_from("<i", keys_raw)[0] != count:
        raise ValueError("Unexpected event channel key lists")
    signature = struct.pack("<iiiiiiB", names.index("Function"), 0, names.index("ObjectProperty"), 0, 4, 0, 0)
    references, offset = [], 0
    while (offset := keys_raw.find(signature, offset)) >= 0:
        offset += len(signature)
        reference, = struct.unpack_from("<i", keys_raw, offset)
        if not 0 < reference <= len(exports):
            raise ValueError("Unexpected event function export reference")
        references.append(exports[reference - 1])
    ticks = struct.unpack_from(f"<{count}i", ticks_raw, 53)
    for tick, function in zip(ticks, references, strict=True):
        if not function["name"].startswith("SequenceEvent__ENTRYPOINT"):
            raise ValueError("Unexpected sequence event function")
        body = export_data(function)
        native_class, = struct.unpack_from("<i", body, 71)
        if -len(imports) <= native_class < 0:
            _, kind, _, name = imports[-native_class - 1]
            if kind == "Class" and name.startswith("Event"):
                yield tick, name


def sequence_track(pak, path):
    base = "TRIANGLE_STRATEGY/Content/" + path.removeprefix("/Game/")
    names, imports, exports, header_size = dtparse.read_exports(pak.read(base + ".uasset"))
    data = pak.read(base + ".uexp")

    def export_data(entry):
        start = entry["off"] - header_size
        return data[start:start + entry["size"]]

    scene, = (entry for entry in exports if entry["name"] == "MovieScene_0")
    rate = SequenceTags(names, export_data(scene)).props()["TickResolution"]["v"]
    events, clips, unreadable = set(), [], 0
    for entry in exports:
        name = entry["name"]
        if not name.startswith(("MovieSceneEventTriggerSection", "MovieSceneSubSection")):
            continue
        body = export_data(entry)
        try:
            props = SequenceTags(names, body).props()
            if name.startswith("MovieSceneEventTriggerSection"):
                endpoints = list(event_endpoints(names, property_bytes(body, props["EventChannel"]),
                                                 imports, exports, export_data))
                events.update(endpoints)
            else:
                reference, = struct.unpack("<i", property_bytes(body, props["SubSequence"]))
                lower, start, upper, stop = struct.unpack("<BiBi", property_bytes(body, props["SectionRange"]))
                if (-len(imports) <= reference < 0 and lower == 1 and upper == 0
                        and "Parameters" not in props):
                    _, kind, outer, _ = imports[-reference - 1]
                    if kind == "LevelSequence" and -len(imports) <= outer < 0:
                        clips.append((start, stop, imports[-outer - 1][3]))
        except (IndexError, KeyError, ValueError, struct.error):
            unreadable += 1
    return {"rate": [rate["Numerator"], rate.get("Denominator", 1)], "events": sorted(events),
            "clips": sorted(clips), "unreadable_sections": unreadable}


def original_sequences(pak):
    base = "TRIANGLE_STRATEGY/Content/Newera/SequenceCamera/SequenceCameraSubLevel"
    names, imports, exports, header_size = dtparse.read_exports(pak.read(base + ".umap"))
    manager, = (entry for entry in exports if entry["cls"] < 0
                and imports[-entry["cls"] - 1][3] == "SequenceBattleCameraManager")
    data = pak.read(base + ".uexp")
    start = manager["off"] - header_size
    data = data[start:start + manager["size"]]
    sequences = dtparse.Parser(names, data).props()["levelSequences"]
    start = sequences["off"]
    count, = struct.unpack_from("<i", data, start)
    if sequences["t"] != "ArrayProperty" or sequences["size"] != 4 + 12 * count:
        raise ValueError("Unexpected original battle sequence array")
    paths = []
    for index, suffix, subpath in struct.iter_unpack("<iii", data[start + 4:start + sequences["size"]]):
        if not 0 <= index < len(names) or suffix or subpath:
            raise ValueError("Unexpected battle sequence object path")
        path = names[index].partition(".")[0]
        if not path.startswith("/Game/") or "TRIANGLE_STRATEGY/Content/" + path[6:] + ".uasset" not in pak.files:
            raise ValueError(f"Unknown battle sequence asset: {path}")
        paths.append(path)
    return paths


def export_attack_catalog(out, attack_rows, animation_rows, rules, pak):
    fields = ("FlipbookId", "eBattleSequence", "eBattleSequence2", "eSeqSelectType",
              "bOrderSequence", "fAnimDelayTime", "ProjectileAssetId", "LaunchSpeedForLinearProjectile",
              "HitEffect", "HitEffectSocket", "HitSE", "HitSEToLand")
    attacks = {}
    for key, row in attack_rows.items():
        attack = {field: row[field]["v"] for field in fields}
        attack["hasAnimationAsset"] = attack["FlipbookId"] in animation_rows
        attacks[key] = attack

    def immediate(moves):
        return {key: move["parameter"] for key, move in moves.items() if not move.get("delayed")}

    fighters = {key: immediate(unit["combat"]["native_moves"] | unit["combat"].get("item_moves", {}))
                for key, unit in rules["units"].items()}
    copies = immediate(rules["copy_catalog"])
    references = set(copies.values())
    for commands in fighters.values():
        references.update(commands.values())
    if missing := references - attacks.keys():
        raise ValueError(f"Unknown animation research attack rows: {', '.join(sorted(missing))}")
    sequences = original_sequences(pak)
    tracks = {sequence: sequence_track(pak, sequence) for sequence in dict.fromkeys(sequences)}
    for subsection in dict.fromkeys(clip[2] for track in tracks.values() for clip in track["clips"]):
        if subsection not in tracks:
            tracks[subsection] = sequence_track(pak, subsection)
    if out is not None:
        path = out / "animation_catalog.json"
        path.write_text(json.dumps({"fighters": fighters, "copies": copies, "attacks": attacks,
                                   "sequences": sequences, "tracks": tracks},
                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return attacks, sequences, tracks


def projectile_catalog(attacks, sequences, tracks):
    assets = {key: {"asset": attack["ProjectileAssetId"],
                    "speed": attack["LaunchSpeedForLinearProjectile"]}
              for key, attack in attacks.items() if attack["ProjectileAssetId"] not in ("None", "")}
    variants = {}
    for index, sequence in enumerate(sequences):
        track = tracks[sequence]
        launches = [tick for tick, event in track["events"] if event == "EventLaunchProjectile"]
        if len(launches) != 1:
            continue
        start = launches[0]
        impacts = [tick for tick, event in track["events"] if tick > start and event == "EventEffect"]
        rate = track["rate"][0] / track["rate"][1]
        variants[index] = {"cueDelay": (min(impacts) - start) / rate if impacts else 0}
    return assets, variants
