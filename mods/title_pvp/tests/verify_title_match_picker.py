"""Verify the host page, validated selection, and both title launch paths."""
from http.client import HTTPConnection
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

BUILD = Path(sys.argv[1]).resolve()
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BUILD))
from match_picker import MatchPicker
from steam_game import EXE, MATCH_OPTIONS, PROFILE, GameBridge, choose_game_match
from steam_pvp import Host, Match, decode, packet


def request(picker, path, *, action=None, origin=None):
    with_connection = HTTPConnection(picker.host, timeout=3)
    try:
        if action is None:
            with_connection.request("GET", path)
        else:
            with_connection.request("POST", path, json.dumps(action),
                                    {"Origin": origin or picker.origin, "Content-Type": "application/json"})
        response = with_connection.getresponse()
        return response.status, response.read()
    finally:
        with_connection.close()


def verify():
    rules = json.loads((BUILD / "deployment.json").read_bytes())
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        host, guest, saves = [root / name for name in ("host", "guest", "saves")]
        for folder in (host, guest, saves):
            folder.mkdir()
        for folder in (host, guest):
            (folder / EXE).touch()
        expected = json.loads((BUILD / "matches" / "海港对峙.json").read_bytes())
        expected["teams"][0].pop()
        expected["teams"][0][0]["facing"] = "north"
        expected["battle_funds"] = [37, 91]
        (saves / "非对称阵容.json").write_text(json.dumps(expected), encoding="utf-8")
        (saves / "invalid.json").write_text("{}", encoding="ascii")
        def menu():
            assert (host / MATCH_OPTIONS).read_text(encoding="ascii").strip() == "browser"
            assert (guest / MATCH_OPTIONS).read_text(encoding="utf-8").strip() == "waiting"
            assert not (guest / PROFILE).exists()
            status, html = request(picker, picker.route)
            assert status == 200 and b"overflow-y: auto" in html
            status, body = request(picker, picker.route + "state")
            assert status == 200 and b"invalid" not in body
            data = json.loads(body)
            rows = data["rows"]
            selection = next(row for row in rows if row["label"] == "非对称阵容")
            assert [len(team) for team in selection["teams"]] == [2, 3]
            assert sum(row["map"] == selection["map"] for row in rows) == 2
            assert all(row["arena"] in data["boards"] and len(row["deploy"]) == 2 for row in rows)
            assert selection["deploy"][0][0] == ["2:10", "north"]
            action = {"kind": "select", "value": selection["id"]}
            assert request(picker, "/action", action=action)[0] == 403
            assert request(picker, picker.route + "action", action=action, origin="http://other.test")[0] == 403
            assert request(picker, picker.route + "action", action={**action, "value": "999"})[0] == 409
            assert request(picker, picker.route + "action", action=action)[0] == 202
            assert request(picker, picker.route + "action", action=action)[0] == 409

        def make_match(setup):
            return Match(rules, setup, 60, original=True, native=True, host_actions=True, status_bridge=True)

        lobby = 1234567
        with MatchPicker() as picker:
            picker.show = lambda: None
            setup, match = choose_game_match(host, BUILD / "demo-teleport.json", make_match,
                                             picker=picker, rules=rules, directory=saves, guest_dir=guest, pump=menu)
            assert setup == expected
            verify_invite_page(picker, lobby)
        room = Host(match, lobby, {"match": setup})
        room.handle(2, packet(lobby, "1", "ping"))
        received = decode(lobby, room.handle(2, packet(lobby, "2", "setup")))["state"]["match"]
        assert received == expected
        GameBridge(host, rules, setup, lobby, 1, match, native=True)
        GameBridge(guest, rules, received, lobby, 2, match, native=True)
        profiles = [(folder / PROFILE).read_text(encoding="ascii").strip() for folder in (host, guest)]
        assert profiles[0].split()[3:] == profiles[1].split()[3:]
        assert profiles[1].split()[3:6] == ["harbour", "p003,p004", "p001,bow,p005"]
        assert all(not (folder / MATCH_OPTIONS).exists() for folder in (host, guest))

    lua_menu(*profiles, rules["arenas"]["harbour"]["level"])


def verify_invite_page(picker, lobby):
    friend = "76561198012345678"
    picker.update(phase="room", lobby=str(lobby), open=True, inviting=False,
                  friends=[{"id": friend, "name": "好友"}], invite_result="")
    action = {"kind": "invite", "value": friend}
    path = picker.route + "action"
    assert request(picker, path, action={**action, "value": "17"})[0] == 409
    assert request(picker, path, action=action)[0] == 202
    assert picker.take_action() == ("invite", friend)
    assert request(picker, path, action=action)[0] == 409
    picker.update(open=False, inviting=False)
    assert request(picker, path, action=action)[0] == 409


def lua_menu(host, guest, level):
    title = (BUILD / "Title_Title_append.lua").read_text(encoding="utf-8")
    progress = (BUILD / "Progress_Progress_append.lua").read_text(encoding="utf-8")
    script = r"""
local files, launched, opened = {}, 0, nil
local menu, online, request = "TSMod_TitlePvP.match-options", "TSMod_TitlePvP.online", "TSMod_TitlePvP.request"
local host, guest, level = ...
io.open = function(name, mode)
  if mode == "rb" and files[name] then
    return {read = function(_, n) return files[name]:sub(1, n) end, close = function() return true end}
  elseif mode == "wb" or mode == "a" then
    return {write = function(_, s) files[name] = s; return true end, close = function() return true end}
  end
end
OnOpenNewGameUI2 = function() launched = launched + 1 end
OnOpenTitleStaffRoll, OnInit = function() end, function() end
SetSysInfo, SetActionInputMode, SetNewGameDifficulty = function() end, function() end, function() end
SysInfo, TITLE_RESULT = {RESEARCH_START = 0}, {RESTART_TITLE = 1}
OpenLevel = function(value) opened = value end
"""
    script += title + progress
    script += r"""
files[menu] = "browser\n"
DoMessageDialogChoice = function(text)
  if text ~= "Title PvP" then
    assert(text:find("浏览器", 1, true))
    files[online] = host
  end
  return 0
end
OnOpenTitleStaffRoll()
assert(launched == 1 and files[request]:sub(-#host) == host)
OnInit()
assert(opened == level)
files[menu], files[online], opened = "waiting\n", nil, nil
DoMessageDialogChoice = function(text)
  if text ~= "Title PvP" then
    assert(text:find("等待主机", 1, true))
    files[online] = guest
  end
  return 0
end
OnOpenTitleStaffRoll()
assert(launched == 2 and files[request]:sub(-#guest) == guest)
OnInit()
assert(opened == level)
"""
    encoded = ",".join(json.dumps(value, ensure_ascii=False) for value in (host, guest, level))
    run([ROOT / "tools/lua51/lua51.exe", "-"], input=f"(function(...)\n{script}\nend)({encoded})\n".encode(),
        check=True)


if __name__ == "__main__":
    verify()
    print("Both title paths opened the host's saved arena and preserved its asymmetric deployment.")
