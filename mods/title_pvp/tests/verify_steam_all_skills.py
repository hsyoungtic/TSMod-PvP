"""Verify the packaged Steam room handshake and accepted-invitation callback."""
import ctypes as c
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from steam_game import ALL_SKILLS_MATCH_OPTIONS, state_line
from steam_native import (
    CallbackMessage, LOBBY_JOIN_REQUESTED, LobbyJoinRequested, MAX_PAYLOAD,
    RICH_PRESENCE_JOIN_REQUESTED, RichPresenceJoinRequested, Steam,
)
from steam_pvp import HERE, Host, Match, all_skills_content, decode, packet


def verify_invite(lobby, rich_presence=False):
    steam = object.__new__(Steam)
    steam.join_requests = []
    steam.lobby = 0
    invitation = LobbyJoinRequested(lobby, 17)
    callbacks = [
        (503, invitation, c.sizeof(invitation)),  # Receipt alone cannot join a lobby.
        (LOBBY_JOIN_REQUESTED, invitation, 1),
    ]
    if rich_presence:
        for connect in (b"+connect_lobby 0", b"+connect_lobby 1 unexpected",
                        f"+connect_lobby {lobby}".encode("ascii")):
            request = RichPresenceJoinRequested(17, connect)
            callbacks.append((RICH_PRESENCE_JOIN_REQUESTED, request, c.sizeof(request)))
    else:
        callbacks.append((LOBBY_JOIN_REQUESTED, invitation, c.sizeof(invitation)))
    expected_releases = [8] * len(callbacks)
    released = []

    def next_callback(pipe, output):
        assert pipe == 8
        if not callbacks:
            return False
        callback, request, size = callbacks[0]
        output._obj.callback = callback
        output._obj.size = size
        output._obj.data = c.addressof(request)
        return True

    def release_callback(pipe):
        callbacks.pop(0)
        released.append(pipe)

    bindings = {
        "ManualDispatch_Init": lambda: None,
        "GetHSteamPipe": lambda: 8,
        "ManualDispatch_RunFrame": lambda pipe: None,
        "ManualDispatch_GetNextCallback": next_callback,
        "ManualDispatch_FreeLastCallback": release_callback,
    }
    steam.bind = lambda name, *_: bindings[name]
    assert steam.wait_for_invite() == lobby
    assert released == expected_releases
    assert c.sizeof(CallbackMessage) == 24


def verify_friend_presence(lobby):
    steam = object.__new__(Steam)
    steam.lobby = lobby
    steam.friend_join = False
    presence = []

    def set_presence(friends, key, connect):
        presence.append((friends, key, connect))
        return True

    bindings = {"SteamFriends_v017": lambda: 23, "ISteamFriends_SetRichPresence": set_presence}
    steam.bind = lambda name, *_: bindings[name]
    for available in (True, True, False, False):
        assert steam.set_friend_join(available)
    assert presence == [(23, b"connect", f"+connect_lobby {lobby}".encode("ascii")),
                        (23, b"connect", None)]


def verify_room(lobby):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        game_dir = root / "Binaries" / "Win64"
        installed = root / "Content" / "Paks" / "TSMod_P.pak"
        installed.parent.mkdir(parents=True)
        shutil.copyfile(HERE / "TitlePvP_P.pak", installed)
        content = all_skills_content(game_dir)
        installed.write_bytes(b"old pak")
        try:
            all_skills_content(game_dir)
        except ValueError:
            pass
        else:
            raise AssertionError("Mismatched installed PAK was accepted")

    rules = json.loads((HERE / "deployment.json").read_bytes())
    setup = json.loads((HERE / "demo-teleport.json").read_bytes())
    setup["teams"][1][0]["unit"] = "p024"  # Wind and rain are enabled for a relevant roster.
    match = Match(rules, setup, 60, original=True, **ALL_SKILLS_MATCH_OPTIONS)
    host = Host(match, lobby, {"match": setup, "all_skills": content})

    def request(kind, action=None, sender=2):
        response = host.handle(sender, packet(lobby, "1", kind, action=action))
        if response is not None:
            assert len(response) <= MAX_PAYLOAD
            return decode(lobby, response)
        return None

    assert request("ping")["kind"] == "pong"
    assert request("setup")["state"]["all_skills"] == content
    assert "error" in request("command", {"action": "ready", "revision": 0})
    assert not match.ready
    assert "error" in request("runtime_ready", {**content, "pak": "different"})
    assert request("runtime_ready", content, sender=3) is None
    assert "error" in request("view")
    assert request("runtime_ready", content)["state"] == {"ready": True}
    assert request("command", {"action": "ready", "revision": 0})["state"]["ready"] == [2]
    match.command(1, {"action": "ready", "revision": 0})
    guest = request("view")["state"]
    assert guest["ready"] == [1, 2]
    for field in ("host_actions", "optional_targets", "ice_test", "terrain_bridge",
                  "overheal_bridge", "status_bridge", "buff_read", "wind_sync", "rain_sync"):
        assert guest[field] is True, field
    assert guest["inventory"] is not None
    assert guest["field_objects"] is not None
    assert state_line("0123456789ab", guest, 0, 0).endswith("\n")


if __name__ == "__main__":
    lobby = 109775242000000000
    verify_invite(lobby)
    verify_invite(lobby, rich_presence=True)
    verify_friend_presence(lobby)
    verify_room(lobby)
    print("Steam callback, full-skill setup, PAK checks, Ready and guest IPC passed.")
