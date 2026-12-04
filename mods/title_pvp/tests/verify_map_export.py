"""Compare every generated map cell against the installed game's battle grid."""

import json
from pathlib import Path
import subprocess
import sys

MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path[:0] = [str(MOD), str(ROOT / "tools")]

import build_mod
import dtparse
import tspak
import wbmap
from field_objects import read_objects
from sync_match import Match


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    title = (folder / "Title_Title_append.lua").read_text(encoding="utf-8")
    maps = next(line for line in title.splitlines() if line.startswith("local prices, fighters, maps = "))
    lua = maps + """
for name, map in pairs(maps) do
  for cell in pairs(map.battlefield) do print(name .. " " .. cell) end
end
"""
    result = subprocess.run([ROOT / "tools/lua51/lua51.exe", "-"], input=lua.encode("utf-8"),
                            check=True, capture_output=True)
    lua_cells = set(result.stdout.decode("ascii").splitlines())

    pak = tspak.Pak(build_mod.GAME_PAK)
    try:
        for name, arena in rules["arenas"].items():
            path = "TRIANGLE_STRATEGY/Content/Newera/Map/Common/" + arena["asset"]
            umap, uexp = pak.read(path + ".umap"), pak.read(path + ".uexp")
            _, imports, exports, _ = dtparse.read_exports(umap)
            block_classes = {-i for i, entry in enumerate(imports, 1) if entry[3] == "BP_BaseBlock_C"}
            native_count = sum(entry["cls"] in block_classes for entry in exports)
            stock = wbmap.load_bytes(umap, uexp, strict=True)
            board = {f"{x}:{y}": height for (x, y), (_, height) in stock.items()}
            assert len(board) == native_count > 0, name
            assert rules["battlefield"][name] == board, name
            legacy = {f"{x}:{y}": height for (x, y), (kind, height) in stock.items()
                      if kind in arena["terrain"]}
            assert rules["legacy_battlefield"][name] == legacy, name
            for zone in rules["maps"][name]:
                assert set(zone) <= legacy.keys(), name
            assert {cell for cell in lua_cells if cell.startswith(name + " ")} == {
                f"{name} {cell}" for cell in board
            }, name
            print(f"{name}: {len(board)} stock blocks verified in the room and Lua map")
    finally:
        pak.f.close()

    salt = rules["arenas"]["salt"]
    setup = {"version": rules["version"], "map": "salt",
             "teams": [[{"unit": unit, "cell": f"{x}:{y}", "facing": direction.lower()}]
                       for unit, [(x, y), *_], direction in
                       zip(("p024", "sword"), salt["positions"], salt["directions"], strict=True)]}
    room = Match(rules, setup, 60, original=True, native=True, host_actions=True,
                 ice_test=True, terrain_bridge=True, rain_sync=True, field_objects=True)
    missed = {"17:18", "16:19"}
    assert missed <= room.board.keys() and missed.isdisjoint(room.simulation_board)
    _, changes = room.split_reactions("native@R:W17:18;W16:19")
    room.apply_reactions(changes)
    assert room.puddles == missed
    objects = read_objects("T1:trap:BATTLE_TRAP_SPRING:1-1:16:19:0:1:0", room.units, room.board)
    assert objects["T1"].cell == "16:19"
    print("Previously omitted salt cells are representable in terrain and field-object receipts.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
