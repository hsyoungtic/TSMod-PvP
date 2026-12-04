"""File IPC between the Steam bridge and Lua in an isolated game runtime."""
import json
from pathlib import Path
import re
import secrets
import shutil
import time
import zipfile

from field_objects import encode_objects
from match_picker import MatchPicker
from match_rules import MAX_NATIVE_REPORT_LENGTH, game_profile

EXE = "TRIANGLE_STRATEGY-Win64-Shipping.exe"
PROFILE = "TSMod_TitlePvP.online"
MATCH_OPTIONS = "TSMod_TitlePvP.match-options"
MAX_MATCH_CHOICES = 64
STATE = "TSMod_TitlePvP.steam-state"
COMMAND = "TSMod_TitlePvP.steam-command"
REPORT_ACTIONS = {"native_result", "engine_next"}
MAX_COMMAND_TARGET_LENGTH = 512
ALL_SKILLS_MATCH_OPTIONS = dict(
    native=True, host_actions=True, optional_targets=True, ice_test=True,
    status_bridge=True, buff_read=True, terrain_bridge=True, field_objects=True,
    field_bridges=True, inventory_bridge=True, overheal_bridge=True,
    wind_sync=True, rain_sync=True,
)
ORDER = re.compile(
    r"([0-9a-f]{12}) ([1-9][0-9]{0,7}) ([0-9]{1,8}) "
    r"(ready|move|undo_move|move_wait|move_cast|cast|native_begin|native_result|native_abort|native_reject|engine_next|wait|withdraw) "
    rf"([A-Za-z0-9_@:;-]{{1,{MAX_NATIVE_REPORT_LENGTH}}})\n"
)


def read_order(file):
    # Allow room for the command header and reject trailing data.
    order = ORDER.fullmatch(file.read(MAX_NATIVE_REPORT_LENGTH + 64))
    if order and (order[4] in REPORT_ACTIONS or len(order[5]) <= MAX_COMMAND_TARGET_LENGTH):
        return order
    return None


def atomic(path, value, encoding="ascii"):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(value, encoding=encoding)
    temporary.replace(path)


class DraftWait:
    """Poll the Downloads folder for an archive exported by the local draft page."""

    def __init__(self, downloads, handoff):
        self.downloads = Path(downloads)
        self.handoff = Path(handoff)
        self.started = time.time()
        self.next_check = 0.0
        self.seen = set()

    def poll(self):
        now = time.time()
        if now < self.next_check:
            return None
        self.next_check = now + 1.0
        if not self.downloads.is_dir():
            return None
        archives = []
        for archive in self.downloads.glob("TSMod_TitlePvP*.zip"):
            try:
                stat = archive.stat()
            except OSError:
                continue
            if stat.st_size > 0 and stat.st_mtime >= self.started - 10:
                archives.append((stat.st_mtime, archive))
        for _, archive in sorted(archives, reverse=True):
            if archive in self.seen:
                continue
            try:
                setup = self.extract(archive)
            except (OSError, ValueError, zipfile.BadZipFile):
                self.seen.add(archive)
                continue
            if setup is not None:
                return setup
        return None

    def extract(self, archive):
        # Wait for the browser to finish writing before reading the archive.
        size = archive.stat().st_size
        time.sleep(0.2)
        if archive.stat().st_size != size:
            return None
        if self.handoff.exists():
            shutil.rmtree(self.handoff)
        self.handoff.mkdir(parents=True)
        root = self.handoff.resolve()
        with zipfile.ZipFile(archive) as zipped:
            for member in zipped.infolist():
                target = (root / member.filename).resolve()
                if root != target and root not in target.parents:
                    continue
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zipped.read(member))
        match = next(self.handoff.rglob("TSMod_TitlePvP.match.json"), None)
        if match is None:
            self.seen.add(archive)
            return None
        return json.loads(match.read_text(encoding="utf-8-sig"))


def choose_game_match(game_dir, initial, make_match, *, picker, rules, directory=None, guest_dir=None, pump=None,
                      draft=None):
    if directory is not None and not directory.is_dir():
        raise ValueError(f"Match directory does not exist: {directory}")
    paths = [initial.resolve()]
    for folder in (Path(__file__).with_name("matches"), directory):
        if folder is not None:
            paths.extend(path.resolve() for path in sorted(folder.glob("*.json"), key=lambda p: p.name.casefold()))
    choices, rows = {}, []
    boards = {}
    for path in dict.fromkeys(paths):
        try:
            setup = json.loads(path.read_text(encoding="utf-8-sig"))
            match = make_match(setup)
        except (OSError, ValueError) as error:
            if path == paths[0]:
                raise
            print(f"Skipping {path.name}: {error}", flush=True)
            continue
        ident = str(len(choices) + 1)
        label = "默认对局" if path == Path(__file__).with_name("demo-teleport.json").resolve() else path.stem
        label = re.sub(r"[\x00-\x1f<>]", " ", label).strip()[:40] or ident
        choices[ident] = (setup, match)
        teams = [[rules["units"][slot["unit"]]["name"] for slot in team] for team in setup["teams"]]
        rows.append({"id": ident, "label": label, "map": rules["arenas"][setup["map"]]["name"],
                     "arena": setup["map"], "teams": teams,
                     "deploy": [[[slot["cell"], slot["facing"]] for slot in team] for team in setup["teams"]]})
        boards.setdefault(setup["map"], {"battlefield": rules.get("battlefield", {}).get(setup["map"], {}),
                                         "zones": rules["maps"][setup["map"]]})
        if len(choices) == MAX_MATCH_CHOICES:
            break
    (game_dir / PROFILE).unlink(missing_ok=True)
    if guest_dir is not None:
        (guest_dir / PROFILE).unlink(missing_ok=True)
        atomic(guest_dir / MATCH_OPTIONS, "waiting\n")
    try:
        atomic(game_dir / MATCH_OPTIONS, "browser\n")
        picker.update(phase="choose", rows=rows, boards=boards)
        picker.show()
        while True:
            action = picker.take_action()
            if action is not None:
                return choices[action[1]]
            if draft is not None:
                setup = draft.poll()
                if setup is not None:
                    return setup, make_match(setup)
            if pump is not None:
                pump()
            time.sleep(0.05)
    except BaseException:
        (game_dir / MATCH_OPTIONS).unlink(missing_ok=True)
        if guest_dir is not None:
            (guest_dir / MATCH_OPTIONS).unlink(missing_ok=True)
        raise


def verify_all_skills_runtime(game_dir, *, peer):
    from field_bridge_section import verify_battle_bridge
    from terrain_lab import isolated_path

    executable = game_dir / EXE
    expected_role = "title-pvp-peer" if peer else "title-pvp"
    if isolated_path(executable) != expected_role:
        raise ValueError(f"--game-dir must point to the {expected_role} isolated Win64 directory")
    verify_battle_bridge(executable, optional_targeting=not peer, turn_preview=True,
                         status_bridge=True, buff_read=True, field_objects=peer,
                         inventory_bridge=True, overheal_bridge=peer)


def state_line(session, state, ack, failed, *, native_turn_bar=True):
    active = state["active"] or "0-0"
    winner = state["winner"] or 0
    remain = state["remaining"] if state["remaining"] is not None else 0
    schedule = "-" if state["schedule"] is None else state["schedule"]
    header = (f"{session} {state['revision']} {ack} {failed} {winner} {active} {remain} "
              f"{int(state['moved'])} {int(state.get('undo_move', False))} {state.get('actions_left', 1)} "
              f"{int(state.get('free_action_used', False))} {schedule} {int(state['ice_test'])} "
              f"{int(state['host_actions'])} {int(state['engine_order'])} {int(time.time())}")
    if state.get("overheal_bridge"):
        header += f" {int(state['optional_targets'])} {int(state['terrain_bridge'])} 1"
    elif state.get("terrain_bridge"):
        header += f" {int(state['optional_targets'])} 1"
    elif state.get("optional_targets"):
        header += " 1"
    reach = ",".join(state["reachable"]) or "-"
    ready = ",".join(map(str, state["ready"])) or "-"
    units = ";".join(f"{key},{u['cell']},{u['hp']},{u['max_hp']},{int(u['tp'])},{int(u['skill'])},{u['facing']}"
                     for key, u in state["units"].items())
    events = []
    for impact in state.get("replays", ()):
        if impact["native_seat"] == state["seat"] or state["revision"] - impact["revision"] > 2:
            continue
        affected = ",".join(f"{key}:{cell}:{impact_cue}:{statuses or '-'}"
                            for key, (cell, impact_cue, statuses) in impact["targets"].items()) or "-"
        if projectile := impact.get("projectile"):
            index, origin = projectile
            affected = f"{index}/{origin}/{affected}"
        if attack_clip := impact.get("attack_clip"):
            parameter, origin = attack_clip
            affected = f"{parameter}/{origin}!{affected}"
        events.append(f'{impact["revision"]},{impact["actor"]},{impact["skill"]},'
                      f'{impact["cell"]},{impact["source"] or "-"},{int(impact["ground"])},{affected}')
    visual = ";".join(events) or "-"
    turn_preview = ",".join(state["turn_preview"]) or "-"
    frozen = ",".join(state["frozen"]) or "-"
    burning = state.get("burning", ())
    snow = state.get("snow_melt", {})
    expired = state.get("expired_fire", ())
    if burning or snow or expired:
        frozen += "/" + (",".join(burning) or "-")
    if snow or expired:
        frozen += "/" + (",".join(f"{cell}:{revision}" for cell, revision in sorted(snow.items())) or "-")
    if expired:
        frozen += "/" + ",".join(expired)
    reactions = [kind + cell for kind, field in (("I", "thawed"), ("N", "cleared_snow"), ("D", "drained"), ("W", "puddles"))
                 for cell in state.get(field, ())]
    if reactions:
        frozen = "/".join((frozen.split("/") + ["-"] * 4)[:4]) + "/" + ",".join(reactions)
    bulwark = ",".join(f"{key}:{effect['cast']}:{effect['turns']}"
                       for key, effect in sorted(state["bulwark"].items())) or "-"
    if state.get("buff_read"):
        bulwark = "V" + ",".join(f"{key}:{turns}" for key, turns in sorted(state["buff_durations"].items()))
    order = state["remote_order"]
    remote = f"{order['skill']}@{order['cell']}" if order else "-"
    if order and order.get("destination"):
        remote += "@" + order["destination"]
    completed = ",".join(state["completed_turns"]) or "-"
    objects = state.get("field_objects")
    if state.get("status_bridge") or state.get("inventory") is not None or objects is not None:
        effects = ";".join(":".join((unit, kind, *map(str, record)))
                           for unit, records in sorted(state["statuses"].items())
                           for kind, record in sorted(records.items()))
        visual += "|" + ((effects or "-") if state.get("status_bridge") else "_")
    if state.get("inventory") is not None:
        items = ";".join(f"{owner}:{item}:{count}"
                         for owner, inventory in sorted(state["inventory"].items())
                         for item, count in sorted(inventory.items()))
        visual += "|" + (items or "-")
    elif objects is not None:
        visual += "|_"
    if objects is not None:
        visual += "|" + encode_objects(objects)
    if native_turn_bar and state.get("native_ct"):
        visual += f"|CT:{state['native_ct_revision']}:{state['native_ct']}"
    if native_turn_bar and state.get("pre_turn_ct"):
        visual += f"|PC:{state['native_ct_revision']}:{state['pre_turn_ct_revision']}:{state['pre_turn_ct']}"
    if state.get("charges") or state.get("charge_events"):
        charges = ";".join(":".join(map(str, (key, *charge)))
                           for key, charge in sorted(state["charges"].items()))
        events = ";".join(f"{revision}:{kind}:{key}:{registered}"
                          for revision, kind, key, registered, _, _ in state["charge_events"])
        visual += f"|CH:{charges or '-'}/{events or '-'}"
    if offer := state.get("mimic_offer"):
        source, skill = offer
        visual += f"|MO:{source}:{skill or '-'}"
    if copies := state.get("mimic_copies"):
        visual += "|MC:" + ";".join(f"{actor}:{source}:{skill}" for actor, (source, skill) in sorted(copies.items()))
    if (funds := state.get("battle_funds")) is not None:
        visual += f"|G:{funds[0]}:{funds[1]}"
    if state.get("wind_sync"):
        wind = state["wind"]
        visual += f"|WN:{'-' if wind is None else wind}"
    if state.get("rain_sync"):
        weather = state["weather"]
        visual += f"|WX:{'-' if weather is None else weather}"
    if state.get("double_item_pending"):
        visual += "|DI:1"
    return f"{header}|{ready}|{reach}|{units}|{turn_preview}|{completed}|{frozen}|{bulwark}|{remote}|{visual}\n"



class GameBridge:
    def __init__(self, path, rules, setup, lobby, seat, backend, native=False, *, native_turn_bar=True):
        if not (path / EXE).is_file():
            raise ValueError("--game-dir must be the game's isolated Binaries/Win64 directory")
        self.path, self.backend = path, backend
        self.number = seat
        self.native_turn_bar = native_turn_bar
        self.session = f"{lobby & ((1 << 48) - 1):012x}"
        self.ack, self.failed, self.next_snapshot = 0, 0, 0
        self.last = None
        self.draw_logged = False
        for name in (STATE, COMMAND):
            (path / name).unlink(missing_ok=True)
        mode = "steam-native" if native else "steam"
        atomic(path / PROFILE, f"{mode} {self.session} {seat} " + game_profile(rules, setup))
        (path / MATCH_OPTIONS).unlink(missing_ok=True)

    def pump(self):
        try:
            with (self.path / COMMAND).open(encoding="ascii") as file:
                order = read_order(file)
        except (OSError, UnicodeError):
            order = None
        if order and order[1] == self.session and int(order[2]) > self.ack:
            self.ack, self.failed = int(order[2]), 0
            try:
                self.backend.command(self.number, dict(revision=int(order[3]),
                    action=order[4], target=None if order[5] == "none" else order[5]))
            except (ValueError, OSError) as error:
                self.failed = 1
                print(f"Game command rejected: seat={self.number} rev={order[3]} {order[4]} {order[5]} | {error}", flush=True)
            self.next_snapshot = 0
        now = time.monotonic()
        if now >= self.next_snapshot:
            self.next_snapshot = now + 0.35
            try:
                state = self.backend.view(self.number)
                if self.number == 1 and state["winner"] == 3 and not self.draw_logged:
                    print(f"Game ended in a draw: rev={state['revision']} | {state['history'][-1]}", flush=True)
                    self.draw_logged = True
                value = state_line(self.session, state, self.ack, self.failed, native_turn_bar=self.native_turn_bar)
                if value != self.last or not (self.path / STATE).is_file():
                    atomic(self.path / STATE, value)
                    self.last = value
            except OSError:
                pass

def main():
    """Run the same in-game file bridge for two isolated local instances."""
    import argparse

    from sync_match import Match

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("match", type=Path)
    parser.add_argument("host", type=Path)
    parser.add_argument("guest", type=Path)
    parser.add_argument("--native-attack", action="store_true")
    parser.add_argument("--choose-match", action="store_true", help="select a saved match on the local host page")
    parser.add_argument("--match-directory", type=Path, help="include additional saved match JSON files")
    parser.add_argument("--engine-order", action="store_true")
    parser.add_argument("--host-actions", action="store_true")
    parser.add_argument("--optional-targets", action="store_true")
    parser.add_argument("--wind-sync", action="store_true", help="synchronize native battle wind")
    parser.add_argument("--rain-sync", action="store_true", help="synchronize native weather and puddles")
    parser.add_argument("--terrain-bridge", action="store_true", help="verify both isolated snow melt bridges")
    parser.add_argument("--overheal-bridge", action="store_true", help="verify the isolated guest overheal bridge")
    parser.add_argument("--status-bridge", action="store_true", help="verify isolated status read and write functions")
    parser.add_argument("--buff-read", action="store_true", help="verify both isolated buff readers")
    parser.add_argument("--move-read", action="store_true", help="verify both isolated movement observers")
    parser.add_argument("--turn-preview", action="store_true", help="verify the isolated host action queue reader")
    parser.add_argument("--native-turn-bar", action="store_true", help="verify the isolated guest CT and action queue bridge")
    parser.add_argument("--field-objects", action="store_true", help="enable native ice wall snapshots")
    parser.add_argument("--field-bridges", action="store_true", help="verify both isolated field manager bridges")
    inventory = parser.add_mutually_exclusive_group()
    inventory.add_argument("--inventory-probe", action="store_true", help="verify both isolated inventory probes")
    inventory.add_argument("--inventory-bridge", action="store_true", help="enable isolated host-owned item skills")
    parser.add_argument("--lab-timers", action="store_true",
                        help="allow extra time for manual testing across two local windows")
    parser.add_argument("--effects-test", "--ice-test", dest="ice_test", action="store_true")
    args = parser.parse_args()
    if args.host.resolve() == args.guest.resolve():
        parser.error("host and guest must use separate game directories")
    if (args.engine_order or args.ice_test or args.host_actions) and not args.native_attack:
        parser.error("experimental options require --native-attack")
    if args.optional_targets and not args.host_actions:
        parser.error("--optional-targets requires --host-actions")
    if args.wind_sync and not args.host_actions:
        parser.error("--wind-sync requires --host-actions")
    if args.rain_sync and not args.terrain_bridge:
        parser.error("--rain-sync requires --terrain-bridge")
    if args.terrain_bridge and not (args.host_actions and args.ice_test):
        parser.error("--terrain-bridge requires --host-actions and --effects-test")
    if args.overheal_bridge and not args.host_actions:
        parser.error("--overheal-bridge requires --host-actions")
    if args.status_bridge and (not args.host_actions or (args.overheal_bridge and not args.terrain_bridge)):
        parser.error("--status-bridge requires host actions and excludes the overheal lab")
    if args.buff_read and (not args.host_actions or not args.ice_test
                          or (args.overheal_bridge and not args.terrain_bridge)):
        parser.error("--buff-read requires host actions and effects mode, without overheal patches")
    if args.move_read and (not args.host_actions or args.status_bridge
                           or args.terrain_bridge or args.overheal_bridge):
        parser.error("--move-read requires a dedicated host-actions lab")
    inventory_enabled = args.inventory_probe or args.inventory_bridge
    if args.native_turn_bar and not args.turn_preview:
        parser.error("--native-turn-bar requires --turn-preview")
    if args.turn_preview and (not args.host_actions or args.move_read
                              or ((args.overheal_bridge or inventory_enabled) and not args.terrain_bridge)):
        parser.error("--turn-preview requires a compatible host-actions runtime")
    if args.field_objects and (not args.terrain_bridge or args.move_read):
        parser.error("Ice wall snapshots require a dedicated terrain bridge match")
    if args.field_bridges and not args.field_objects:
        parser.error("--field-bridges requires --field-objects")
    if inventory_enabled and (not args.host_actions or args.move_read
                              or ((args.overheal_bridge or args.buff_read) and not args.terrain_bridge)):
        parser.error("Inventory options require a compatible host-actions runtime")
    combined = args.terrain_bridge and (
        inventory_enabled or args.overheal_bridge or (args.status_bridge and args.buff_read)
        or (args.field_objects and (args.status_bridge or args.buff_read)))
    try:
        if combined:
            from field_bridge_section import verify_battle_bridge
            options = dict(status_bridge=args.status_bridge, buff_read=args.buff_read,
                           field_bridges=args.field_bridges, inventory_bridge=inventory_enabled)
            if inventory_enabled or args.field_bridges or args.buff_read:
                verify_battle_bridge(args.host / EXE, optional_targeting=args.optional_targets,
                                     turn_preview=args.turn_preview, field_objects=False, **options)
            elif args.turn_preview:
                from turn_preview_lab import verify_turn_preview_bridge
                verify_turn_preview_bridge(args.host / EXE, optional_targeting=args.optional_targets,
                                           status_bridge=args.status_bridge, terrain_bridge=True)
            elif args.status_bridge:
                from status_duration_lab import verify_status_duration_bridge
                verify_status_duration_bridge(args.host / EXE, optional_host=args.optional_targets,
                                              terrain_bridge=True)
            else:
                from terrain_lab import verify_terrain_bridge
                verify_terrain_bridge(args.host / EXE, optional_host=args.optional_targets)
            verify_battle_bridge(args.guest / EXE, turn_preview=args.native_turn_bar,
                                 field_objects=args.field_objects, overheal_bridge=args.overheal_bridge, **options)
        elif args.field_bridges:
            from field_bridge_section import verify_battle_bridge
            verify_battle_bridge(args.host / EXE, optional_targeting=args.optional_targets,
                                 turn_preview=args.turn_preview)
            verify_battle_bridge(args.guest / EXE, turn_preview=args.native_turn_bar)
        elif args.turn_preview:
            from turn_preview_lab import verify_turn_preview_bridge
            verify_turn_preview_bridge(args.host / EXE, optional_targeting=args.optional_targets,
                                       status_bridge=args.status_bridge, terrain_bridge=args.terrain_bridge,
                                       buff_read=args.buff_read)
            if args.native_turn_bar:
                verify_turn_preview_bridge(args.guest / EXE, peer=True, status_bridge=args.status_bridge,
                                           terrain_bridge=args.terrain_bridge, field_objects=args.field_objects,
                                           buff_read=args.buff_read)
            elif args.status_bridge:
                from status_write_lab import verify_status_write_bridge
                verify_status_write_bridge(args.guest / EXE, terrain_bridge=args.terrain_bridge,
                                           buff_read=args.buff_read)
            elif args.field_objects:
                from wall_hp_lab import verify_wall_hp_bridge
                verify_wall_hp_bridge(args.guest / EXE, terrain_bridge=True)
            elif args.buff_read:
                from buff_read_lab import verify_buff_read_bridge
                verify_buff_read_bridge(args.guest / EXE, write=True, terrain_bridge=args.terrain_bridge)
            elif args.terrain_bridge:
                from terrain_lab import verify_terrain_bridge
                verify_terrain_bridge(args.guest / EXE)
        elif args.field_objects:
            from terrain_lab import verify_terrain_bridge
            from wall_hp_lab import verify_wall_hp_bridge
            verify_terrain_bridge(args.host / EXE, optional_host=args.optional_targets)
            verify_wall_hp_bridge(args.guest / EXE, terrain_bridge=True)
        elif inventory_enabled:
            from inventory_lab import verify_inventory_bridge
            verify_inventory_bridge(args.host / EXE, optional_host=args.optional_targets,
                                    status_bridge=args.status_bridge)
            verify_inventory_bridge(args.guest / EXE, status_bridge=args.status_bridge)
        elif args.move_read:
            from move_read_lab import verify_move_read_bridge
            verify_move_read_bridge(args.host / EXE, optional_host=args.optional_targets, buff_read=args.buff_read)
            verify_move_read_bridge(args.guest / EXE, buff_read=args.buff_read)
        elif args.buff_read and not args.status_bridge:
            from buff_read_lab import verify_buff_read_bridge
            verify_buff_read_bridge(args.host / EXE, optional_host=args.optional_targets,
                                    terrain_bridge=args.terrain_bridge)
            verify_buff_read_bridge(args.guest / EXE, write=True, terrain_bridge=args.terrain_bridge)
        elif args.status_bridge:
            from status_duration_lab import verify_status_duration_bridge
            from status_write_lab import verify_status_write_bridge
            if args.buff_read:
                from buff_read_lab import verify_buff_read_bridge
                verify_buff_read_bridge(args.host / EXE, optional_host=args.optional_targets, status_bridge=True)
            else:
                verify_status_duration_bridge(args.host / EXE, optional_host=args.optional_targets,
                                              terrain_bridge=args.terrain_bridge)
            verify_status_write_bridge(args.guest / EXE, terrain_bridge=args.terrain_bridge, buff_read=args.buff_read)
        elif args.terrain_bridge:
            from terrain_lab import verify_terrain_bridge
            verify_terrain_bridge(args.host / EXE, optional_host=args.optional_targets)
            if not args.overheal_bridge:
                verify_terrain_bridge(args.guest / EXE)
        elif args.optional_targets:
            from optional_host import verify_host_bridge
            verify_host_bridge(args.host / EXE)
        if args.overheal_bridge and not combined:
            from overheal_lab import verify_overheal_bridge
            verify_overheal_bridge(args.guest / EXE, terrain_bridge=args.terrain_bridge)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    rules = json.loads(Path(__file__).with_name("deployment.json").read_bytes())

    def make_match(setup):
        return Match(rules, setup, 240 if args.lab_timers else 60, original=True, native=args.native_attack,
                     engine_order=args.engine_order, ice_test=args.ice_test, host_actions=args.host_actions,
                     optional_targets=args.optional_targets, handoff_seconds=120 if args.lab_timers else 20,
                     native_seconds=120 if args.lab_timers else 45, terrain_bridge=args.terrain_bridge,
                     overheal_bridge=args.overheal_bridge, status_bridge=args.status_bridge, buff_read=args.buff_read,
                     inventory_bridge=args.inventory_bridge, field_objects=args.field_objects,
                     field_bridges=args.field_bridges, wind_sync=args.wind_sync, rain_sync=args.rain_sync)

    if args.choose_match or args.match_directory is not None:
        try:
            with MatchPicker() as picker:
                setup, match = choose_game_match(args.host, args.match, make_match, picker=picker, rules=rules,
                                                 directory=args.match_directory, guest_dir=args.guest)
                bridges = game_bridges(args, rules, setup, match)
                picker.update(phase="ready")
                run_game_bridges(match, bridges)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        return
    setup = json.loads(args.match.read_bytes())
    match = make_match(setup)
    bridges = game_bridges(args, rules, setup, match)
    run_game_bridges(match, bridges)


def game_bridges(args, rules, setup, match):
    lobby = secrets.randbits(48)
    return [GameBridge(path, rules, setup, lobby, seat, match, native=args.native_attack,
                          native_turn_bar=seat == 2 and args.native_turn_bar)
               for seat, path in enumerate((args.host, args.guest), 1)]


def run_game_bridges(match, bridges):
    print("Both game profiles ready. Choose Play PvP in each window.", flush=True)
    try:
        while True:
            match.tick()
            for bridge in bridges:
                bridge.pump()
            time.sleep(0.025)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
