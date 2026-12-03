# 双窗口联机时向非前台游戏窗口补发激活消息，避免引擎暂停失焦窗口。
# 由 start_pvp.ps1 启动和关闭，无需手动运行。
# 只发 WM_ACTIVATEAPP 和 WM_ACTIVATE：WM_SETFOCUS 会重置 Slate 的控件焦点，
# 导致切窗后移动预览和技能菜单消失。补发频率需要足够高，否则失焦窗口仍会暂停。
param(
    [string]$HostExe,
    [string]$GuestExe
)

$executables = @(
    foreach ($path in @($HostExe, $GuestExe)) {
        if ($path) { [IO.Path]::GetFullPath($path) }
    }
)
if ($executables.Count -eq 0) { throw '至少需要一个隔离游戏 EXE 路径' }

Add-Type @"
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;

public class FocusKeeper {
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint f);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);

  public static void Run(string[] executables) {
    IntPtr[] handles = new IntPtr[0];
    int tick = 0;
    while (true) {
      if (tick-- <= 0) {
        tick = 500;  // 每约 1 秒重新解析一次窗口，进程退出后不会一直拿旧句柄。
        var found = new System.Collections.Generic.List<IntPtr>();
        foreach (var p in Process.GetProcessesByName("TRIANGLE_STRATEGY-Win64-Shipping")) {
          using (p) {
            try {
              string path = p.MainModule.FileName;
              if (Array.Exists(executables, exe => String.Equals(path, exe, StringComparison.OrdinalIgnoreCase))) {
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
      // 前台窗口可能是游戏窗口的子窗口，取根窗口再比较。
      IntPtr root = GetAncestor(fg, 2);
      foreach (IntPtr h in handles) {
        if (h != fg && h != root && !IsIconic(h)) {
          PostMessage(h, 0x001C, (IntPtr)1, IntPtr.Zero);  // WM_ACTIVATEAPP (active)
          PostMessage(h, 0x0006, (IntPtr)1, IntPtr.Zero);  // WM_ACTIVATE (WA_ACTIVE)
        }
      }
      Thread.Sleep(2);
    }
  }
}
"@
[FocusKeeper]::Run($executables)
