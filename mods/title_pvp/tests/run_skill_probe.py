"""Prepare and launch an isolated offline host that scripts skill casts.

The built PAK must come from `build.py --skill-probe`. Marker files are written
into the isolated runtime, the title menu is driven into the PvP match, and the
probe casts every listed skill without any user input.
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / "mods/tavern_pvp/lab/lab.py"
RUNTIME = ROOT / "build/pvp_lab/title-pvp/runtime/TRIANGLE_STRATEGY/Binaries/Win64"

DEPLOYMENT = ("hall p001,p023,p029 p015,p025,sword "
              "9:15,10:15,11:15 9:7,10:7,11:7 north,north,north south,south,south")
CASTS = [
    "1-1 BATTLE_ABILITY_COVER_P001 10:15",
    "1-2 BATTLE_ABILITY_COVER 9:15",
    "1-2 BATTLE_ABILITY_GUARDIAN 10:15",
    "1-3 BATTLE_ABILITY_TIME_BREAK 9:7",
    "2-1 BATTLE_ABILITY_DOUBLE_TURN 9:7",
    "2-2 BATTLE_ABILITY_GOLD_RUSH 9:15",
    "2-2 BATTLE_ABILITY_WHISPER 10:15",
]


def latest_pak():
    candidates = sorted((ROOT / "build").glob("*/TitlePvP_P.pak"),
                        key=lambda path: path.stat().st_mtime, reverse=True)
    if not candidates:
        raise SystemExit("no TitlePvP_P.pak found; build with --skill-probe first")
    return candidates[0]


def auto_enter(pid, request, delay):
    """Drive the native title menu to the PvP item and confirm it.

    Enter reveals the menu (it does not confirm), Up clamps to "New Game", three
    Downs reach "Custom PvP / Credits", then a real click confirms the highlighted
    item. The probe build suppresses the per-turn "take control" dialog.
    """
    if sys.platform != "win32":
        print("auto-enter skipped: not Windows")
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.SetProcessDPIAware()
    wndproc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [wndproc, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.DWORD, ctypes.c_size_t]
    user32.GetForegroundWindow.restype = wintypes.HWND
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def find_window():
        found = []

        def callback(hwnd, _lparam):
            wpid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if (wpid.value == pid and user32.IsWindowVisible(hwnd)
                    and user32.GetWindowTextLengthW(hwnd) > 0):
                found.append(hwnd)
                return False
            return True

        user32.EnumWindows(wndproc(callback), 0)
        return found[0] if found else None

    def focus(hwnd):
        if user32.GetForegroundWindow() == hwnd:
            return
        current = kernel32.GetCurrentThreadId()
        foreground = user32.GetForegroundWindow()
        foreground_thread = user32.GetWindowThreadProcessId(foreground, None)
        attached = user32.AttachThreadInput(current, foreground_thread, True)
        user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)
        if attached:
            user32.AttachThreadInput(current, foreground_thread, False)
        time.sleep(0.3)

    def tap(vk, scan):
        down = 1 | (scan << 16)
        user32.PostMessageW(hwnd, 0x0100, vk, down)
        time.sleep(0.09)
        user32.PostMessageW(hwnd, 0x0101, vk, 0xC0000000 | down)
        time.sleep(0.15)

    def click_center(down=0x0002, up=0x0004):
        focus(hwnd)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        x = (rect.left + rect.right) // 2
        y = (rect.top + rect.bottom) // 2
        user32.SetCursorPos(x, y)
        time.sleep(0.25)
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.09)
        user32.mouse_event(up, 0, 0, 0, 0)

    deadline = time.time() + 120
    hwnd = None
    while time.time() < deadline:
        hwnd = find_window()
        if hwnd:
            break
        time.sleep(1)
    if not hwnd:
        print(f"auto-enter: no window for pid {pid}")
        return False

    title_deadline = time.time() + delay
    while time.time() < title_deadline and not request.exists():
        time.sleep(0.5)
    time.sleep(2.0)
    print(f"auto-enter: window {hwnd:#x}, title loaded={request.exists()}")
    click_center(0x0008, 0x0010)  # Dismiss the single-window update notice.

    def navigate():
        tap(0x0D, 0x1C)      # Enter reveals the title menu
        time.sleep(1.5)
        for _ in range(5):
            tap(0x26, 0x48)  # Up clamps to "New Game"
        for _ in range(3):
            tap(0x28, 0x50)  # Down to "Custom PvP / Credits"
        time.sleep(0.4)
        click_center()       # confirm the menu item
        time.sleep(2.5)
        click_center()       # confirm "Play PvP"

    for attempt in range(3):
        navigate()
        for _ in range(20):
            if request.exists() and request.stat().st_size > 0:
                print(f"auto-enter: match request written (attempt {attempt + 1})")
                return True
            time.sleep(0.5)
        print(f"auto-enter: no request after attempt {attempt + 1}, retrying")
    print("auto-enter: could not confirm entry")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pak", type=Path, help="probe build PAK (default: newest)")
    parser.add_argument("--deployment", default=DEPLOYMENT)
    parser.add_argument("--cast", action="append", dest="casts",
                        help='repeatable "side-slot SKILL x:y" entry')
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--no-auto-enter", dest="auto_enter", action="store_false",
                        help="launch without driving the title menu")
    parser.add_argument("--enter-delay", type=float, default=30.0,
                        help="seconds to wait for the title before navigating")
    args = parser.parse_args()

    runtime = RUNTIME
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "TSMod_TitlePvP.txt").write_text(args.deployment + "\n", encoding="ascii")
    (runtime / "TSMod_TitlePvP.skill-probe").write_text("trace\n", encoding="ascii")
    casts = args.casts or CASTS
    (runtime / "TSMod_TitlePvP.skill-cast").write_text(
        "\n".join("cast " + cast for cast in casts) + "\n", encoding="ascii")
    print(f"prepared {runtime}")

    if args.prepare_only:
        return
    request = runtime / "TSMod_TitlePvP.request"
    try:
        request.unlink()
    except FileNotFoundError:
        pass
    pak = (args.pak or latest_pak()).resolve()
    result = subprocess.run([sys.executable, str(LAB), "launch", "title-pvp",
                             "--test-pak", str(pak)],
                            capture_output=True, text=True)
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    if args.auto_enter:
        match = re.search(r"Started lab process (\d+)", result.stdout)
        if match:
            auto_enter(int(match.group(1)), request, args.enter_delay)
        else:
            print("auto-enter skipped: could not read lab pid")
    print(f"log: {runtime / 'TSMod_TitlePvP.log'}")


if __name__ == "__main__":
    main()
