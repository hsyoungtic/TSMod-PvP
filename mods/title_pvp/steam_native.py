"""Windows Steamworks flat bindings for the Steamv151 DLL shipped with Triangle Strategy."""
import ctypes as c
import os
from pathlib import Path
import time

APP_ID = 1850510
CHANNEL = 49
MAX_PAYLOAD = 50_000
P, I, U32, U64, B = c.c_void_p, c.c_int, c.c_uint32, c.c_uint64, c.c_bool
DLL = Path("Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll")


class Identity(c.Structure):
    _fields_ = [("type", I), ("size", I), ("storage", U64 * 16)]


class MessageHead(c.Structure):
    _fields_ = [("data", P), ("size", I), ("connection", U32), ("peer", Identity)]


class LobbyCreated(c.Structure):
    _fields_ = [("result", I), ("lobby", U64)]


class LobbyEntered(c.Structure):
    _fields_ = [("lobby", U64), ("permissions", U32), ("locked", B), ("response", U32)]


def find_dll():
    for path in (*Path.cwd().parents, Path.cwd(), *Path(__file__).resolve().parents):
        if (path / DLL).is_file():
            return path / DLL
    raise RuntimeError("Steamworks DLL not found. Pass --dll or start from the game folder.")


class Steam:
    def __init__(self, dll):
        if os.name != "nt" or c.sizeof(P) != 8:
            raise RuntimeError("This bridge requires 64-bit Windows Python.")
        if c.sizeof(Identity) != 136 or MessageHead.peer.offset != 16:
            raise RuntimeError("Unexpected Steam networking ABI.")
        os.environ.update(SteamAppId=str(APP_ID), SteamGameId=str(APP_ID))
        self.dll = c.CDLL(str(dll.resolve()))
        self.lobby = 0
        self.peer_ids = set()
        self.initialized = False

    def bind(self, name, returns, *args):
        function = getattr(self.dll, "SteamAPI_" + name)
        function.restype = returns
        function.argtypes = args
        return function

    def __enter__(self):
        if not self.bind("Init", B)():
            raise RuntimeError("SteamAPI_Init failed. Start Steam with a licensed account.")
        self.initialized = True
        try:
            self.mm = self.bind("SteamMatchmaking_v009", P)()
            self.net = self.bind("SteamNetworkingMessages_SteamAPI_v002", P)()
            self.utils = self.bind("SteamUtils_v010", P)()
            user = self.bind("SteamUser_v021", P)()
            if not all((self.mm, self.net, self.utils, user)):
                raise RuntimeError("Required Steam interfaces unavailable")
            if self.bind("ISteamUtils_GetAppID", U32, P)(self.utils) != APP_ID:
                raise RuntimeError("Unexpected Steam App ID")
            self.user = self.bind("ISteamUser_GetSteamID", U64, P)(user)
            self.callbacks = self.bind("RunCallbacks", None)
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        if self.lobby:
            for peer in self.peer_ids:
                self.bind("ISteamNetworkingMessages_CloseSessionWithUser", B, P, P)(
                    self.net, c.byref(self.identity(peer)))
            self.bind("ISteamMatchmaking_LeaveLobby", None, P, U64)(self.mm, self.lobby)
        if self.initialized:
            self.bind("Shutdown", None)()
            self.initialized = False

    def call_result(self, handle, event, callback):
        if not handle:
            raise RuntimeError("Steam rejected the lobby request")
        finished = self.bind("ISteamUtils_IsAPICallCompleted", B, P, U64, c.POINTER(B))
        get = self.bind("ISteamUtils_GetAPICallResult", B, P, U64, P, I, I, c.POINTER(B))
        failed = B()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            self.callbacks()
            if finished(self.utils, handle, c.byref(failed)):
                if not get(self.utils, handle, c.byref(event), c.sizeof(event), callback, c.byref(failed)) or failed.value:
                    raise RuntimeError("Steam lobby callback failed")
                return event
            time.sleep(0.05)
        raise RuntimeError("Steam lobby request timed out")

    def create(self):
        handle = self.bind("ISteamMatchmaking_CreateLobby", U64, P, I, I)(self.mm, 1, 2)
        event = self.call_result(handle, LobbyCreated(), 513)
        if event.result != 1 or not event.lobby:
            raise RuntimeError(f"CreateLobby failed with Steam result {event.result}")
        self.lobby = event.lobby
        if not self.bind("ISteamMatchmaking_SetLobbyData", B, P, U64, c.c_char_p, c.c_char_p)(
            self.mm, self.lobby, b"tsmod-pvp", b"1"
        ):
            raise RuntimeError("Could not mark the Steam lobby")
        return self.lobby

    def join(self, lobby):
        handle = self.bind("ISteamMatchmaking_JoinLobby", U64, P, U64)(self.mm, lobby)
        event = self.call_result(handle, LobbyEntered(), 504)
        if event.response != 1 or event.lobby != lobby:
            raise RuntimeError(f"JoinLobby failed with Steam response {event.response}")
        self.lobby = event.lobby
        marker = self.bind("ISteamMatchmaking_GetLobbyData", c.c_char_p, P, U64, c.c_char_p)
        if marker(self.mm, self.lobby, b"tsmod-pvp") != b"1":
            raise RuntimeError("Lobby is not a compatible TSMod PvP lobby")
        owner = self.bind("ISteamMatchmaking_GetLobbyOwner", U64, P, U64)(self.mm, self.lobby)
        if not owner or owner == self.user:
            raise RuntimeError("Host and guest must use different Steam accounts")
        return owner

    def peers(self):
        self.callbacks()
        count = self.bind("ISteamMatchmaking_GetNumLobbyMembers", I, P, U64)(self.mm, self.lobby)
        get = self.bind("ISteamMatchmaking_GetLobbyMemberByIndex", U64, P, U64, I)
        peers = {get(self.mm, self.lobby, index) for index in range(count)} - {0, self.user}
        close = self.bind("ISteamNetworkingMessages_CloseSessionWithUser", B, P, P)
        for peer in self.peer_ids - peers:
            close(self.net, c.byref(self.identity(peer)))
        self.peer_ids = peers
        accept = self.bind("ISteamNetworkingMessages_AcceptSessionWithUser", B, P, P)
        for peer in peers:
            accept(self.net, c.byref(self.identity(peer)))
        return peers

    def identity(self, peer):
        identity = Identity()
        self.bind("SteamNetworkingIdentity_SetSteamID64", None, P, U64)(c.byref(identity), peer)
        return identity

    def send(self, peer, data):
        if not 0 < len(data) <= MAX_PAYLOAD or peer not in self.peer_ids:
            raise RuntimeError("Steam peer is absent or message size is invalid")
        send = self.bind("ISteamNetworkingMessages_SendMessageToUser", I, P, P, P, U32, I, I)
        result = send(self.net, c.byref(self.identity(peer)), data, len(data), 8 | 32, CHANNEL)
        if result != 1:
            raise RuntimeError(f"Steam send returned {result}")

    def receive(self):
        receive = self.bind("ISteamNetworkingMessages_ReceiveMessagesOnChannel", I, P, I, P, I)
        release = self.bind("SteamNetworkingMessage_t_Release", None, P)
        get_id = self.bind("SteamNetworkingIdentity_GetSteamID64", U64, P)
        messages = (P * 16)()
        total = receive(self.net, CHANNEL, messages, len(messages))
        received = []
        for pointer in messages[:max(total, 0)]:
            try:
                head = c.cast(pointer, c.POINTER(MessageHead)).contents
                peer = get_id(c.byref(head.peer))
                if peer in self.peer_ids and head.data and 0 < head.size <= MAX_PAYLOAD:
                    received.append((peer, c.string_at(head.data, head.size)))
            finally:
                release(pointer)
        return received
