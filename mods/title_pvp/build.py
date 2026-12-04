"""Build the title-menu PvP prototype against the installed game."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

MOD = Path(__file__).resolve().parent
ROOT = MOD.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_mod
import dtparse
import tspak
import wbmap
from animation_research import export_attack_catalog, projectile_catalog, single_defender_effect
from buff_schema import BUFF_IDS
from match_rules import MAX_TEAM_UNITS, validate_match
from original_combat import combat_catalog

PREFIX = "Newera_Handling/"
MIRROR_PARAM_PREFIX = "BATTLE_UNITPARAM_PVP_MIRROR_"


def progression_param(unit, rank):
    return f"BATTLE_UNITPARAM_PVP_ROSTER_{unit['template']}_{rank.upper()}"


def write_steam_launchers(out):
    template = (MOD / "steam_launch.cmd.in").read_text(encoding="ascii")
    for role, name in (("SteamHost", "SteamHost"), ("SteamGuest", "SteamGuest"),
                       ("SteamLobby", "SteamLobby"), ("LocalTest", "本地测试")):
        (out / f"{name}.cmd").write_text(template.replace("@ROLE@", role), encoding="ascii", newline="\r\n")


def battle_target(level):
    chapter = level.split("_battle_", 1)[0]
    return f"Scenario/Story/{chapter}/{level}"


def data_table(pak, name):
    base = f"TRIANGLE_STRATEGY/Content/Newera/Data/DataTables/{name}"
    return dtparse.parse_bytes(pak.read(base + ".uasset"), pak.read(base + ".uexp"))[1]

def visual_cue(effect, sound, land_sound=""):
    return {key: value for key, value in (("effect", effect), ("sound", sound), ("landSound", land_sound))
            if value and value != "None" and re.fullmatch(r"[A-Za-z0-9_]+", value)}


def weapon_upgrades(weapons, trees, initial):
    nodes, special = [], None
    weapon_id = initial
    seen = set()
    while weapon_id and weapon_id != "None":
        if weapon_id in seen:
            raise ValueError(f"Weapon rank cycle at {weapon_id}")
        seen.add(weapon_id)
        weapon = weapons[weapon_id]
        tree = trees[weapon["WeaponAbilityTree"]["v"]]
        if weapon["Ability"]["v"] != "None":
            special = weapon["Ability"]["v"]
        for slot in range(1, 6):
            if slot in (2, 4) and tree[f"bExclusive{slot - 1}_{slot}"]["v"]:
                continue
            ability = tree[f"AbilityId{slot}"]["v"]
            if ability != "None" and ability != special and ability not in nodes:
                nodes.append(ability)
        weapon_id = weapon["RankUpWeapon"]["v"]
    if not special:
        raise ValueError(f"No weapon skill for {initial}")
    return nodes, special


def prepare_maps(pak, rules):
    rules["maps"] = {}
    rules["battlefield"] = {}
    rules["legacy_battlefield"] = {}
    for name, arena in rules["arenas"].items():
        level = arena["level"]
        chapter = level.split("_battle_", 1)[0]
        level_path = f"TRIANGLE_STRATEGY/Content/Newera/Map/Story/{chapter}/{level}.umap"
        names, _ = dtparse.read_summary(pak.read(level_path))
        stock_grids = {path for name_ref in names if name_ref.startswith("/Game/Newera/Map/")
                       if (path := name_ref.partition(".")[0]).endswith("_WB")}
        stock_grids.discard("/Game/Newera/Map/Common/X/X_StandBy_WB")
        asset = f"/Game/Newera/Map/Common/{arena['asset']}"
        if stock_grids != {asset}:
            raise ValueError(f"{name}: expected the battle to reference {asset}, found {sorted(stock_grids)}")
        prefix = "TRIANGLE_STRATEGY/Content" + asset.removeprefix("/Game")
        try:
            cells = wbmap.load_bytes(pak.read(prefix + ".umap"), pak.read(prefix + ".uexp"), strict=True)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        if not cells or any(not (0 <= x <= 255 and 0 <= y <= 255) for x, y in cells):
            raise ValueError(f"{name}: empty WhiteBox grid or coordinates outside the terrain bridge range")
        rules["battlefield"][name] = {f"{x}:{y}": height for (x, y), (_, height) in cells.items()}
        deployable = {f"{x}:{y}": height for (x, y), (terrain, height) in cells.items()
                      if terrain in arena["terrain"]}
        rules["legacy_battlefield"][name] = deployable
        zones = []
        for bounds, starts in zip(arena["zones"], arena["positions"], strict=True):
            x0, y0, x1, y1 = bounds
            valid = [f"{x}:{y}" for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
                     if f"{x}:{y}" in deployable]
            if not starts or len(set(map(tuple, starts))) != len(starts):
                raise ValueError(f"Invalid number of starting cells for {name}")
            if not all(f"{x}:{y}" in valid for x, y in starts):
                raise ValueError(f"Invalid default deployment for {name}")
            zones.append(valid)
        if set(zones[0]) & set(zones[1]):
            raise ValueError(f"Overlapping deployment zones for {name}")
        rules["maps"][name] = zones


def prepare_rules(rules):
    pak = tspak.Pak(build_mod.GAME_PAK)
    try:
        masters = data_table(pak, "GOP_Unit_Master")
        params = data_table(pak, "GOP_Battle_UnitParam")
        weapons = data_table(pak, "GOP_Battle_Weapon")
        trees = data_table(pak, "GOP_Battle_WeaponAbilityTree")
        names = data_table(pak, "Text/cn/GOP_Text_Common")
        for unit in rules["units"].values():
            unit.setdefault("master", "UNIT_MASTER_CH_" + unit["template"])
            unit.setdefault("param", "BATTLE_UNITPARAM_CH_" + unit["template"])
            master = masters[unit["master"]]
            if unit["param"] not in params:
                raise ValueError(f"Unknown unit parameter {unit['param']}")
            if unit["kind"] == "hero":
                initial = params[unit["param"]]["EquippedWeapon"]["v"]
                unit["weapon_abilities"], unit["weapon_skill"] = weapon_upgrades(weapons, trees, initial)
            if "name" not in unit:
                unit["name"] = names[master["CharacterName"]["v"]]["Text"]["v"]
            for field, default in rules["defaults"].items():
                unit.setdefault(field, default)
            if not 1 <= unit["level"] <= 50 or not 1 <= unit["weapon_rank"] <= 3:
                raise ValueError(f"Invalid progression for {unit['name']}")

        jobs = data_table(pak, "GOP_Battle_Job")
        for unit in rules["units"].values():
            hero = unit["kind"] == "hero"
            unit["job_rank"] = "high" if hero else "base"
            unit["progression"] = {rank: {"param": progression_param(unit, rank)}
                                   for rank in (("base", "middle", "high") if hero else ("base",))}
        combat_catalog(rules, (
            jobs, weapons,
            data_table(pak, "GOP_Battle_UnitGrowth"), data_table(pak, "GOP_Battle_Ability"),
            data_table(pak, "GOP_Battle_AttackParam"), params, data_table(pak, "GOP_Battle_CorrectParam"),
        ), (data_table(pak, "GOP_Battle_BuffEffectAtk"), data_table(pak, "GOP_Battle_BuffEffect")),
            item_rows=data_table(pak, "GOP_Item_Battle"))
        status_visuals = {}
        for key, row in data_table(pak, "GOP_Battle_StatusEffect").items():
            cue = visual_cue(row["EffectID"]["v"], row["SEID"]["v"])
            if cue:
                status_visuals[key.removeprefix("BATTLE_STATUSEFFECT_")] = cue
        prepare_maps(pak, rules)
    finally:
        pak.f.close()
    return status_visuals


def roster_parameter_edit(params, jobs, weapons, growth, unit):
    base = params[unit["param"]]
    job = base["UnitClass"]["v"]
    weapon = base["EquippedWeapon"]["v"]
    if unit["kind"] == "hero":
        for _ in range(2):
            weapon = weapons[weapon]["RankUpWeapon"]["v"]
        if weapons[weapon]["Ability"]["v"] != unit["weapon_skill"]:
            raise ValueError("Unexpected original weapon progression")
    rows = []
    for rank, profile in unit["progression"].items():
        column = {"base": "UnitGrowthTable", "middle": "UnitGrowthTable2", "high": "UnitGrowthTable3"}[rank]
        if rank != "base":
            job = jobs[job]["JobTypeAfter1"]["v"]
            if jobs[job]["eJobRank"]["v"] != "EJobRank::" + rank.upper():
                raise ValueError(f"Unexpected original job progression for {unit['param']}")
        initial = growth[base[column]["v"] + "_01"]
        stats = {field: value["v"] for field, value in initial.items() if field.startswith("f") and field in base}
        rows.append({"row": profile["param"], "copy_from": unit["param"],
                     "set": dict(stats, UnitClass=job, EquippedWeapon=weapon)})
    if unit["kind"] == "hero":
        rows.append({"row": unit["mirror_param"], "copy_from": unit["param"],
                     "set": {"UnitClass": job, "EquippedWeapon": weapon}})
    return {"table": "Newera/Data/DataTables/GOP_Battle_UnitParam", "add_rows": rows}


def lua(value):
    if isinstance(value, dict):
        return "{" + ", ".join(f"[{lua(key)}]={lua(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "{" + ", ".join(map(lua, value)) + "}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value, ensure_ascii=False)

def native_skill(name, move):
    return {"continues": move.get("continues", False), "extraSeries": move["impact"] == "EXTRA_SERIES",
            "selfSeries": move.get("self_series", False),
            "terrain": move.get("terrain", ""), "bulwark": move["impact"] == "BULWARK",
            "buffSync": move.get("buff_sync", False),
            "terrainReach": move["maximum"] if move.get("terrain") in {"ice_line", "fire_line"} else 0,
            **({"rewind": move["rewind"]} if move.get("rewind") else {}),
            **({"wind": True} if move.get("wind") else {}),
            **({"mimicCopy": True} if move.get("mimic_copy") else {}),
            **({"rain": True} if move.get("rain") else {}),
            **({"catapult": True} if move.get("catapult") else {}),
            **({"cyclone": True} if move.get("cyclone") else {}),
            **({"terrainRadius": move["radius"]} if move.get("terrain") in {"ice_area", "fire_area"} else {}),
            "remote": (move["optional_move"] == "NONE" or move["impact"] == "SWAP_POSITION"
                       or move.get("field_object") == "decoy_swap"
                       or move.get("self_landing", False) or move.get("impact_move", False)),
            **({"fieldObject": move["field_object"]} if move.get("field_object") else {}),
            **({"fieldTemplate": move["field_template"]} if move.get("field_template") else {}),
            "nativeMoveTarget": move.get("self_landing", False) or move.get("impact_move", False),
            "swap": move["impact"] == "SWAP_POSITION",
            "delayed": move.get("delayed", False),
            **({"chargeIdleAnimation": move["charge_idle_animation"]} if move.get("delayed") else {}),
            "delaysTurn": move["delays_turn"],
            "overheal": move.get("overheal", False),
            "status": move.get("status", ""),
            "item": move.get("item_cost", {}).get("item", ""),
            "itemCount": move.get("item_cost", {}).get("count", 0),
            **({"stockItem": True, "doubleTP": move["double_tp"]} if move.get("stock_item") else {}),
            "fundsCost": move.get("funds_cost", 0),
            "tpCost": move["tp"],
            "secondary": move.get("secondary", ""),
            "commandId": move.get("command_id", name),
            "parameter": move["parameter"],
            "visual": visual_cue(move["effect"], move["sound"], move.get("land_sound", "")),
            "tp": move["tp"], "minimum": move["minimum"], "maximum": move["maximum"],
            "radius": move["radius"], "shape": move["shape"], "target": move["target"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new build directory")
    parser.add_argument("--effects-probe", action="store_true")
    parser.add_argument("--skill-probe", action="store_true",
                        help="append an offline scripted skill cast probe")
    parser.add_argument("--hero-mirror-probe", action="store_true",
                        help="include one isolated Serenoa mirror using an extra battle-unit parameter row")
    parser.add_argument("--inventory-probe", action="store_true",
                        help="check isolated native inventory readback at battle entry")
    parser.add_argument("--animation-research", action="store_true",
                        help="include read-only instant sequence tracing and animation metadata")
    parser.add_argument("--animation-attack-probe", metavar="SKILL",
                        help="also try one guest attack clip for this skill per battle")
    parser.add_argument("--animation-hit-probe", action="store_true",
                        help="also test one surviving target's damage pose after confirmed HP loss")
    parser.add_argument("--animation-hit-delay-ms", type=int, default=0,
                        help="isolated delay from attack clip start to the damage pose")
    parser.add_argument("--animation-effect-probe", nargs=2, metavar=("ATTACK_PARAM", "SEQUENCE_INDEX"),
                        help="try a single stock sequence particle at a confirmed defender's cell")
    parser.add_argument("--animation-name-probe", metavar="SKILL",
                        help="try the native guest name banner for one stock ability")
    parser.add_argument("--animation-projectile-probe", action="store_true",
                        help="include independent guest projectile playback in the research build")
    parser.add_argument("--animation-projectile-control", action="store_true",
                        help="also launch the original cutscene stone once as a diagnostic control")
    parser.add_argument("--grass-arena", action="store_true")
    parser.add_argument("--max-units", type=int, choices=range(1, MAX_TEAM_UNITS + 1),
                        help=f"set a per-team cap (default for saved deployments: {MAX_TEAM_UNITS})")
    parser.add_argument("--keep-stage", action="store_true", help="keep the verified packing inputs")
    options = parser.parse_args()
    if options.animation_projectile_control and not options.animation_projectile_probe:
        parser.error("--animation-projectile-control requires --animation-projectile-probe")
    if options.animation_hit_probe and not options.animation_attack_probe:
        parser.error("--animation-hit-probe requires --animation-attack-probe")
    if not 0 <= options.animation_hit_delay_ms <= 5000 or (
            options.animation_hit_delay_ms and not options.animation_hit_probe):
        parser.error("--animation-hit-delay-ms requires a hit probe and accepts 0 to 5000")
    effects_probe = options.effects_probe
    skill_probe = options.skill_probe
    out = options.output.resolve()
    out.mkdir(parents=True)
    rules = json.loads((MOD / "rules.json").read_text(encoding="utf-8"))
    rules["draft_max_units"] = options.max_units or rules["max_units"]
    rules["max_units"] = options.max_units or MAX_TEAM_UNITS
    if options.grass_arena:
        rules["arenas"]["grass"] = {
            "name": "Grass Field (PvP Lab)", "level": "ms19b_x43_battle_01",
            "asset": "C0/C0_EX_Field/C0_EX_Field_WB",
            "terrain": ["GRASS", "SOIL", "STONE", "PIER", "FLOORING"],
            "directions": ["NORTH", "SOUTH"],
            "positions": [[[12, 12], [13, 12], [14, 13]], [[7, 5], [5, 5], [7, 4]]],
            "zones": [[11, 12, 14, 13], [4, 4, 8, 6]],
        }
    status_visuals = prepare_rules(rules)
    animation_research = any((options.animation_research, options.animation_attack_probe,
                              options.animation_effect_probe, options.animation_name_probe,
                              options.animation_projectile_probe))
    animation_attack_probe = {}
    animation_effect_probe = {}
    mirror_edits = []
    pak = tspak.Pak(build_mod.GAME_PAK)
    try:
        params = data_table(pak, "GOP_Battle_UnitParam")
        jobs = data_table(pak, "GOP_Battle_Job")
        weapons = data_table(pak, "GOP_Battle_Weapon")
        growth = data_table(pak, "GOP_Battle_UnitGrowth")
        for unit in rules["units"].values():
            if unit["kind"] == "hero":
                unit["mirror_param"] = MIRROR_PARAM_PREFIX + unit["template"]
            mirror_edits.append(roster_parameter_edit(params, jobs, weapons, growth, unit))
        attacks, sequences, tracks = export_attack_catalog(out if animation_research else None,
                                                            data_table(pak, "GOP_Battle_AttackParam"),
                                                            data_table(pak, "AnimationAssetTable"), rules, pak)
        if options.animation_name_probe:
            row = data_table(pak, "GOP_Battle_Ability").get(options.animation_name_probe)
            if not row or row["AttackParam"]["v"] not in attacks or row["AbilityName"]["v"] in ("None", ""):
                parser.error("--animation-name-probe needs a stock ability with an attack and name")
        if options.animation_effect_probe:
            parameter, index_raw = options.animation_effect_probe
            if (parameter not in attacks or len(index_raw) > 4 or not index_raw.isdecimal()
                    or not 0 <= int(index_raw) < len(sequences)):
                parser.error("--animation-effect-probe needs a stock attack parameter and sequence index")
            index = int(index_raw)
            sequence_name = sequences[index].rsplit("/", 1)[-1]
            stock_sequence = attacks[parameter]["eBattleSequence"].rsplit("::", 1)[-1]
            if sequence_name.replace("_", "").casefold() != stock_sequence.replace("_", "").casefold():
                parser.error("stock sequence does not match the attack parameter")
            effect = single_defender_effect(tracks[sequences[index]])
            if (not effect or not re.fullmatch(r"[A-Za-z0-9_]+", effect)
                    or effect not in data_table(pak, "EffectAssetTable")):
                parser.error("sequence lacks an unambiguous single defender particle")
            animation_effect_probe = {"parameter": parameter, "effect": effect, "sequence": index}
    finally:
        pak.f.close()
    projectile_assets, projectile_variants = projectile_catalog(attacks, sequences, tracks)
    attack_clips = {key: attack["FlipbookId"] for key, attack in attacks.items() if attack["hasAnimationAsset"]}
    rules["animation_attack_parameters"] = sorted(attack_clips)
    rules["animation_projectile_sequences"] = sorted(projectile_variants)
    rules["animation_projectile_parameters"] = sorted(projectile_assets)
    if skill := options.animation_attack_probe:
        clips = {}
        for unit in rules["units"].values():
            combat = unit["combat"]
            move = combat["native_moves"].get(skill) or combat.get("item_moves", {}).get(skill)
            if move and not move.get("delayed") and move["parameter"] in attack_clips:
                clips[move["parameter"]] = attack_clips[move["parameter"]]
        if not clips:
            parser.error(f"no immediate attack clip found for {skill}")
        animation_attack_probe = {"skill": skill, "clips": clips, "hit": options.animation_hit_probe,
                                  "hitDelay": options.animation_hit_delay_ms / 1000}
    (out / "deployment.json").write_text(json.dumps(rules, indent=2), encoding="utf-8")
    for name in ("planner.py", "planner.html", "planner_server.py", "打开布局器.cmd",
                 "match_rules.py", "match_picker.py", "match_picker.html",
                 "sync_match.py", "sync_match.html",
                 "draft_server.py", "draft.html",
                 "steam_native.py", "steam_pvp.py", "steam_game.py", "optional_host.py", "terrain_lab.py",
                 "overheal_lab.py", "status_duration_lab.py", "status_write_lab.py", "buff_read_lab.py",
                 "buff_schema.py", "move_read_lab.py", "inventory_lab.py", "field_objects.py", "wall_hp_lab.py",
                 "turn_preview_lab.py", "field_bridge_section.py", "ladder_read_lab.py", "ladder_write_lab.py",
                 "turret_replica_lab.py",
                 "trap_read_lab.py", "trap_write_lab.py", "trap_direction_lab.py", "turret_read_lab.py"):
        (out / name).write_bytes((MOD / name).read_bytes())
    demo = (MOD / "tests/teleport-match.json").read_bytes()
    if rules["max_units"] == 1:
        duel = json.loads(demo)
        duel["teams"] = [team[:1] for team in duel["teams"]]
        demo = json.dumps(duel, indent=2).encode("utf-8")
    (out / "demo-teleport.json").write_bytes(demo)
    if options.hero_mirror_probe:
        mirror_teams = []
        for hero_y, ally_x, facing in ((15, 8, "north"), (7, 10, "south")):
            units = [{"unit": "p001", "cell": f"9:{hero_y}", "facing": facing}]
            if rules["max_units"] > 1:
                units.append({"unit": "sword", "cell": f"{ally_x}:{hero_y}", "facing": facing})
            mirror_teams.append(units)
        demo_mirror = {
            "version": rules["version"], "map": "hall", "teams": mirror_teams,
        }
        validate_match(rules, demo_mirror)
        (out / "demo-hero-mirror.json").write_text(json.dumps(demo_mirror, indent=2), encoding="utf-8")
    presets = {
        "场地混战": "demo-combined-fields-hall.json",
        "海港对峙": "demo-effects.json",
        "街区交锋": "demo-field-interfaces.json",
        "矿山火线": "demo-area-fire.json",
    }
    if "grass" in rules["arenas"]:
        presets["草地法术战"] = "demo-special-fire.json"
    (out / "matches").mkdir()
    for label, fixture in presets.items():
        data = (ROOT / "docs" / "test-fixtures" / fixture).read_bytes()
        setup = json.loads(data)
        if any(len(team) > rules["max_units"] for team in setup["teams"]):
            continue
        validate_match(rules, setup)
        (out / "matches" / f"{label}.json").write_bytes(data)
    valid = {name: [dict.fromkeys(cells, True) for cells in zones] for name, zones in rules["maps"].items()}
    fighters = {}
    for key, unit in rules["units"].items():
        fighter = {"master": unit["master"], "param": unit["param"], "displayName": unit["name"],
                   "level": unit["level"], "weaponRank": unit["weapon_rank"]}
        fighter["jobRank"] = unit["job_rank"]
        fighter["jobParameters"] = {rank: profile["param"] for rank, profile in unit["progression"].items()}
        if unit["kind"] == "hero":
            fighter.update(weaponAbilities=unit["weapon_abilities"], weaponSkill=unit["weapon_skill"],
                           mirrorParam=unit["mirror_param"])
        combat = unit["combat"]
        native_commands = combat["native_moves"] | combat.get("item_moves", {})
        fighter["nativeSkills"] = {name: native_skill(name, move) for name, move in native_commands.items()}
        fighter["legacyVisuals"] = {name: visual_cue(move["effect"], move["sound"])
                                    for name, move in combat["moves"].items() if name not in native_commands}
        fighter["nativeSkills"].update({key: ",".join(reasons)
                                        for key, reasons in combat["native_blocked"].items()
                                        if key not in native_commands})
        fighters[key] = fighter
    maps = {key: {field: arena[field] for field in ("name", "level", "directions", "positions")}
            for key, arena in rules["arenas"].items()}
    for key, arena in maps.items():
        arena["battlefield"] = dict.fromkeys(rules["battlefield"][key], True)
    prices = {key: unit["price"] for key, unit in rules["units"].items()}
    copy_skills = {name: native_skill(name, move) for name, move in rules["copy_catalog"].items()}
    config = (f"local validDeployment = {lua(valid)}\n"
              f"local budget, maxUnits = {rules['budget']}, {rules['max_units']}\n"
              f"local prices, fighters, maps = {lua(prices)}, {lua(fighters)}, {lua(maps)}\n"
              f"local originalCopyFlags = {lua(dict.fromkeys(rules['copy_eligible'], True))}\n"
              f"local originalCopySkills = {lua(copy_skills)}\n"
              f"local nativeStatusVisuals = {lua(status_visuals)}\n"
              f"local nativeBuffIds = {lua(list(BUFF_IDS))}\n"
              + (MOD / "src/config.lua").read_text(encoding="utf-8"))
    stage = out / "stage"
    targets = {"Title/Title": "title", "Progress/Progress": "progress"}
    targets.update({battle_target(arena["level"]): "arena" for arena in rules["arenas"].values()})
    for short, hook in targets.items():
        target = PREFIX + short
        source = ROOT / "decompiled" / (target + ".lua")
        if short == "Title/Title" and not source.exists():
            source = ROOT / "build/Title.lua"
        wrapped = out / (short.replace("/", "_") + "_append.lua")
        code = config + "\n" + (MOD / f"src/{hook}.lua").read_text(encoding="utf-8")
        if skill_probe and short == "Title/Title":
            code += "\n" + (MOD / "src/steam_title_probe.lua").read_text(encoding="utf-8")
        if hook == "arena":
            if options.hero_mirror_probe:
                code = (f"local heroMirrorProbe = {lua({'master': rules['units']['p001']['master'], 'parameter': rules['units']['p001']['mirror_param']})}\n"
                        + code)
            code += "\n" + (MOD / "src/match.lua").read_text(encoding="utf-8")
            code += f"\nlocal inventoryProbe = {str(options.inventory_probe).lower()}\n"
            code += "\n" + (MOD / "src/field_objects.lua").read_text(encoding="utf-8")
            for source_name in ("field_ladder_read_probe.lua", "field_ladder_replica.lua", "field_trap_replica.lua",
                                "field_turret_read_probe.lua", "field_turret_replica.lua"):
                code += "\n" + (MOD / "src" / source_name).read_text(encoding="utf-8")
            code += "\n" + (MOD / "src/field_move_replay.lua").read_text(encoding="utf-8")
            code += f"\nlocal animationResearch = {str(animation_research).lower()}\n"
            code += f"local animationAttackProbe = {lua(animation_attack_probe)}\n"
            code += f"local animationEffectProbe = {lua(animation_effect_probe)}\n"
            code += f"local animationNameProbe = {lua(options.animation_name_probe or '')}\n"
            code += f"local nativeAttackClips = {lua(attack_clips)}\n"
            code += f"local projectileAssets = {lua(projectile_assets)}\n"
            code += f"local projectileVariants = {lua(projectile_variants)}\n"
            code += f"local projectileProbe = {str(options.animation_projectile_probe).lower()}\n"
            code += f"local projectileControl = {str(options.animation_projectile_control).lower()}\n"
            code += "\n" + (MOD / "src/projectile_replay.lua").read_text(encoding="utf-8")
            code += "\n" + (MOD / "src/steam_match.lua").read_text(encoding="utf-8")
            if effects_probe:
                boards = {name: sorted(board) for name, board in rules["battlefield"].items()}
                code += "\nlocal effectProbeBoards = " + lua(boards) + "\n"
                for source_name in ("field_decoy_probe.lua", "effects_probe.lua",
                                    "field_ladder_turret_probe.lua", "field_trap_probe.lua"):
                    code += (MOD / "src" / source_name).read_text(encoding="utf-8") + "\n"
            if skill_probe:
                code += "\n" + (MOD / "src/skill_probe.lua").read_text(encoding="utf-8")
                code += "\n" + (MOD / "src/steam_skill_probe.lua").read_text(encoding="utf-8")
        wrapped.write_text("do\n" + code + "\nend\n", encoding="utf-8")
        build_mod.build_lua(target, str(source), [str(wrapped)], str(out), str(stage))
    battle = PREFIX + "Battle/BattleBase"
    build_mod.build_lua(battle, str(ROOT / "decompiled" / (battle + ".lua")),
                        [str(ROOT / "mods/tavern_pvp/src/battlebase_append.lua")], str(out), str(stage))
    edits = [{
        "table": f"Newera/Data/DataTables/Text/{language}/GOP_Text_Common",
        "row": "TEXT_COMMON_WEATHER_CREDITS", "field": "Text", "value": label,
    } for language, label in (("cn", "自定义对战 / 制作人员"), ("en", "Custom PvP / Credits"))]
    edits.extend(mirror_edits)
    build_mod.apply_dt_edits(edits, str(stage))
    subprocess.run([sys.executable, ROOT / "tools/verify_stage.py", out], check=True)
    pak = out / "TitlePvP_P.pak"
    subprocess.run([build_mod.REPAK, "pack", "--version", "V11", "--mount-point", "../../../",
                    stage, pak], check=True)
    result = subprocess.run([build_mod.REPAK, "hash-list", pak], check=True,
                            capture_output=True, encoding="utf-8")
    packed = {}
    for line in result.stdout.splitlines():
        digest, path = line.split(" ", 1)
        packed[path] = digest
    staged = {path.relative_to(stage).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in stage.rglob("*") if path.is_file()}
    if not staged or staged != packed:
        raise SystemExit(f"Packed files differ from {stage}. Packing inputs were retained.")
    print(f"Verified {len(staged)} packed files")
    write_steam_launchers(out)
    if not options.keep_stage:
        shutil.rmtree(stage)

if __name__ == "__main__":
    main()
