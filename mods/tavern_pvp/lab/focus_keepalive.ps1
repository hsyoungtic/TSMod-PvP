# 双窗口联机时持续向非前台游戏窗口补发焦点消息，避免引擎暂停失焦窗口。
# 由 start_pvp.ps1 启动和关闭，无需手动运行。
param(
    [Parameter(Mandatory)][string]$HostExe,
    [Parameter(Mandatory)][string]$GuestExe
)

Add-Type @"
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;

public class FocusKeeper {
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("winmm.dll")] static extern uint timeBeginPeriod(uint p);

  public static void Run(string hostExe, string guestExe) {
    timeBeginPeriod(1);
    IntPtr[] handles = new IntPtr[2];
    int tick = 0;
    while (true) {
      if (tick-- <= 0) {
        tick = 250;
        var found = new System.Collections.Generic.List<IntPtr>();
        foreach (var p in Process.GetProcessesByName("TRIANGLE_STRATEGY-Win64-Shipping")) {
          using (p) {
            try {
              string path = p.MainModule.FileName;
              if (String.Equals(path, hostExe, StringComparison.OrdinalIgnoreCase) ||
                  String.Equals(path, guestExe, StringComparison.OrdinalIgnoreCase)) {
                IntPtr h = p.MainWindowHandle;
                if (h != IntPtr.Zero) found.Add(h);
              }
            } catch (InvalidOperationException) {
              // A game can exit between process discovery and the path lookup.
            } catch (System.ComponentModel.Win32Exception) {
              // Ignore processes whose executable path is unavailable.
            }
          }
        }
        handles = found.ToArray();
      }
      IntPtr fg = GetForegroundWindow();
      foreach (IntPtr h in handles) {
        if (h != fg) {
          PostMessage(h, 0x001C, (IntPtr)1, IntPtr.Zero);   // WM_ACTIVATEAPP
          PostMessage(h, 0x0006, (IntPtr)1, IntPtr.Zero);   // WM_ACTIVATE
          PostMessage(h, 0x0007, IntPtr.Zero, IntPtr.Zero); // WM_SETFOCUS
        }
      }
      Thread.Sleep(2);
    }
  }
}
"@
[FocusKeeper]::Run([IO.Path]::GetFullPath($HostExe), [IO.Path]::GetFullPath($GuestExe))
