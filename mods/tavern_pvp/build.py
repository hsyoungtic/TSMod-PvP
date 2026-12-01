"""Build the PvP arena by extending an existing staged TSMod co-op build.

The upstream game provides the Hall sublevels and grid. Generate a distinct
cooked wrapper and grid package locally so no game assets are tracked here.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import build_mod
import lubcrypt
import tspak
import uasset_edit

MOD = Path(__file__).resolve().parent
SOURCE = "sq01_battle_01"
ARENA = "sq01_battle_99"
LUA_ROOT = "Newera_Handling/Scenario/Story/sq01"
CONTENT = "TRIANGLE_STRATEGY/Content"
BATTLE_BASE = "Newera_Handling/Battle/BattleBase"


def clone_packages(pak, stage):
    for folder, extension in (("Story", ".umap"), ("WBAsset", ".uasset")):
        prefix = f"{CONTENT}/Newera/Map/{folder}/sq01"
        src = f"{prefix}/{SOURCE}"
        dst = stage / f"{prefix}/{ARENA}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        header = uasset_edit.rename_names(pak.read(src + extension), {None: [(SOURCE, ARENA)]})
        dst.with_suffix(extension).write_bytes(header)
        exports = pak.read(src + ".uexp")
        dst.with_suffix(".uexp").write_bytes(exports.replace(SOURCE.encode(), ARENA.encode()))


def compile_arena(pak, build, stage):
    compiled = build / "arena.luac"
    subprocess.run([build_mod.LUAC, "-o", compiled, MOD / "src/arena.lua"], check=True)
    raw = compiled.read_bytes()
    if not raw.startswith(lubcrypt.HDR):
        raise ValueError("Lua compiler produced an incompatible header")
    scripts = f"{CONTENT}/LuaScriptBin/Src/{LUA_ROOT}"
    original = pak.read(f"{scripts}/{SOURCE}.lub")
    dest = stage / f"{scripts}/{ARENA}.lub"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(lubcrypt.xor(raw, lubcrypt.find_offset(original)))


def main():
    registered_level = "--registered-level" in sys.argv[1:]
    args = [arg for arg in sys.argv[1:] if arg != "--registered-level"]
    if len(args) != 2:
        raise SystemExit("Usage: py mods/tavern_pvp/build.py <staged co-op build> <new output folder> [--registered-level]")
    base, out = (Path(arg).resolve() for arg in args)
    app_base = base / "src" / f"{BATTLE_BASE}.lua"
    if not app_base.is_file() or not (base / "stage").is_dir():
        raise SystemExit("A complete staged TSMod co-op build is required")
    if out.exists() or out.is_relative_to(base):
        raise SystemExit("The output must be a new folder outside the base build")
    os.chdir(ROOT)
    stage = out / "stage"
    shutil.copytree(base / "stage", stage)
    pak = tspak.Pak(build_mod.GAME_PAK)
    if registered_level:
        target = f"{LUA_ROOT}/{SOURCE}"
        wrapped = out / "arena_registered.lua"
        arena = (MOD / "src/arena.lua").read_text(encoding="utf-8")
        guard = 'if GetCurrentQuestInfoId() == "QUEST_INFO_TSMOD_TAVERN_PVP" then\n'
        wrapped.write_text(guard + arena + "\nend\n", encoding="utf-8")
        build_mod.build_lua(target, str(ROOT / "decompiled" / (target + ".lua")),
                            [str(wrapped)], str(out), str(stage))
    else:
        clone_packages(pak, stage)
        compile_arena(pak, out, stage)

    # Rebuild shared tables from vanilla using both mods' edits. Carry across
    # the other tables and assets directly from the complete staged build.
    _, appends, pvp, _, _, _ = build_mod.collect([str(MOD)])
    if registered_level:
        for edit in pvp:
            if edit.get("field") in ("LevelName", "ScriptName"):
                edit["value"] = SOURCE
    _, _, cut, _, _, _ = build_mod.collect([str(ROOT / "mods/cut_battles")])
    _, _, repair, _, _, _ = build_mod.collect([str(ROOT / "mods/unlock_repair")])
    tables = {edit["table"] for edit in pvp}
    edits = [edit for edit in cut + repair if edit["table"] in tables] + pvp
    build_mod.apply_dt_edits(edits, str(stage))
    build_mod.build_lua(BATTLE_BASE, str(app_base), appends[BATTLE_BASE], str(out), str(stage))
    subprocess.run([build_mod.REPAK, "pack", "--version", "V11", "--mount-point", "../../../",
                    stage, out / "TSMod_P.pak"], check=True)


if __name__ == "__main__":
    main()
