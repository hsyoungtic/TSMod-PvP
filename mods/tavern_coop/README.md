# 酒馆模拟战合作

适用版本为 Steam Windows 版《三角战略》v1.1.0。进入酒馆的任一原版模拟战并开始战斗。在首个可操作回合选择 **Co-op**，然后选择 2、3 或 4 人。选择 **Solo** 可单人完成该场战斗。

首个可操作单位分给玩家 1，其余已部署单位按内部单位名排序后轮流分配。战斗中新加入的可操作单位接在分配序列末尾。轮到另一位玩家时，游戏会弹出 **Player N - take control**。由提示中的玩家确认并操作，其他玩家等待交接。部署、移动、技能、敌方行动和结算均走原游戏流程。加载战斗存档后可重新选择人数，单位归属会重新分配。合作提示目前为英文。

本地玩家可以轮流使用同一套键鼠或手柄。远程玩家可以用 Parsec 连接运行游戏的 Windows 主机，并按同样的提示交接操作。若游戏只识别一只手柄，可由房主按需向玩家授予键鼠输入权限。所有玩家共享主机的画面、输入和战斗状态，归属提示由玩家自行遵守。

- [Parsec 主机和输入权限](https://support.parsec.app/hc/en-us/articles/32381747079572-Hosting-and-Permissions)

## 构建

遵照仓库根目录 README 准备本机游戏脚本和构建工具。将 `mods/tavern_coop` 放在 TSMod 全量构建命令的模块列表末尾，生成并安装一个合并后的 `TSMod_P.pak`。它包含原 TSMod 的战斗脚本和合作钩子。若希望只运行该功能，可以单独构建。

```powershell
py tools/build_mod.py mods/tavern_coop --out build/tavern_coop_standalone
```

独立包和合并包二选一。两者都包含相同的战斗脚本路径。关闭游戏后将选定的包放到 `TRIANGLE_STRATEGY/Content/Paks`。原 TSMod 存档应使用合并包。

全量构建还会读取游戏包的文件清单。Windows 下可以生成清单并将构建日志设为 UTF-8。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$gamePak = py -c "import sys; sys.path.insert(0, 'tools'); import paths; print(paths.game_pak())"
py tools/tspak.py list $gamePak > pak_filelist.txt
```
