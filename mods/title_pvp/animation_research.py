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


def float_curve_keys(data):
    # Cooked FMovieSceneFloatChannel stores separate time and value arrays.
    # Each value begins with the float followed by tangent and interpolation data.
    time_size, count = struct.unpack_from("<ii", data, 2)
    if time_size != 4 or not 0 <= count <= (len(data) - 18) // 4:
        raise ValueError("Unexpected float channel time array")
    values = 10 + count * time_size
    value_size, value_count = struct.unpack_from("<ii", data, values)
    start = values + 8
    if value_size != 28 or value_count != count or start + count * value_size > len(data):
        raise ValueError("Unexpected float channel value array")
    ticks = struct.unpack_from(f"<{count}i", data, 10)
    return [(tick, struct.unpack_from("<f", data, start + i * value_size)[0])
            for i, tick in enumerate(ticks)]


def discrete_curve(names, data, kind):
    props = SequenceTags(names, data).props()
    result = {"keys": []}
    if "Times" in props or "Values" in props:
        ticks_raw = property_bytes(data, props["Times"])
        values = dtparse.R(property_bytes(data, props["Values"]))
        count, = struct.unpack_from("<i", ticks_raw)
        if count < 0 or len(ticks_raw) != 53 + count * 4 or values.i32() != count:
            raise ValueError("Unexpected discrete channel key arrays")
        ticks = struct.unpack_from(f"<{count}i", ticks_raw, 53)
        read_value = values.fstr if kind == "String" else values.u8
        result["keys"] = [(tick, read_value()) for tick in ticks]
        if values.p != len(values.b):
            raise ValueError("Unexpected discrete channel value size")
    if props.get("bHasDefaultValue", {}).get("v"):
        result["default"] = props.get("DefaultValue", {}).get("v", "" if kind == "String" else 0)
    return result


PROPERTY_TRACKS = {f"MovieScene{kind}Track": kind for kind in ("Float", "String", "Byte")}


def property_track(names, body, exports, export_data, kind):
    props = SequenceTags(names, body).props()
    binding = SequenceTags(names, property_bytes(body, props["PropertyBinding"])).props()
    path = binding["PropertyPath"]["v"]
    if not path:
        raise ValueError("Missing property track binding")
    if "Sections" not in props:
        return {"kind": kind, "property": path, "sections": []}
    sections = property_bytes(body, props["Sections"])
    count, = struct.unpack_from("<i", sections)
    if count < 0 or len(sections) != 4 + count * 4:
        raise ValueError("Unexpected property track section array")
    curves = []
    for (reference,) in struct.iter_unpack("<i", sections[4:]):
        if not 0 < reference <= len(exports):
            raise ValueError("Unexpected property section reference")
        entry = exports[reference - 1]
        if not entry["name"].startswith(f"MovieScene{kind}Section"):
            raise ValueError("Unexpected property section type")
        section = export_data(entry)
        curve = SequenceTags(names, section).props()[kind + "Curve"]
        curve_data = property_bytes(section, curve)
        channel = {"keys": float_curve_keys(curve_data)} if kind == "Float" else discrete_curve(names, curve_data, kind)
        curves.append(channel)
    return {"kind": kind, "property": path, "sections": curves}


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


def sequence_track(pak, path, *, include_properties=False):
    base = "TRIANGLE_STRATEGY/Content/" + path.removeprefix("/Game/")
    names, imports, exports, header_size = dtparse.read_exports(pak.read(base + ".uasset"))
    data = pak.read(base + ".uexp")

    def export_data(entry):
        start = entry["off"] - header_size
        return data[start:start + entry["size"]]

    scene, = (entry for entry in exports if entry["name"] == "MovieScene_0")
    rate = SequenceTags(names, export_data(scene)).props()["TickResolution"]["v"]
    events, clips, unreadable = set(), [], 0
    properties, unreadable_properties = [], 0
    for entry in exports:
        name = entry["name"]
        kind = PROPERTY_TRACKS.get(name.rsplit("_", 1)[0]) if include_properties else None
        if kind:
            try:
                properties.append(property_track(names, export_data(entry), exports, export_data, kind))
            except (IndexError, KeyError, ValueError, struct.error):
                unreadable_properties += 1
            continue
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
    result = {"rate": [rate["Numerator"], rate.get("Denominator", 1)], "events": sorted(events),
              "clips": sorted(clips), "unreadable_sections": unreadable}
    if include_properties:
        result.update(property_tracks=properties, unreadable_property_tracks=unreadable_properties)
    return result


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


def single_defender_effect(track):
    if track["unreadable_sections"] or track["unreadable_property_tracks"]:
        return None
    triggers = [tick for tick, event in track["events"] if event == "EventEffect"]
    if len(triggers) != 1:
        return None
    tick, = triggers
    bindings = track["property_tracks"]
    targets = [target for binding in bindings if binding["property"] == "targetType"
               for section in binding["sections"] for time, target in section["keys"] if time == tick]
    effects = [effect for binding in bindings if binding["property"] == "effectNameStr"
               for section in binding["sections"] for time, effect in section["keys"] if time == tick]
    # Stock EBattleSequenceTargetType::DEFENDER. Ambiguous tracks need their object binding.
    if targets == [1] and len(effects) == 1:
        return effects[0]
    return None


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
    include_properties = out is not None
    tracks = {sequence: sequence_track(pak, sequence, include_properties=include_properties)
              for sequence in dict.fromkeys(sequences)}
    for subsection in dict.fromkeys(clip[2] for track in tracks.values() for clip in track["clips"]):
        if subsection not in tracks:
            tracks[subsection] = sequence_track(pak, subsection, include_properties=include_properties)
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
