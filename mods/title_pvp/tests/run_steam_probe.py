"""Fully scripted dual-end run for the isolated Title PvP lab.

The PAK must come from `build.py --skill-probe`. Both isolated runtimes get the
marker file and their own cast plan. The runner can drive the title and Ready
menus or wait for the operator. The file bridge keeps both engines in sync
while the focus keeper lets both isolated windows advance in the background.
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / "mods/tavern_pvp/lab/lab.py"
FOCUS_KEEPER = LAB.with_name("focus_keepalive.ps1")
BIN = Path("runtime/TRIANGLE_STRATEGY/Binaries/Win64")
EXE = "TRIANGLE_STRATEGY-Win64-Shipping.exe"


def prepare(runtime, plan, finish_match=False):
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "TSMod_TitlePvP.skill-probe").write_text("trace\n", encoding="ascii")
    lines = ["cast " + entry for entry in plan]
    if finish_match:
        lines.append("finish")
    (runtime / "TSMod_TitlePvP.skill-cast").write_text(
        "".join(line + "\n" for line in lines), encoding="ascii")
    for name in ("TSMod_TitlePvP.request", "TSMod_TitlePvP.txt", "TSMod_TitlePvP.log"):
        (runtime / name).unlink(missing_ok=True)


def launch(pak, directory, extra):
    result = subprocess.run([sys.executable, str(LAB), "launch", "title-pvp",
                             "--test-pak", str(pak), "--out", str(directory), *extra],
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
    return sum(len(re.findall(pattern, text, re.MULTILINE)) for pattern in patterns)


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
    parser.add_argument("--finish-match", action="store_true", help="continue combat to a natural result")
    parser.add_argument("--until-guest", metavar="REGEX",
                        help="continue until the guest log matches this pattern")
    parser.add_argument("--until-host", metavar="REGEX",
                        help="continue until the host log matches this pattern")
    parser.add_argument("--enter-seconds", type=float, default=150.0)
    parser.add_argument("--manual-enter", action="store_true", help="wait for the operator to enter both battles")
    parser.add_argument("--timeout", type=float, default=240.0)
    args = parser.parse_args()
    for seat, pattern in (("host", args.until_host), ("guest", args.until_guest)):
        if not pattern:
            continue
        try:
            re.compile(pattern)
        except re.error as error:
            parser.error(f"--until-{seat}: {error}")

    pak = args.pak.resolve()
    lab_out = pak.parent / f"steam-probe-{time.time_ns()}" / "pvp_lab"
    host_bin, guest_bin = (lab_out / name / BIN for name in ("title-pvp", "title-pvp-peer"))
    prepare(host_bin, args.host_cast, args.finish_match)
    prepare(guest_bin, args.guest_cast, args.finish_match)
    host_pid = guest_pid = bridge = keeper = None
    try:
        host_pid = launch(pak, lab_out, ["--optional-host", *args.host_flag])
        guest_pid = launch(pak, lab_out, ["--peer", *args.guest_flag])
        keeper = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(FOCUS_KEEPER),
             "-HostExe", str(host_bin / EXE), "-GuestExe", str(guest_bin / EXE)],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        bridge_log = pak.parent / f"steam-probe-bridge-{int(time.time())}.log"
        bridge_out = open(bridge_log, "w", encoding="utf-8")
        bridge = subprocess.Popen(
            [sys.executable, str(pak.parent / "steam_game.py"), str(args.match.resolve()),
             str(host_bin), str(guest_bin), "--native-attack", "--host-actions",
             "--optional-targets", "--lab-timers", *args.bridge_flag],
            cwd=str(pak.parent), stdout=bridge_out, stderr=subprocess.STDOUT, text=True)
        time.sleep(3)
        if bridge.poll() is not None:
            raise SystemExit("bridge exited early: " + bridge_log.read_text(encoding="utf-8", errors="replace"))
        if keeper.poll() is not None:
            raise SystemExit(f"focus keeper exited early: {keeper.returncode}")
        host_request = host_bin / "TSMod_TitlePvP.request"
        guest_request = guest_bin / "TSMod_TitlePvP.request"
        host_log = host_bin / "TSMod_TitlePvP.log"
        guest_log = guest_bin / "TSMod_TitlePvP.log"
        wait_title(host_pid, host_request, args.enter_seconds)
        wait_title(guest_pid, guest_request, args.enter_seconds)
        if args.manual_enter:
            print("Both clients are launched. Enter Custom PvP on both clients.", flush=True)
        else:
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
        if not args.manual_enter:
            for _ in range(3):
                press_enter(host_pid)
                press_enter(guest_pid)
                time.sleep(1.5)
        deadline = time.time() + args.timeout
        ready = completed = rejected = False
        while time.time() < deadline:
            if keeper.poll() is not None or bridge.poll() is not None:
                print(f"probe service exited: focus keeper={keeper.poll()} bridge={bridge.poll()}")
                break
            if any(count(log, [r"Steam PvP: bridge disconnected"]) for log in (host_log, guest_log)):
                print("game lost its connection to the file bridge")
                break
            ready = (count(host_log, [r"PvP steam skill probe ready seat=1"]) > 0
                     and count(guest_log, [r"PvP steam skill probe ready seat=2"]) > 0)
            if ready and not all(count(log, [rf"PvP steam skill probe ready seat={seat} plan={size}$"])
                                 for log, seat, size in ((host_log, 1, len(args.host_cast)),
                                                         (guest_log, 2, len(args.guest_cast)))):
                print("a client loaded a different number of casts than requested")
                break
            patterns = [r"PvP steam probe (ok|reject|skipped) "]
            done = (count(host_log, patterns) >= len(args.host_cast)
                    and count(guest_log, patterns) >= len(args.guest_cast))
            rejected = any(count(log, [r"PvP steam probe (reject|skipped) "]) for log in (host_log, guest_log))
            ended = all(count(log, [r"Steam PvP: (Victory|Defeat|Draw)"]) for log in (host_log, guest_log))
            if args.until_host or args.until_guest:
                completed = all(not pattern or count(log, [pattern]) > 0 for log, pattern in (
                    (host_log, args.until_host), (guest_log, args.until_guest)))
            else:
                completed = ended if args.finish_match else done
            if rejected:
                print("a scripted cast was rejected or skipped")
                break
            if ready and completed:
                time.sleep(5)
                print("probe complete")
                break
            if ended:
                print("match ended before the cast plan completed")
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
        if rejected or not (ready and completed):
            raise SystemExit("both clients did not complete the probe")
    finally:
        for process in (keeper, bridge):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
        try:
            bridge_out.close()
        except (NameError, ValueError):
            pass
        for pid in (guest_pid, host_pid):
            if pid:
                stop(pid)


if __name__ == "__main__":
    main()
