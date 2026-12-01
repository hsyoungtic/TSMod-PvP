"""Minimal Windows x64 debugger for native breakpoints on the isolated game EXE.

The x64dbg snapshot lives in D:\\Tools\\x64dbg and is used for manual GUI work.
Its headless variant drops log output, so this script drives the native debug API
directly: launch the target (or attach with --pid), place INT3 breakpoints at
module RVA + base, record registers, and restore the original bytes on exit.

Usage:
  py tools/dbg_probe.py --exe <EXE> --cwd <dir> --bp NAME=RVA [--bp ...]
      [--probe NAME=RVA] [--seconds 30] [--log FILE] [--pid N]
"""
import argparse
import ctypes
import ctypes.wintypes as w
import struct
import sys
import time

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CREATE_PROCESS_DEBUG_EVENT = 3
CREATE_THREAD_DEBUG_EVENT = 2
EXIT_PROCESS_DEBUG_EVENT = 5
LOAD_DLL_DEBUG_EVENT = 6
UNLOAD_DLL_DEBUG_EVENT = 7
OUTPUT_DEBUG_STRING_EVENT = 8
EXCEPTION_DEBUG_EVENT = 1

EXCEPTION_BREAKPOINT = 0x80000003
EXCEPTION_SINGLE_STEP = 0x80000004

DBG_CONTINUE = 0x00010002
DBG_EXCEPTION_NOT_HANDLED = 0x80010001
CONTINUED_CODES = {0x406D1388, 0x40010006, 0x4001000A, 0x4001000B}

CONTEXT_ALL = 0x0010001F
OFF_EFLAGS, OFF_RAX, OFF_RCX, OFF_RDX, OFF_R8, OFF_R9 = 0x44, 0x78, 0x80, 0x88, 0xB8, 0xC0
OFF_RSP, OFF_RIP = 0x98, 0xF8
CONTEXT_SIZE = 0x4D0
PAGE_EXECUTE_READWRITE = 0x40


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR),
                ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD),
                ("dwXSize", w.DWORD), ("dwYSize", w.DWORD), ("dwXCountChars", w.DWORD),
                ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                ("lpReserved2", ctypes.POINTER(ctypes.c_ubyte)), ("hStdInput", w.HANDLE),
                ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]


class EXCEPTION_RECORD(ctypes.Structure):
    _fields_ = [("ExceptionCode", w.DWORD), ("ExceptionFlags", w.DWORD),
                ("ExceptionRecord", ctypes.c_void_p), ("ExceptionAddress", ctypes.c_void_p),
                ("NumberParameters", w.DWORD),
                ("ExceptionInformation", ctypes.c_uint64 * 15)]


class EXCEPTION_DEBUG_INFO(ctypes.Structure):
    _fields_ = [("ExceptionRecord", EXCEPTION_RECORD), ("dwFirstChance", w.DWORD)]


class CREATE_PROCESS_DEBUG_INFO(ctypes.Structure):
    _fields_ = [("hFile", w.HANDLE), ("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                ("lpBaseOfImage", ctypes.c_void_p), ("dwDebugInfoFileOffset", w.DWORD),
                ("nDebugInfoSize", w.DWORD), ("lpThreadLocalBase", ctypes.c_void_p),
                ("lpStartAddress", ctypes.c_void_p), ("lpImageName", ctypes.c_void_p),
                ("fUnicode", w.WORD)]


class LOAD_DLL_DEBUG_INFO(ctypes.Structure):
    _fields_ = [("hFile", w.HANDLE), ("lpBaseOfDll", ctypes.c_void_p),
                ("dwDebugInfoFileOffset", w.DWORD), ("nDebugInfoSize", w.DWORD),
                ("lpImageName", ctypes.c_void_p), ("fUnicode", w.WORD)]


class CREATE_THREAD_DEBUG_INFO(ctypes.Structure):
    _fields_ = [("hThread", w.HANDLE), ("lpThreadLocalBase", ctypes.c_void_p),
                ("lpStartAddress", ctypes.c_void_p)]


class EXIT_THREAD_DEBUG_INFO(ctypes.Structure):
    _fields_ = [("dwExitCode", w.DWORD)]


class EXIT_PROCESS_DEBUG_INFO(ctypes.Structure):
    _fields_ = [("dwExitCode", w.DWORD)]


class OUTPUT_DEBUG_STRING_INFO(ctypes.Structure):
    _fields_ = [("lpDebugStringData", ctypes.c_void_p), ("fUnicode", w.WORD),
                ("nDebugStringLength", w.WORD)]


class RIP_INFO(ctypes.Structure):
    _fields_ = [("dwError", w.DWORD), ("dwType", w.DWORD)]


class _U(ctypes.Union):
    _fields_ = [("Exception", EXCEPTION_DEBUG_INFO),
                ("CreateProcessInfo", CREATE_PROCESS_DEBUG_INFO),
                ("CreateThread", CREATE_THREAD_DEBUG_INFO),
                ("ExitThread", EXIT_THREAD_DEBUG_INFO),
                ("ExitProcess", EXIT_PROCESS_DEBUG_INFO),
                ("LoadDll", LOAD_DLL_DEBUG_INFO),
                ("DebugString", OUTPUT_DEBUG_STRING_INFO),
                ("RipInfo", RIP_INFO),
                ("_pad", ctypes.c_ubyte * 256)]


class DEBUG_EVENT(ctypes.Structure):
    _fields_ = [("dwDebugEventCode", w.DWORD), ("dwProcessId", w.DWORD),
                ("dwThreadId", w.DWORD), ("u", _U)]


kernel32.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                   w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR,
                                   ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)]
kernel32.WaitForDebugEvent.argtypes = [ctypes.POINTER(DEBUG_EVENT), w.DWORD]
kernel32.ContinueDebugEvent.argtypes = [w.DWORD, w.DWORD, w.DWORD]
kernel32.OpenThread.argtypes = [w.DWORD, w.BOOL, w.DWORD]
kernel32.OpenThread.restype = w.HANDLE


def parse_pairs(items):
    result = []
    for item in items or ():
        name, _, value = item.partition("=")
        result.append((name, int(value, 16) if isinstance(value, str) else value))
    return result


class Debugger:
    def __init__(self, exe, cwd, breakpoints, probes, log, pid=None, api_breakpoints=None):
        self.exe, self.cwd, self.log_handle = exe, cwd, log
        self.breakpoints = {name: rva for name, rva in breakpoints}
        self.api_breakpoints = api_breakpoints or []
        self.probes = probes
        self.pid = pid
        self.base = None
        self.process = None
        self.threads = {}
        self.original = {}
        self.hits = {name: 0 for name in self.breakpoints}
        self.pending_step = None
        self.faults = 0
        self.armed = False
        self.attached = pid is not None

    def log(self, text):
        line = time.strftime("%H:%M:%S ") + text
        print(line, flush=True)
        if self.log_handle:
            self.log_handle.write(line + "\n")
            self.log_handle.flush()

    def start(self):
        if self.attached:
            kernel32.DebugActiveProcess(self.pid)
            kernel32.DebugSetProcessKillOnExit(False)
            self.process = kernel32.OpenProcess(0x1F0FFF, False, self.pid)
            self.base = module_base(self.pid, self.exe)
            self.log(f"attach pid={self.pid} base=0x{self.base:X}")
            self.arm()
        else:
            si = STARTUPINFOW()
            si.cb = ctypes.sizeof(si)
            pi = PROCESS_INFORMATION()
            command = ctypes.create_unicode_buffer(self.exe)
            if not kernel32.CreateProcessW(self.exe, command, None, None, False,
                                           0x00000002, None, self.cwd,
                                           ctypes.byref(si), ctypes.byref(pi)):
                raise OSError(ctypes.get_last_error(), "CreateProcessW failed")
            self.process, self.pid = pi.hProcess, pi.dwProcessId
            self.log(f"launch pid={self.pid}")

    def arm(self):
        if self.armed:
            return
        self.armed = True
        for name, rva in self.breakpoints.items():
            self.breakpoints[name] = self.base + rva
            self.log(f"bp {name} rva=0x{rva:X} address=0x{self.base + rva:X}")
        for spec in self.api_breakpoints:
            module, _, symbol = spec.partition("!")
            base, path, _ = next((item for item in modules(self.pid)
                                  if item[1].lower().endswith("\\" + module.lower())
                                  or item[1].lower().endswith("\\" + module.lower() + ".dll")),
                                 (None, None, 0))
            if not base:
                self.log(f"api {spec} module not loaded")
                continue
            rva = export_rva(path, symbol)
            self.breakpoints[spec] = base + rva
            self.log(f"api {spec} rva=0x{rva:X} address=0x{base + rva:X}")
        for name, address in self.breakpoints.items():
            byte = self.read(address, 1)
            self.original[address] = byte
            self.write(address, b"\xCC")
            self.log(f"arm {name} address=0x{address:X} orig={byte.hex()}")
        for name, rva in self.probes:
            address = self.base + rva
            self.log(f"probe {name} rva=0x{rva:X} address=0x{address:X} "
                     f"bytes={self.read(address, 16).hex()}")

    def read(self, address, size):
        buffer = ctypes.create_string_buffer(size)
        done = ctypes.c_size_t()
        kernel32.ReadProcessMemory(self.process, ctypes.c_void_p(address), buffer, size,
                                   ctypes.byref(done))
        return buffer.raw[:done.value]

    def write(self, address, data):
        old = w.DWORD()
        kernel32.VirtualProtectEx(self.process, ctypes.c_void_p(address & ~0xFFF), 0x1000,
                                  PAGE_EXECUTE_READWRITE, ctypes.byref(old))
        done = ctypes.c_size_t()
        kernel32.WriteProcessMemory(self.process, ctypes.c_void_p(address), data, len(data),
                                    ctypes.byref(done))
        kernel32.VirtualProtectEx(self.process, ctypes.c_void_p(address & ~0xFFF), 0x1000,
                                  old, ctypes.byref(w.DWORD()))

    def thread(self, tid):
        if tid not in self.threads:
            self.threads[tid] = kernel32.OpenThread(0x1F03FF, False, tid)
        return self.threads[tid]

    def context(self, tid):
        buffer = ctypes.create_string_buffer(CONTEXT_SIZE)
        struct.pack_into("<I", buffer, 0x30, CONTEXT_ALL)
        if not kernel32.GetThreadContext(self.thread(tid), buffer):
            raise OSError(ctypes.get_last_error(), "GetThreadContext failed")
        return buffer

    def registers(self, tid):
        buffer = self.context(tid)
        return {name: struct.unpack_from("<Q", buffer, offset)[0]
                for name, offset in (("rip", OFF_RIP), ("rax", OFF_RAX), ("rcx", OFF_RCX),
                                     ("rdx", OFF_RDX), ("r8", OFF_R8), ("r9", OFF_R9),
                                     ("rsp", OFF_RSP))}

    def set_registers(self, tid, rip=None, eflags=None):
        buffer = self.context(tid)
        if rip is not None:
            struct.pack_into("<Q", buffer, OFF_RIP, rip)
        if eflags is not None:
            struct.pack_into("<I", buffer, OFF_EFLAGS, eflags)
        kernel32.SetThreadContext(self.thread(tid), buffer)

    def run(self, seconds, max_hits=0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            event = DEBUG_EVENT()
            if not kernel32.WaitForDebugEvent(ctypes.byref(event), 100):
                if self.base:
                    self.arm()
                continue
            code, pid, tid = event.dwDebugEventCode, event.dwProcessId, event.dwThreadId
            status = DBG_CONTINUE
            if code == CREATE_PROCESS_DEBUG_EVENT:
                self.base = event.u.CreateProcessInfo.lpBaseOfImage
                self.threads[tid] = event.u.CreateProcessInfo.hThread
                self.log(f"process base=0x{self.base:X}")
                self.arm()
            elif code == EXIT_PROCESS_DEBUG_EVENT:
                self.log(f"exit code=0x{event.u.ExitProcess.dwExitCode:X}")
                kernel32.ContinueDebugEvent(pid, tid, status)
                return
            elif code == OUTPUT_DEBUG_STRING_EVENT:
                info = event.u.DebugString
                size = (info.nDebugStringLength or 0) * (2 if info.fUnicode else 1)
                data = self.read(info.lpDebugStringData or 0, min(size, 1024))
                if data:
                    text = data.decode("utf-16-le" if info.fUnicode else "mbcs", "replace")
                    self.log(f"dbgstr {text[:400]}")
            elif code == EXCEPTION_DEBUG_EVENT:
                record = event.u.Exception.ExceptionRecord
                first = event.u.Exception.dwFirstChance
                address = record.ExceptionAddress or 0
                if record.ExceptionCode == EXCEPTION_BREAKPOINT and first:
                    name = None
                    target = None
                    if self.base:
                        for candidate in (address, address - 1):
                            name = self.name_at(candidate)
                            if name:
                                target = candidate
                                break
                    if name:
                        self.hit(name, target, tid)
                        self.restore(target)
                        self.set_registers(tid, rip=target, eflags=self.eflags(tid) | 0x100)
                        self.pending_step = target
                    else:
                        self.log(f"breakpoint at 0x{address:X} (system)")
                elif record.ExceptionCode == EXCEPTION_SINGLE_STEP and self.pending_step is not None:
                    self.write(self.pending_step, b"\xCC")
                    self.set_registers(tid, eflags=self.eflags(tid) & ~0x100)
                    self.pending_step = None
                else:
                    if self.faults < 20:
                        self.log(f"exception 0x{record.ExceptionCode:08X} at 0x{address:X} "
                                 f"first={first}")
                    self.faults += 1
                    # MSVC thread naming and debug-string exceptions resume at the raise site.
                    status = (DBG_CONTINUE if record.ExceptionCode in CONTINUED_CODES
                              else DBG_EXCEPTION_NOT_HANDLED)
                if max_hits and sum(self.hits.values()) >= max_hits:
                    self.stop()
                    kernel32.ContinueDebugEvent(pid, tid, status)
                    return
            kernel32.ContinueDebugEvent(pid, tid, status)

    def eflags(self, tid):
        return struct.unpack_from("<I", self.context(tid), OFF_EFLAGS)[0]

    def name_at(self, address):
        for name, value in self.breakpoints.items():
            if value == address:
                return name
        return None

    def hit(self, name, address, tid):
        self.hits[name] = self.hits.get(name, 0) + 1
        regs = self.registers(tid)
        detail = " ".join(f"{key}=0x{value:X}" for key, value in regs.items())
        self.log(f"HIT {name} # {self.hits[name]} address=0x{address:X} {detail}")
        if self.hits[name] <= 3:
            for pointer in ("rcx", "rdx"):
                data = self.read(regs[pointer], 0x40)
                if data:
                    self.log(f"  [{pointer}]=0x{regs[pointer]:X} {data.hex()}")

    def restore(self, address):
        if address in self.original:
            self.write(address, self.original[address])

    def stop(self):
        if getattr(self, "done", False):
            return
        self.done = True
        for address in self.original:
            self.restore(address)
        if self.attached:
            kernel32.DebugActiveProcessStop(self.pid)
            for handle in self.threads.values():
                kernel32.CloseHandle(handle)
        else:
            kernel32.TerminateProcess(self.process, 0)
        self.log(f"stopped hits={self.hits}")


def module_base(pid, exe):
    for base, path, size in modules(pid):
        if path.lower() == exe.lower():
            return base
    raise OSError("module not found: " + exe)


def modules(pid):
    class MODULEENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("th32ModuleID", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("GlblcntUsage", w.DWORD), ("ProccntUsage", w.DWORD),
                    ("modBaseAddr", ctypes.c_void_p), ("modBaseSize", w.DWORD),
                    ("hModule", w.HMODULE), ("szModule", w.WCHAR * 256),
                    ("szExePath", w.WCHAR * 260)]

    result = []
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000008 | 0x00000010, pid)
    entry = MODULEENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    if kernel32.Module32FirstW(snapshot, ctypes.byref(entry)):
        while True:
            result.append((entry.modBaseAddr or 0, entry.szExePath, entry.modBaseSize))
            if not kernel32.Module32NextW(snapshot, ctypes.byref(entry)):
                break
    kernel32.CloseHandle(snapshot)
    return result


def export_rva(path, name):
    import pefile
    image = pefile.PE(path, fast_load=True)
    image.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    export = getattr(image, "DIRECTORY_ENTRY_EXPORT", None)
    for symbol in getattr(export, "symbols", ()):
        if symbol.name and symbol.name.decode() == name:
            return symbol.address
    raise OSError(f"export not found: {name} in {path}")


def main():
    parser = argparse.ArgumentParser(description="native breakpoint probe")
    parser.add_argument("--exe", required=True)
    parser.add_argument("--cwd")
    parser.add_argument("--bp", action="append", default=[], metavar="NAME=RVA")
    parser.add_argument("--bp-api", action="append", default=[], metavar="MODULE!EXPORT")
    parser.add_argument("--probe", action="append", default=[], metavar="NAME=RVA")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--max-hits", type=int, default=0)
    parser.add_argument("--log")
    parser.add_argument("--pid", type=int)
    args = parser.parse_args()
    handle = open(args.log, "w", encoding="utf-8") if args.log else None
    debugger = Debugger(args.exe, args.cwd, parse_pairs(args.bp), parse_pairs(args.probe),
                        handle, args.pid, api_breakpoints=args.bp_api)
    try:
        debugger.start()
        debugger.run(args.seconds, args.max_hits)
    finally:
        debugger.stop()
        if handle:
            handle.close()


if __name__ == "__main__":
    main()
