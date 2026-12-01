# PvP 加载测试台

测试台使用同一份 Steam 游戏的独立运行目录。首次启动时复制引擎和可执行文件，在同一卷为原版大包建立硬链接，并将测试包放到副本内的 Paks。启动需要 Steam 已运行。测试期间关闭正式游戏以及其他测试实例。

游戏使用该测试目录下的独立存档。可通过 `--fixture` 将一份手动存档复制到测试副本的第 1 槽。请使用已解锁酒馆、能在世界地图打开驻扎所的存档。进入驻扎所会自动打开酒馆菜单，可以直接选择战斗。测试菜单只在带样本存档的副本中使用。

从 TSMod 仓库根目录运行。下列命令使用已安装在本地构建目录的 Python、Java、unluac、Lua 5.1 编译器和 repak。

```powershell
py mods/tavern_pvp/lab/lab.py inspect
py mods/tavern_pvp/lab/lab.py launch baseline --auto
py mods/tavern_pvp/lab/lab.py status baseline
```

| 模式 | 目的 |
| --- | --- |
| `baseline` | 原版关卡与原版 Lua 对照组 |
| `alias-short` | 将原版内容复制到新关卡名，用短名称加载 |
| `alias-long` | 同一新关卡，用完整的 Unreal 包路径加载 |
| `registered-pvp` | 已注册关卡上的 PvP 脚本，用于单独排查玩法 |
| `clone-pvp` | 新关卡和 PvP 脚本一起测试 |

前三个模式默认将标题画面的「制作人员表」作为快速探针，`--auto` 会在标题初始化时直接发起加载。这种探针跳过酒馆和存档状态，只能确认请求已发出。若要复现实际游戏流程，请传入 `--fixture`，在自动打开的酒馆菜单中选择「基础练习」。两种 alias 模式会在实际酒馆调用中替换目标地图和脚本名。

```powershell
py mods/tavern_pvp/lab/lab.py launch alias-long --fixture 'D:/path/to/manual-save.sav'
py mods/tavern_pvp/lab/lab.py status alias-long
```

PvP 模式需要加上 `--test-pak <对应的合并包>`。从酒馆选「双旗竞技场（双人对战）」。

```powershell
py mods/tavern_pvp/lab/lab.py launch registered-pvp --test-pak build/tavern_pvp_registered/TSMod_P.pak --fixture 'D:/path/to/manual-save.sav'
py mods/tavern_pvp/lab/lab.py status registered-pvp
```

`status` 会显示测试日志和正式存档的哈希比对。各模式在 `build/pvp_lab/<模式>` 下保留独立的 `profile`、`runtime`、`trace.txt`。若日志只有 `OpenLevel returned`，只能说明引擎接受了这次 Lua 调用。看到 `level chunk started` 才能确认目标关卡 Lua 已开始执行。

## 本机复现记录

- 原版资源注册表能找到 `sq01_battle_01`，没有 `sq01_battle_99`。这只能确认新包名未经原版烹制注册。
- 标题探针中，原版短名称和新包短名称均返回 `OpenLevel returned`，两次都没有记录目标关卡 Lua 开始执行。标题探针缺少真实模拟战上下文，无法凭这两次运行判断加载停在哪一层。
- 用独立存档从酒馆运行 `registered-pvp` 后，日志确认新任务打开了原版关卡、执行了竞技场 Lua，并走完六个单位的生成调用。随后在战斗准备界面出现 UE4 空地址读取崩溃。这个复现可用来检查部署预览和正式战斗的单位创建是否需要分别处理。
- 本机已在测试副本中看到只出现样本存档的第 1 槽。启动与复现后的正式存档哈希一致。

## 原生回合探针

```powershell
py mods/tavern_pvp/lab/lab.py launch native-turn --fixture 'D:/path/to/manual-save.sav'
py mods/tavern_pvp/lab/lab.py status native-turn
```

进酒馆选「基础练习」，按原版流程开始战斗。探针安排现成的敌方剑兵 SWD1 优先行动，并在它首次行动时切换阵营和玩家回合类型。测试用原版指令处理器，日志记录阵营、AI 类型、指令面板及伤害事件。这个试验只覆盖单进程内的单位接管。
