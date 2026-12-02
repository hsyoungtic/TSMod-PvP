"""Exercise saved team sizes through Python and the generated game configuration."""
import json
from pathlib import Path
from subprocess import run
import sys

MOD = Path(__file__).resolve().parents[1]
ROOT = MOD.parents[1]
sys.path.insert(0, str(MOD))

from build import lua
from match_rules import game_profile, validate_match
from steam_game import state_line
from sync_match import Match


def verify(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    assert rules["max_units"] == 9 and rules["draft_max_units"] == 3
    zones = rules["maps"]["hall"]
    roster = [
        [dict(unit="sword", cell=cell, facing="north") for cell in zone[:9]]
        for zone in zones
    ]
    cases = []
    for first in range(1, 10):
        for second in range(1, 10):
            setup = dict(version=rules["version"], map="hall",
                         teams=[roster[0][:first], roster[1][:second]])
            profile = game_profile(rules, setup)
            cases.append([first, second, profile.rstrip("\n")])
            room = Match(rules, setup, 60, original=True, native=True, host_actions=True)
            for seat in (1, 2):
                room.command(seat, dict(revision=room.revision, action="ready", target=None))
            active = f"2-{second}"
            units = ";".join(f"{key}:{unit['hp']}:{unit['tp']}:{unit['cell']}:{unit['facing']}"
                             for key, unit in room.units.items())
            room.command(1, dict(revision=room.revision, action="engine_next", target=f"{active}@{units}"))
            snapshot = state_line("0123456789ab", room.view(2), 0, 0)
            assert len(room.units) == first + second
            assert room.active == active
            assert f"1-{first}," in snapshot and f"2-{second}," in snapshot

    invalid = dict(setup, teams=[roster[0] + [dict(unit="sword", cell=zones[0][9], facing="north")],
                                 roster[1]])
    for bad in (invalid, dict(setup, teams=[[], roster[1]])):
        try:
            validate_match(rules, bad)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted an out-of-range saved team")

    title = (folder / "Title_Title_append.lua").read_text(encoding="utf-8")
    config, marker, _ = title.partition("local credits = ")
    assert marker
    checks = r"""
local request
io.open = function(name, mode)
  assert(name == requestFile and mode == "rb")
  return {read = function(_, size) return request:sub(1, size) end, close = function() end}
end
for _, case in ipairs(cases) do
  request = launchKey .. " steam-native 0123456789ab 2 " .. case[3] .. "\n"
  local setup = assert(readLaunch(), request)
  assert(#setup.teams[1] == case[1] and #setup.teams[2] == case[2])
  assert(#setup.positions[1] == case[1] and #setup.positions[2] == case[2])
  assert(#setup.facing[1] == case[1] and #setup.facing[2] == case[2] and setup.seat == 2)
end
assert(#request > 256)
request = request .. string.rep("x", 512)
assert(not readLaunch())
assert(parseRequest("hall sword sword,bow"))
assert(not parseRequest("hall sword,sword,sword,sword bow"))
assert(not parseRequest("hall sword,sword,sword,sword,sword,sword,sword,sword,sword,sword bow"))
end
"""
    run([ROOT / "tools/lua51/lua51.exe", "-"], check=True,
        input=(config + "local cases = " + lua(cases) + "\n" + checks).encode("utf-8"))
    print("All 81 Hall roster size pairs passed saved-profile loading, Ready, native handoff, and guest snapshots.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
