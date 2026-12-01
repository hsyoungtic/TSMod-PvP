"""Fully scripted dual-end run for the isolated Title PvP lab.

The PAK must come from `build.py --skill-probe`. Both isolated runtimes get the
marker file and their own cast plan. The title chunk enters the PvP match by
itself, the match chunk confirms Ready by itself, and the in-game probe performs
the local casts; the file bridge keeps both engines in sync.
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / "mods/tavern_pvp/lab/lab.py"
HOST_BIN = ROOT / "build/pvp_lab/title-pvp/runtime/TRIANGLE_STRATEGY/Binaries/Win64"
GUEST_BIN = ROOT / "build/pvp_lab/title-pvp-peer/runtime/TRIANGLE_STRATEGY/Binaries/Win64"


def prepare(runtime, plan):
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "TSMod_TitlePvP.skill-probe").write_text("trace\n", encoding="ascii")
    (runtime / "TSMod_TitlePvP.skill-cast").write_text(
        "\n".join("cast " + entry for entry in plan) + ("\n" if plan else ""), encoding="ascii")
    for name in ("TSMod_TitlePvP.request", "TSMod_TitlePvP.txt", "TSMod_TitlePvP.log"):
        (runtime / name).unlink(missing_ok=True)


def launch(pak, extra):
    result = subprocess.run([sys.executable, str(LAB), "launch", "title-pvp",
                             "--test-pak", str(pak), *extra],
                            capture_output=True, text=True)
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    if result.returncode != 0:
        raise SystemExit(f"lab launch failed: {extra}")
    match = re.search(r"Started lab process (\d+)", result.stdout)
    if not match:
        raise SystemExit("could not read the lab pid")
    return int(match.group(1))


def _window(pid):
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    wndproc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [wndproc, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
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
    return (user32, found[0]) if found else (user32, None)


def drive_title(pid):
    """Pick the stock title entry by keyboard, then click to activate it."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32, hwnd = _window(pid)
    if not hwnd:
        return False
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SetProcessDPIAware()
    # UE4 ignores posted input for a background window, so briefly foreground the
    # target window. No global cursor move or global click is performed: every
    # simulated key and click below is posted to this window handle only.
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    current = kernel32.GetCurrentThreadId()
    foreground = user32.GetForegroundWindow()
    foreground_thread = user32.GetWindowThreadProcessId(foreground, None)
    attached = user32.AttachThreadInput(current, foreground_thread, True)
    user32.SetForegroundWindow(hwnd)
    if attached:
        user32.AttachThreadInput(current, foreground_thread, False)
    time.sleep(0.4)
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buffer, 256)
    print(f"title window pid={pid} {buffer.value!r}")

    def tap(vk, scan):
        user32.PostMessageW(hwnd, 0x0100, vk, 1 | (scan << 16))
        time.sleep(0.09)
        user32.PostMessageW(hwnd, 0x0101, vk, 0xC0000001 | (scan << 16))
        time.sleep(0.15)

    def click():
        """Real click at the focused window centre (UE4 ignores posted clicks)."""
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                       wintypes.DWORD, ctypes.c_size_t]
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        user32.SetCursorPos((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
        time.sleep(0.25)
        user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
        time.sleep(0.09)
        user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP

    user32.PostMessageW(hwnd, 0x001C, 1, 0)   # WM_ACTIVATEAPP
    user32.PostMessageW(hwnd, 0x0086, 1, 0)   # WM_NCACTIVATE
    user32.PostMessageW(hwnd, 0x0006, 1, 0)   # WM_ACTIVATE (WA_ACTIVE)
    user32.PostMessageW(hwnd, 0x0007, 0, 0)   # WM_SETFOCUS
    time.sleep(0.2)
    tap(0x0D, 0x1C)
    time.sleep(1.5)
    for _ in range(5):
        tap(0x26, 0x48)
    for _ in range(3):
        tap(0x28, 0x50)
    time.sleep(0.4)
    click()
    return True


def wait_title(pid, request, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if request.exists():
            print(f"title loaded pid={pid}")
            return True
        time.sleep(1)
    print(f"title not ready pid={pid}")
    return False


def wait_entered(pid, log, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if count(log, [r"Title selected"]) > 0:
            print(f"enter: match requested pid={pid}")
            return True
        time.sleep(1)
    print(f"enter: no title selection for pid {pid}")
    return False


def press_enter(pid):
    """Confirm the stock New Game screen that follows the mod title entry."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    wndproc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [wndproc, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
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
    if not found:
        return False
    for _ in range(2):
        user32.PostMessageW(found[0], 0x0100, 0x0D, 1 | (0x1C << 16))
        time.sleep(0.09)
        user32.PostMessageW(found[0], 0x0101, 0x0D, 0xC0000001 | (0x1C << 16))
        time.sleep(0.4)
    return True


def count(log, patterns):
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return sum(len(re.findall(pattern, text)) for pattern in patterns)


def stop(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pak", type=Path, required=True)
    parser.add_argument("--match", type=Path, required=True)
    parser.add_argument("--host-flag", action="append", default=[],
                        help="extra lab launch flag for the host (repeatable)")
    parser.add_argument("--guest-flag", action="append", default=[],
                        help="extra lab launch flag for the guest (repeatable)")
    parser.add_argument("--bridge-flag", action="append", default=[],
                        help="extra steam_game.py flag (repeatable)")
    parser.add_argument("--host-cast", action="append", default=[])
    parser.add_argument("--guest-cast", action="append", default=[])
    parser.add_argument("--enter-seconds", type=float, default=150.0)
    parser.add_argument("--timeout", type=float, default=240.0)
    args = parser.parse_args()

    pak = args.pak.resolve()
    prepare(HOST_BIN, args.host_cast)
    prepare(GUEST_BIN, args.guest_cast)
    host_pid = guest_pid = bridge = None
    try:
        host_pid = launch(pak, ["--optional-host", *args.host_flag])
        guest_pid = launch(pak, ["--peer", *args.guest_flag])
        bridge_log = pak.parent / f"steam-probe-bridge-{int(time.time())}.log"
        bridge_out = open(bridge_log, "w", encoding="utf-8")
        bridge = subprocess.Popen(
            [sys.executable, str(pak.parent / "steam_game.py"), str(args.match.resolve()),
             str(HOST_BIN), str(GUEST_BIN), "--native-attack", "--host-actions",
             "--optional-targets", "--lab-timers", *args.bridge_flag],
            cwd=str(pak.parent), stdout=bridge_out, stderr=subprocess.STDOUT, text=True)
        time.sleep(3)
        if bridge.poll() is not None:
            raise SystemExit("bridge exited early: " + bridge_log.read_text(encoding="utf-8", errors="replace"))
        host_request = HOST_BIN / "TSMod_TitlePvP.request"
        guest_request = GUEST_BIN / "TSMod_TitlePvP.request"
        host_log = HOST_BIN / "TSMod_TitlePvP.log"
        guest_log = GUEST_BIN / "TSMod_TitlePvP.log"
        wait_title(host_pid, host_request, args.enter_seconds)
        wait_title(guest_pid, guest_request, args.enter_seconds)
        time.sleep(8.0)
        for pid, log in ((host_pid, host_log), (guest_pid, guest_log)):
            for _ in range(6):
                drive_title(pid)
                time.sleep(3)
                if count(log, [r"Title selected"]):
                    break
                time.sleep(3)
        wait_entered(host_pid, host_log, args.enter_seconds)
        wait_entered(guest_pid, guest_log, args.enter_seconds)
        for _ in range(3):
            press_enter(host_pid)
            press_enter(guest_pid)
            time.sleep(1.5)
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            ready = (count(host_log, [r"PvP steam skill probe ready seat=1"]) > 0
                     and count(guest_log, [r"PvP steam skill probe ready seat=2"]) > 0)
            done = (count(host_log, [r"PvP steam probe (ok|reject) "]) >= len(args.host_cast)
                    and count(guest_log, [r"PvP steam probe (ok|reject) "]) >= len(args.guest_cast))
            if ready and done:
                time.sleep(5)
                print("probe complete")
                break
            time.sleep(2)
        else:
            print("probe timed out")
        print(f"host log: {host_log}")
        print(f"guest log: {guest_log}")
        print(f"bridge log: {bridge_log}")
        import shutil
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for source, name in ((host_log, "host"), (guest_log, "guest"), (bridge_log, "bridge")):
            try:
                shutil.copy2(source, pak.parent / f"run-{stamp}-{name}.log")
            except OSError:
                pass
        print(f"archived run-{stamp}-*.log in {pak.parent}")
    finally:
        if bridge is not None and bridge.poll() is None:
            bridge.terminate()
            try:
                bridge.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bridge.kill()
        try:
            bridge_out.close()
        except (NameError, ValueError):
            pass
        for pid in (guest_pid, host_pid):
            if pid:
                stop(pid)


if __name__ == "__main__":
    main()
