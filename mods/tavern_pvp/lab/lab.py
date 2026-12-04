"""Build and launch a scratch Triangle Strategy runtime for map-load tests."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager

PVP = Path(__file__).resolve().parents[1]
ROOT = PVP.parents[1]
sys.path[:0] = [str(PVP), str(ROOT / "tools")]
import build as arena
import build_mod
import lubcrypt
import paths
import tspak
import uasset_edit

APP_ID = "1850510"
GAME = Path(build_mod.GAME_PAK).resolve().parents[3]
PROJECT = "TRIANGLE_STRATEGY"
PAKS = Path(PROJECT, "Content", "Paks")
SHIPPING = Path(PROJECT, "Binaries", "Win64", f"{PROJECT}-Win64-Shipping.exe")
TITLE = "Newera_Handling/Title/Title"
WORLD = "Newera_Handling/WorldMap/WorldMapMain"
QUEST = "Newera_Handling/Scenario/CommonDef/QuestCommon"
BATTLE = "Newera_Handling/Battle/BattleBase"
LEVEL = f"{arena.LUA_ROOT}/{arena.SOURCE}"
ALIAS = f"{arena.LUA_ROOT}/{arena.ARENA}"
SCRIPTS = f"{arena.CONTENT}/LuaScriptBin/Src"
REGISTRY = f"{PROJECT}/AssetRegistry.bin"
OUT = ROOT / "build" / "pvp_lab"
MODES = ("baseline", "alias-short", "alias-long", "registered-pvp", "clone-pvp", "native-turn", "title-smoke", "title-pvp")


def package_hash(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def save_hashes():
    return {
        str(file): package_hash(file)
        for root in paths.save_roots()
        for file in Path(root).glob("*/SaveGames/*.sav")
    }


def inspect():
    with open_pak() as pak:
        registry = pak.read(REGISTRY)
        for name in (arena.SOURCE, arena.ARENA):
            print(f"{name}: {registry.count(name.encode())} native registry string occurrences")
        for root, extension in (("Story", ".umap"), ("WBAsset", ".uasset")):
            package = f"{arena.CONTENT}/Newera/Map/{root}/sq01/{arena.SOURCE}{extension}"
            data = pak.read(package)
            header = uasset_edit.read_summary(data)
            names, _ = uasset_edit.read_names(data, header)
            print(f"{root}: header {len(data)} bytes; {len(names)} names")
            for name, _ in names:
                if "/Game/Newera/Map/" in name and "." not in name:
                    print(f"  {name}")


@contextmanager
def open_pak():
    pak = tspak.Pak(build_mod.GAME_PAK)
    try:
        yield pak
    finally:
        pak.f.close()


def disassemble(pak, target, folder):
    source = folder / (target.rsplit("/", 1)[-1] + ".lua")
    chunk = source.with_suffix(".luac")
    encrypted = pak.read(f"{SCRIPTS}/{target}.lub")
    chunk.write_bytes(lubcrypt.xor(encrypted, lubcrypt.find_offset(encrypted)))
    subprocess.run(["java", "-jar", ROOT / "build/unluac.jar", chunk, "-o", source], check=True)
    return source


def compile_script(pak, original, dest, source, build_dir, stage):
    chunk = build_dir / (dest.rsplit("/", 1)[-1] + ".luac")
    subprocess.run([build_mod.LUAC, "-o", chunk, source], check=True)
    bytecode = chunk.read_bytes()
    if not bytecode.startswith(lubcrypt.HDR):
        raise ValueError("Lua compiler produced an incompatible header")
    old = pak.read(f"{SCRIPTS}/{original}.lub")
    out = stage / f"{SCRIPTS}/{dest}.lub"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(lubcrypt.xor(bytecode, lubcrypt.find_offset(old)))


def trace_prefix(path, tag):
    return f"""function TSModLabTrace(message)
  pcall(function()
    local file = io.open({json.dumps(path.as_posix())}, "ab")
    if file then file:write(message, "\\n"); file:close() end
  end)
end
TSModLabTrace({json.dumps(tag)})
"""

def probe_target(mode):
    if mode == "baseline":
        return arena.SOURCE
    if mode == "title-smoke":
        return "/Game/Newera/Map/TestMap/Battle/BattleUnitTest"
    if mode == "alias-long":
        return f"/Game/Newera/Map/Story/sq01/{arena.ARENA}"
    return arena.ARENA


def build_probe(mode, auto=False, with_fixture=False):
    directory = OUT / mode
    directory.mkdir(parents=True, exist_ok=True)
    if mode == "title-pvp":
        return directory
    stage = directory / ("probe_fixture" if with_fixture else "probe_title")
    stage.mkdir(exist_ok=True)
    with open_pak() as pak:
        title = disassemble(pak, TITLE, directory)
        trace = directory / "trace.txt"
        with title.open("a", encoding="utf-8") as file:
            file.write("\n" + trace_prefix(trace, "title script initialized"))
            if not with_fixture and not mode.endswith("-pvp"):
                file.write(f"local TSModLabTarget = {json.dumps(probe_target(mode))}\n")
                file.write((PVP / "lab/title_probe.lua").read_text(encoding="utf-8"))
                if auto:
                    file.write('''\nlocal probeStarted = false
function TSModLabAutoProbe()
  if probeStarted then return end
  probeStarted = true
  OnOpenTitleStaffRoll()
end
AddEventTrigger("TSModLabAutoProbe", 1, CMP, SysInfo.Get(SysInfo.RESEARCH_START) == 0, {undo = true})
''')
        compile_script(pak, TITLE, TITLE, title, directory, stage)

        if with_fixture:
            for target, hook in ((WORLD, "station_probe.lua"), (QUEST, "quest_probe.lua")):
                source = disassemble(pak, target, directory)
                with source.open("a", encoding="utf-8") as file:
                    file.write("\n" + trace_prefix(trace, hook + " installed"))
                    override = probe_target(mode) if mode.startswith("alias-") else ""
                    file.write(f"local TSModLabOverride = {json.dumps(override)}\n")
                    file.write((PVP / "lab" / hook).read_text(encoding="utf-8"))
                compile_script(pak, target, target, source, directory, stage)

        if mode in ("baseline", "alias-short", "alias-long", "native-turn"):
            destination = LEVEL
            if mode.startswith("alias-"):
                arena.clone_packages(pak, stage)
                destination = ALIAS
            original = disassemble(pak, LEVEL, directory)
            source = directory / "level_probe.lua"
            source.write_text(trace_prefix(trace, "level chunk started") + original.read_text(encoding="utf-8")
                              + '\nTSModLabTrace("level chunk returned")\n', encoding="utf-8")
            compile_script(pak, LEVEL, destination, source, directory, stage)
        if mode == "native-turn":
            original = disassemble(pak, BATTLE, directory)
            with original.open("a", encoding="utf-8") as file:
                file.write("\n" + trace_prefix(trace, "native turn probe installed"))
                file.write((PVP / "lab/native_turn.lua").read_text(encoding="utf-8"))
            compile_script(pak, BATTLE, BATTLE, original, directory, stage)
        if mode == "title-smoke":
            target = "Newera_Handling/Develop/BattleUnitTest"
            source = disassemble(pak, target, directory)
            body = source.read_text(encoding="utf-8")
            source.write_text(trace_prefix(trace, "developer battle Lua started") + body
                              + '\nTSModLabTrace("developer battle Lua loaded")\n', encoding="utf-8")
            compile_script(pak, target, target, source, directory, stage)
    patch = directory / "PvPLab_P.pak"
    subprocess.run([build_mod.REPAK, "pack", "--version", "V11", "--mount-point", "../../../",
                    stage, patch], check=True)
    return directory


def copy_runtime(directory):
    runtime = directory / "runtime"
    runtime.mkdir(exist_ok=True)
    shutil.copytree(GAME / "Engine", runtime / "Engine", dirs_exist_ok=True)
    shutil.copytree(GAME / PROJECT / "Binaries", runtime / PROJECT / "Binaries", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.log", "TSMod*.txt"))
    for entry in (GAME / PROJECT / "Content").iterdir():
        if entry.name == "Paks":
            continue
        if entry.is_dir():
            shutil.copytree(entry, runtime / PROJECT / "Content" / entry.name, dirs_exist_ok=True)
        else:
            shutil.copy2(entry, runtime / PROJECT / "Content" / entry.name)
    existing = runtime / PAKS
    existing.mkdir(parents=True, exist_ok=True)
    vanilla_pak = Path(build_mod.GAME_PAK)
    shared = existing / vanilla_pak.name
    if not shared.exists():
        os.link(vanilla_pak, shared)
    return runtime


def _documents_dir():
    """The real Documents folder; Windows may redirect it away from the user profile."""
    if os.name == "nt":
        import ctypes
        buffer = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0005, None, 0, buffer) == 0:
            return Path(buffer.value)
    return Path.home() / "Documents"


# The installed game may be borderless fullscreen; the lab always opens windowed.
LAB_RESOLUTION_SETTINGS = {
    "ResolutionSizeX": "1280",
    "ResolutionSizeY": "720",
    "LastUserConfirmedResolutionSizeX": "1280",
    "LastUserConfirmedResolutionSizeY": "720",
    "DesiredScreenWidth": "1280",
    "DesiredScreenHeight": "720",
    "LastUserConfirmedDesiredScreenWidth": "1280",
    "LastUserConfirmedDesiredScreenHeight": "720",
}
LAB_WINDOW_SETTINGS = {
    "FullscreenMode": "2",
    "LastConfirmedFullscreenMode": "2",
    "PreferredFullscreenMode": "2",
}


def force_lab_window(settings, seed_resolution=False):
    if not settings.is_file():
        return
    overrides = dict(LAB_WINDOW_SETTINGS)
    if seed_resolution:
        overrides.update(LAB_RESOLUTION_SETTINGS)
    text = settings.read_text(encoding="utf-8", errors="replace")
    for key, value in overrides.items():
        pattern = re.compile(rf"^{re.escape(key)}=[^\r\n]*", re.MULTILINE)
        if pattern.search(text):
            text = pattern.sub(f"{key}={value}", text)
        else:
            text = re.sub(r"(?m)^\[/Script/Engine\.GameUserSettings\]\s*$",
                          lambda match: f"{match.group(0)}\n{key}={value}", text, count=1)
    settings.write_text(text, encoding="utf-8")


# The cooked DefaultGame.ini forbids resizing (bAllowWindowResize=False); Game.ini overrides it.
LAB_GAME_INI = "[/Script/EngineSettings.GeneralProjectSettings]"
LAB_GAME_SETTINGS = (
    "bAllowWindowResize=True",
    "bAllowMaximize=True",
    "bAllowMinimize=True",
    "bUseBorderlessWindow=False",
    "bShouldWindowPreserveAspectRatio=False",
)


def write_lab_game_ini(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
    kept = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            skipping = stripped == LAB_GAME_INI
        if not skipping:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    if kept:
        kept.append("")
    kept.append(LAB_GAME_INI)
    kept.extend(LAB_GAME_SETTINGS)
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def seed_profile_config(user_dir, suffix):
    """Seed a new isolated profile from the installed game; existing settings are kept."""
    candidates = [_documents_dir() / paths.SAVE_TAIL]
    candidates += [Path(root) for root in paths.save_roots()]
    profile = user_dir / f"Steam_{suffix}"
    config = profile / "Config" / "WindowsNoEditor"
    config.mkdir(parents=True, exist_ok=True)
    seeded = False
    for root in candidates:
        source = root / "Config" / "WindowsNoEditor"
        if (source / "GameUserSettings.ini").is_file():
            for entry in source.glob("*.ini"):
                destination = config / entry.name
                if not destination.exists():
                    if entry.name == "GameUserSettings.ini":
                        seeded = True
                    shutil.copy2(entry, destination)
            break
    force_lab_window(config / "GameUserSettings.ini", seeded)
    write_lab_game_ini(config / "Game.ini")
    # The game reads system settings from <profile>\<steamid>\SaveGames, not <profile>\SaveGames.
    for root in candidates:
        for candidate in Path(root).glob("*/SaveGames/TRIANGLE_STRATEGY-SystemData.sav"):
            steam_id = candidate.parent.parent.name
            destination = profile / steam_id / "SaveGames" / candidate.name
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(candidate, destination)


def running_game():
    return subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {SHIPPING.name}", "/FO", "CSV", "/NH"],
        capture_output=True, check=True,
    ).stdout.lstrip().startswith(b'"')


def peer_can_launch():
    command = (
        "Get-CimInstance Win32_Process -Filter "
        f"\"Name = '{SHIPPING.name}'\" | "
        "Select-Object -ExpandProperty ExecutablePath"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", command],
        capture_output=True, text=True, check=True,
    )
    expected = (OUT / "title-pvp" / "runtime" / SHIPPING).resolve()
    paths = [Path(path.strip()).resolve() for path in result.stdout.splitlines() if path.strip()]
    return paths == [expected]


def launch(mode, test_pak, fixture, auto, peer=False, optional_host=False, terrain_bridge=False,
           overheal_bridge=False, status_duration=False, status_write=False, buff_read=False, move_read=False,
           inventory_probe=False, wall_hp_probe=False, trap_read_probe=False, turret_read_probe=False,
           ladder_read_probe=False, turn_preview=False, field_bridges=False):
    if running_game() and (not peer or not peer_can_launch()):
        raise SystemExit("Close Triangle Strategy before starting the lab")
    if mode == "native-turn" and fixture is None:
        raise SystemExit("--fixture is required for the native turn probe")
    if mode.endswith("-pvp") != (test_pak is not None):
        raise SystemExit("--test-pak is required for PvP modes and excluded from map probes")
    directory = OUT / "title-pvp-peer" if peer else build_probe(mode, auto, fixture is not None)
    directory.mkdir(parents=True, exist_ok=True)
    runtime = copy_runtime(directory)
    if test_pak is not None:
        shutil.copy2(test_pak, runtime / PAKS / "TSMod_P.pak")
    (runtime / PAKS / "PvPLab_P.pak").unlink(missing_ok=True)
    if mode != "title-pvp":
        shutil.copy2(directory / "PvPLab_P.pak", runtime / PAKS / "ZZZ_PvPLab_1_P.pak")
    else:
        (runtime / PAKS / "ZZZ_PvPLab_1_P.pak").unlink(missing_ok=True)

    trace = directory / "trace.txt"
    trace.write_text("", encoding="ascii")
    for name in ("TSMod_PvP_trace.txt", "TSMod_TitlePvP.log", "TSMod_TitlePvP.online",
                 "TSMod_TitlePvP.match-options", "TSMod_TitlePvP.match-choice"):
        (runtime / SHIPPING.parent / name).unlink(missing_ok=True)
    user_dir = directory / "profile"
    user_dir.mkdir(exist_ok=True)
    suffix = "PvPLabPeer" if peer else "PvPLab"
    seed_profile_config(user_dir, suffix)
    if fixture is not None:
        users = {sav.parent.parent.name for root in paths.save_roots()
                 for sav in Path(root).glob("*/SaveGames/*.sav")}
        if len(users) != 1:
            raise SystemExit("Cannot identify exactly one local Steam save profile")
        slots = user_dir / "Steam_PvPLab" / users.pop() / "SaveGames"
        slots.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fixture, slots / f"{PROJECT}-SaveData_0.sav")
    (directory / "live_saves_before.json").write_text(json.dumps(save_hashes(), indent=2), encoding="utf-8")
    exe = runtime / SHIPPING
    if (optional_host or terrain_bridge or overheal_bridge or status_duration or buff_read
            or move_read or inventory_probe or wall_hp_probe or trap_read_probe or turret_read_probe
            or ladder_read_probe or turn_preview):
        sys.path.insert(0, str(ROOT / "mods" / "title_pvp"))
        if test_pak is not None:
            # Use the same bridge revision that the packaged room will verify.
            sys.path.insert(0, str(test_pak.resolve().parent))
    combined = terrain_bridge and (
        inventory_probe or overheal_bridge or ((field_bridges or wall_hp_probe) and (status_duration or buff_read))
        or (status_duration and buff_read))
    if optional_host:
        from optional_host import patch_lab_copy
        patch_lab_copy(exe)
    if terrain_bridge:
        from terrain_lab import patch_lab_copy
        patch_lab_copy(exe)
    if overheal_bridge and not combined:
        from overheal_lab import patch_lab_copy
        patch_lab_copy(exe, terrain_bridge=terrain_bridge)
    if status_duration:
        from status_duration_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host, terrain_bridge=terrain_bridge,
                       overheal_bridge=overheal_bridge and not combined)
    if buff_read and not combined:
        from buff_read_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host, write=peer, status_bridge=status_duration,
                       terrain_bridge=terrain_bridge)
    if status_write:
        from status_write_lab import patch_lab_copy
        patch_lab_copy(exe, terrain_bridge=terrain_bridge, overheal_bridge=overheal_bridge and not combined,
                       buff_read=buff_read and not combined)
    if move_read:
        from move_read_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host, buff_read=buff_read)
    if inventory_probe and not combined:
        from inventory_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host, status_bridge=status_duration)
    if wall_hp_probe and not combined:
        from wall_hp_lab import patch_lab_copy
        patch_lab_copy(exe, terrain_bridge=terrain_bridge)
    if trap_read_probe:
        from trap_read_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host)
    if turret_read_probe:
        from turret_read_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host, trap_read=trap_read_probe)
    if ladder_read_probe:
        from ladder_read_lab import patch_lab_copy
        patch_lab_copy(exe, optional_host=optional_host, trap_read=trap_read_probe,
                       turret_read=turret_read_probe)
    if turn_preview:
        from turn_preview_lab import patch_lab_copy
        options = {}
        if status_duration or terrain_bridge or buff_read:
            options = dict(status_bridge=status_duration, terrain_bridge=terrain_bridge,
                           field_objects=wall_hp_probe and not combined, buff_read=buff_read and not combined)
        patch_lab_copy(exe, optional_targeting=optional_host, peer=peer, **options)
    if combined:
        from field_bridge_section import patch_lab_copy
        patch_lab_copy(exe, optional_targeting=optional_host, turn_preview=turn_preview,
                       status_bridge=status_duration, buff_read=buff_read, field_objects=wall_hp_probe,
                       field_bridges=field_bridges, inventory_bridge=inventory_probe,
                       overheal_bridge=overheal_bridge)
    elif field_bridges:
        from field_bridge_section import patch_lab_copy
        patch_lab_copy(exe, optional_targeting=optional_host, turn_preview=turn_preview)
    environment = dict(os.environ, SteamAppId=APP_ID, SteamGameId=APP_ID)
    # The first two switches select an isolated user directory and a separate
    # Saved suffix for the native save-path builder in the Steam executable.
    arguments = [str(exe), f"-UserDir={user_dir}", "-SaveToUserDir", f"-saveddirsuffix={suffix}",
                 "-windowed", "-ResX=1280", "-ResY=720"]
    if mode == "title-pvp":
        # Pass the Engine overrides together, including both viewport sections.
        arguments.append("-ini:Engine:[SystemSettings]:t.IdleWhenNotForeground=0,"
                         "[SystemSettings]:Slate.bAllowThrottling=0,"
                         "[/Script/Newera.NeweraGameViewportClient]:bPauseOnLossOfFocus=False,"
                         "[/Script/Engine.GameViewportClient]:bPauseOnLossOfFocus=False")
    process = subprocess.Popen(
        arguments, cwd=exe.parent, env=environment, creationflags=subprocess.DETACHED_PROCESS,
    )
    print(f"Started lab process {process.pid}: {exe}")
    print(f"Trace: {trace}")


def status(mode):
    directory = OUT / mode
    trace = directory / "trace.txt"
    if trace.is_file():
        print(trace.read_text(encoding="utf-8"))
    for name in ("TSMod_PvP_trace.txt", "TSMod_TitlePvP.log"):
        arena_trace = directory / "runtime" / SHIPPING.parent / name
        if arena_trace.is_file():
            print(arena_trace.read_text(encoding="utf-8"))
    snapshot = directory / "live_saves_before.json"
    if snapshot.is_file():
        changed = json.loads(snapshot.read_text(encoding="utf-8")) != save_hashes()
        print("Live save hashes changed" if changed else "Live save hashes match the snapshot")
        if changed:
            raise SystemExit(1)


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "build", "launch", "status"))
    parser.add_argument("mode", choices=MODES, nargs="?", default="baseline")
    parser.add_argument("--test-pak", type=Path)
    parser.add_argument("--out", type=Path, help="separate lab output directory")
    parser.add_argument("--fixture", type=Path, help="copy a manual save into lab slot 1")
    parser.add_argument("--auto", action="store_true", help="run a map probe automatically from the title")
    parser.add_argument("--peer", action="store_true", help="use the second isolated title PvP runtime")
    parser.add_argument("--optional-host", action="store_true", help="enable native confirmation in the host lab")
    parser.add_argument("--terrain-bridge", action="store_true", help="enable snow melt readback in an isolated PvP lab")
    parser.add_argument("--overheal-bridge", action="store_true", help="enable excess HP in the isolated PvP guest")
    parser.add_argument("--status-duration", action="store_true", help="read native status durations in the PvP lab")
    parser.add_argument("--status-write", action="store_true", help="mirror native statuses in the PvP guest lab")
    parser.add_argument("--buff-read", action="store_true", help="sample original buff durations in title PvP")
    parser.add_argument("--move-read", action="store_true", help="observe native movement flags in an isolated title PvP runtime")
    parser.add_argument("--inventory-probe", action="store_true", help="enable isolated battle inventory readback")
    parser.add_argument("--wall-hp-probe", action="store_true", help="test a native ice wall HP write in the isolated host")
    parser.add_argument("--trap-read-probe", action="store_true", help="observe the native trap manager in isolated title PvP")
    parser.add_argument("--turret-read-probe", action="store_true", help="observe the native turret manager in isolated title PvP")
    parser.add_argument("--ladder-read-probe", action="store_true", help="observe the native ladder manager in isolated title PvP")
    parser.add_argument("--field-bridges", action="store_true", help="install ladder and trap bridges in an isolated title PvP runtime")
    parser.add_argument("--turn-preview", action=argparse.BooleanOptionalAction,
                        help="enable the native action queue in the isolated PvP runtime")
    args = parser.parse_args()
    if args.out is not None:
        OUT = args.out.resolve()
    if args.peer and (args.mode != "title-pvp" or args.action not in ("launch", "status") or args.fixture):
        parser.error("--peer is available for title-pvp launch/status without a fixture")
    if args.optional_host and (args.peer or args.mode != "title-pvp" or args.action != "launch"):
        parser.error("--optional-host requires a title-pvp host launch")
    preview_compatible = (args.mode == "title-pvp" and args.action == "launch"
                          and not any(((args.overheal_bridge or args.inventory_probe) and not args.terrain_bridge, args.move_read,
                                       args.trap_read_probe, args.turret_read_probe, args.ladder_read_probe))
                          and not (args.peer and args.status_duration and not args.status_write)
                          and not (args.wall_hp_probe and not args.terrain_bridge))
    if args.turn_preview and not preview_compatible:
        parser.error("--turn-preview requires a compatible title-pvp launch")
    if args.turn_preview is None and preview_compatible and args.test_pak:
        module = args.test_pak.with_name("turn_preview_lab.py")
        args.turn_preview = module.is_file() and b"TURN_BAR_DEFAULT = True" in module.read_bytes()
    if args.terrain_bridge and (args.mode != "title-pvp" or args.action != "launch"):
        parser.error("--terrain-bridge requires a title-pvp launch")
    if args.field_bridges and (not args.terrain_bridge or args.peer != args.wall_hp_probe
                               or any((args.move_read, args.trap_read_probe,
                                       args.turret_read_probe, args.ladder_read_probe))):
        parser.error("--field-bridges requires terrain and the guest wall bridge")
    if args.overheal_bridge and (not args.peer or args.mode != "title-pvp" or args.action != "launch"):
        parser.error("--overheal-bridge requires a title-pvp guest launch")
    if args.status_duration and (args.mode != "title-pvp" or args.action != "launch"):
        parser.error("--status-duration requires a title-pvp launch")
    if args.status_write and (not args.peer or not args.status_duration):
        parser.error("--status-write requires a peer launch with --status-duration")
    if args.buff_read and (args.mode != "title-pvp" or args.action != "launch"
                          or (args.overheal_bridge and not args.terrain_bridge)):
        parser.error("--buff-read requires a title-pvp launch without overheal patches")
    if args.move_read and (args.mode != "title-pvp" or args.action != "launch"
                          or args.terrain_bridge or args.overheal_bridge or args.status_duration):
        parser.error("--move-read requires a dedicated title-pvp launch")
    if args.inventory_probe and (args.mode != "title-pvp" or args.action != "launch"
                                or args.move_read or ((args.overheal_bridge or args.buff_read) and not args.terrain_bridge)):
        parser.error("--inventory-probe requires a compatible title-pvp launch")
    if args.inventory_probe and args.peer and args.status_duration and not args.status_write:
        parser.error("Combined guest inventory and status bridges require --status-write")
    if args.wall_hp_probe and (args.action != "launch" or args.mode != "title-pvp"
                               or any((args.optional_host, args.move_read,
                                       (args.status_duration or args.buff_read or args.overheal_bridge
                                        or args.inventory_probe) and not args.terrain_bridge))):
        parser.error("--wall-hp-probe requires a dedicated title-pvp launch")
    if (args.trap_read_probe or args.turret_read_probe or args.ladder_read_probe) and (
            args.action != "launch" or args.mode != "title-pvp"
            or any((args.terrain_bridge, args.overheal_bridge, args.status_duration, args.status_write,
                    args.buff_read, args.move_read, args.inventory_probe, args.wall_hp_probe))):
        parser.error("Field manager probes require a dedicated title-pvp launch")
    if args.action == "inspect":
        inspect()
    elif args.action == "build":
        print(build_probe(args.mode, args.auto, args.fixture is not None))
    elif args.action == "launch":
        launch(args.mode, args.test_pak, args.fixture, args.auto, args.peer, args.optional_host, args.terrain_bridge,
               args.overheal_bridge, args.status_duration, args.status_write, args.buff_read, args.move_read,
               args.inventory_probe, wall_hp_probe=args.wall_hp_probe, trap_read_probe=args.trap_read_probe,
               turret_read_probe=args.turret_read_probe, ladder_read_probe=args.ladder_read_probe,
               turn_preview=args.turn_preview, field_bridges=args.field_bridges)
    else:
        status("title-pvp-peer" if args.peer else args.mode)


if __name__ == "__main__":
    main()
