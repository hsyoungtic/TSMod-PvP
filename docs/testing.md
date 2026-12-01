# 构建和验证

## 环境和原版资源

当前为 Windows x64，使用 64 位 Python 3.11+（本机通过 `py`），Lua 5.1 解释器 `tools/lua51/lua51.exe`、编译器 `tools/lua51/luac5.1.exe`、`tools/repak/repak.exe`。原版资源工具依赖 `pycryptodome`，逆向脚本和 EXE 断言需要 `pefile`、`capstone`。Java + unluac 只在补充原版 Lua 时需要。第三方程序、本机安装文件和输出目录是本地依赖。可通过 `TS_PAKS_DIR` 或 `tools/local_paths.json` 指向原安装的 Content/Paks。

缺原版 Lua 时，从自己安装的游戏提取。以下 PowerShell 运行于仓库根，假设 repo 在游戏安装目录内，unluac 在 `build/unluac.jar`。游戏目录不同可修改 `$gamePak`。

```powershell
$gamePak = '../TRIANGLE_STRATEGY/Content/Paks/TRIANGLE_STRATEGY-WindowsNoEditor.pak'
py tools/tspak.py extract $gamePak extracted_lub LuaScriptBin
$lubRoot = 'extracted_lub/TRIANGLE_STRATEGY/Content/LuaScriptBin/Src'
$targets = @(
  'Title/Title', 'Progress/Progress', 'Battle/BattleBase',
  'Scenario/Story/sq01/sq01_battle_01', 'Scenario/Story/ms01_x01/ms01_x01_battle_01',
  'Scenario/Story/ms03_x03/ms03_x03_battle_01', 'Scenario/Story/ms04_x05/ms04_x05_battle_01'
)
foreach ($target in $targets) {
  $relative = "Newera_Handling/$target"
  $source = "decompiled/$relative.lua"
  New-Item -ItemType Directory -Force (Split-Path $source) | Out-Null
  py tools/lubcrypt.py dec "$lubRoot/$relative.lub" build/tsmod-handoff.luac
  if ($LASTEXITCODE -ne 0) { throw "Decrypt failed for $relative" }
  java -jar build/unluac.jar build/tsmod-handoff.luac | Set-Content -Encoding utf8NoBOM $source
  if ($LASTEXITCODE -ne 0) { throw "Decompile failed for $relative" }
}
```

使用 PowerShell 7 的 `utf8NoBOM`。现有工作区已具备这些文件。只使用对应版本的 .lub 和反编译源。替换原 Lua 时，构建复用原 .lub 的密钥偏移。标题可回退到 `build/Title.lua`，其他目标要求同名 decompiled 路径。

## 构建和版本

```powershell
py mods/title_pvp/build.py build/title_pvp_next
py mods/title_pvp/build.py build/title_pvp_stage_check --keep-stage
py tools/verify_stage.py build/title_pvp_stage_check
```

每次使用新的输出目录。构建会先验证两份 `GOP_Text_Common`，打包后再逐项核对 PAK 内的路径和 SHA-256。两项验证均通过后默认删除 `stage/`。加 `--keep-stage` 可保留打包输入，供手动对照。验证失败会留下暂存用于诊断。正常生成 11 个打包文件，包括 7 个 Lua。输出目录还包含 `deployment.json`、Python 启动器和样例阵容。P020 已进入常规阵容，Springboard 仍关闭。用新目录加 `--effects-probe` 构建时启用离线诊断钩子和额外地图格记录。

| 目录 | 可复现结论 |
| --- | --- |
| `build/title_pvp_pending_observe` | 最新已部署隔离包。SHA-256 `7f3d760a91e04f18ec7461edfdec6f82c57e05810b3fcabbb9f3f5b7d0613456`。等待功能已自动，双窗口启动过，尚未实测该功能。 |
| `build/title_pvp_handoff_audit` | 本次由实际源重新打包且通过检查，PAK SHA-256 `9550555d2d8902d133992abff3cf42eb4d32837c0e860f908c9c4154718a16cc`。未部署和未启动。 |
| `build/title_pvp_fixed_map_v2` / `title_pvp_fixed_map` | 新版客机空格中转自动验证 / 旧版主机交换实机。 |
| `build/title_pvp_optional_online` | Teleport 隔离双端实机通过，后续可移动和攻击。 |
| `build/title_pvp_interrupt_rotation_probe` | 离线原生回调与陷阱预览诊断包。 |
| 其他版本和 ZIP | 历史产物。较新的文件日期不代表源码版本和测试覆盖。 |

历史构建的 `stage/` 已清理。手动运行 `verify_stage.py` 时使用带 `--keep-stage` 的新构建。

## 场地单位接口验证

### 钢铁陷阱、弹簧陷阱、云梯、炮塔和诱饵

原版接口采样使用 `build/title_pvp_field_interfaces_lab` 和 [街区阵容](test-fixtures/demo-field-interfaces.json)。用 `--effects-probe` 构建，在隔离 Win64 目录导入阵容并将 `TSMod_TitlePvP.effects-probe` 写为 `trace`。通过 `py -B -X utf8 mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak build/title_pvp_field_interfaces_lab/TitlePvP_P.pak --trap-read-probe` 启动。从标题菜单选择「自定义对战 / 制作人员」，再选「Play PvP」。首轮在同一窗口操作两队，使用原版技能和回合流程。

| 场景 | 核对原版结果 |
| --- | --- |
| 路德鲁夫放钢铁陷阱，延斯放弹簧陷阱并确认朝向。用对方剑兵走过已放陷阱的中间格 | 按坐标核对安放、方向、所属方、安放者和移除。核对预约落点与实际停点、受伤或击退、能否继续行动，以及回合交接。 |
| 延斯放两种云梯并分别走通原本不可直接通行的高差边。同型改放后重试旧边和另一种梯 | 记录原版施放目标、移动预约和实际落点。原版移动高亮、攀爬演出和实走共同确认连边，地点可从 `18:3 → 18:2` 附近挑选。 |
| 延斯在敌方附近部署炮塔并推进回合，在另一格重复部署 | 对照原版单位和机关枚举、炮塔所属方、旧塔清理、自动射击来源和受击单位 HP。 |
| 碧可蕾塔施放诱饵、换位、在别处再次施放 | 对照诱饵单位标识、所属方、格占用、朝向、HP、碧可蕾塔和诱饵的换位坐标，以及旧诱饵退出情况。 |

日志位于隔离 Win64 目录的 `TSMod_TitlePvP.log`。过滤 `PvP trap read`、`PvP field lab` 和 `decoys`。陷阱 EXE 桥只读取原版管理器并校验指定安放者。运行 `verify_trap_read_probe.py`、`verify_field_ladder_turret_probe.py` 和 `verify_effects_probe.py` 可复核桥及 Lua 桩。正式联网目录暂维持七招关闭，双端启用还需验证主机执行与客机镜像。

首版街区日志归档于 `build/title_pvp_field_interfaces_lab/run-street-20261201-115551`。钢铁陷阱登记在 `15:23`，读到朝向、阵营及安放者，后续原版对剑兵返回检测 1、激活 0。诱饵登记在 `15:1`，HP 309，稍后自行移动到 `16:1`。换位时碧可蕾塔从 `17:2` 移到 `16:1`，诱饵移到 `17:2`，两端原版占格一致。云梯 1 在 `13:4`、云梯 2 在 `13:5` 均成功施放并扣 2 TP，施放云梯 1 后延斯从高度 18 的 `14:4` 走到高度 26 的 `13:4`。炮塔在 `16:2` 成功施放并扣 4 TP，首版读回未识别出单位。

大厅复测使用 [大厅阵容](test-fixtures/demo-field-interfaces-hall.json)，日志归档于 `build/title_pvp_field_interfaces_lab_v4/run-hall-20261201-120612`。弹簧陷阱在 `8:12` 登记，朝向 3，扣 1 TP。对方剑兵走到该格，随后原版激活返回 1，激活结束后管理器查不到该陷阱。尚未记录中间格触发或击退终点的原生回报。炮塔在 `9:10` 登记为 `UNIT_MASTER_OBJ_TURRET`，HP 511、原版队伍 4。原版序列确认炮塔射击使延斯 HP 536→450、对方剑兵 HP 522→424。两次射击均发生在单窗口隔离局。

大厅开场通过 `decoycycle 8:15` 独立探测客机写入候选。首轮 `SpawnUnit` 生成 50 HP 的诱饵，`SwapUnitPosition` 在这个脱离技能选择的入口未改变格子，`DestroyActor` 清除枚举与占格。修正版 `build/title_pvp_field_interfaces_lab_v5/run-hall-20261201-121124` 实机以 `LevelUpToTargetLevel` 对齐 309 HP，利用空闲格做中转，将诱饵由 `8:15` 换到 `7:15`，再复原并删除。原版读回四步均成功。

炮塔替换用 [街区单挑阵容](test-fixtures/demo-turret-replacement.json)、`build/title_pvp_turret_replacement` 和启动参数 `--turret-read-probe`。在隔离 Win64 目录写 `TSMod_TitlePvP.turret-test` 一行 `refill`，仅本地诊断的延斯回合补足 4 TP，炮塔使用原版计数。实测在 `17:1 → 17:2 → 17:0` 连续部署，原版登记 ID 依次为 168476、169816、167691。两次替换前旧塔均还有余量，替换后管理器各只保留一个记录，新塔计数为 0。射击后读到方向约 −45°。见 `build/title_pvp_turret_replacement/run-street-20261201-121625`。

常规构建通过 73 条结算和 93 条准入契约。隔离版额外通过陷阱和炮塔读桥、Win64 指令桩和 Lua 回归。

云梯读桥使用 `build/title_pvp_ladder_interface_lab`、同一街区单挑阵容和启动参数 `--ladder-read-probe`。它可与 `--trap-read-probe`、`--turret-read-probe` 同开。街区实测先放云梯 1（`15:2 → 15:3`，高度 24→18），再放云梯 2（`14:4 → 13:4`，18→26）。重放云梯 1 到 `14:3 → 14:2` 后，原版登记用新 ID 替换旧梯，云梯 2 保留原 ID 和端点。读桥另记录本地 warp ID，旧连边撤销仍需用原版路径验证。见 `build/title_pvp_ladder_interface_lab/run-street-20261201-122324`。

同版另有一次性隔离命令 `movecycle x:y`，供陷阱路径对照。它要求当前玩家单位、原版空消息、异格目标。原版预订确认后执行一次寻路并记录预约坐标、实际落点和 `IS_MOVE_END_WITH_TRAP`。日志 `settlement=pending` 表示此命令尚未执行路径中断后的击退、滑伤、死亡或回合交接。只在专门隔离场景用该命令。

### 冰墙

`build/title_pvp_field_object_verified` 将冰墙纳入双席位完整有限状态模型。冰墙专项 260 次转移检查覆盖主客发起、仅主机结算、2 TP、横纵三段、双桥缺失、非法坐标或来源、缺失回报、双端快照和交接清理。另有房间与 Lua 专项验证墙段受损、销毁、解除阻挡和原版索引读回。完整技能基线通过 73 条结算与 93 条准入契约。原版接口审查还覆盖钢铁陷阱、弹簧陷阱、两种云梯、自动炮塔、诱饵出动、诱饵换位。它们需要新增管理器或单位适配器，当前目录继续关闭。

由仓库根构建常规包，再运行 `py -B -X utf8 mods/title_pvp/tests/verify_field_objects.py build/title_pvp_field_objects_checked`。回归覆盖主机权限、无效回报拒绝、墙格阻挡、创建、更新、移除、文件 IPC 与 Lua 客机读回。新版 `--effects-probe` 离线包记录原版地图机关的模板、位置、HP 变化和原版陷阱检查及激活返回值，跳过选向用的 `GHOST_TRAP`。正式陷阱管理器及双端踩格结算仍待实机验证。

大厅单窗口原版探针使用 `build/title_pvp_field_objects_probe_checked`，日志与阵容归档在 `run-hall-20261201-101945`。克伦蒂在 `9:12` 对横排施放冰墙，原版序列 55 扣 2 TP，`8:12`、`9:12`、`10:12` 同时结冰并各生成 50 HP 的地图机关。剑兵攻击 `10:12`，该段 HP 50→0，随即进入下一单位回合。原版 `GetUnitGopId` 对这些机关返回空值，机关枚举名为 `UNIT_MASTER_OBJ_ICE_ROCK` 或其数字后缀。二次施放时可复用该枚举名，联网对象身份需要区分不同批次。延斯使用序列 169 在 `11:9` 和 `11:10` 放置弹簧陷阱，两次均确认朝向并扣 1 TP。剑兵踩格后原版 `CheckTrapOnMap` 和 `CheckAndActivationTrapOnMap` 均返回 1，随后进入路德鲁夫回合。此次记录属于单窗口原版证据。

冰墙镜像探针包为 `build/title_pvp_wall_mirror_probe`。隔离大厅开启 `TSMod_TitlePvP.effects-probe` 后，在同一 Win64 目录写入 `TSMod_TitlePvP.effects-replay` 一行 `wallcycle 10:12`。进入首个玩家回合时自动执行创建、将 HP 50 调整至 25、移除。每一步等待原版地图机关枚举、格占用和 actor 读回一致；日志各有一条 `PvP effects wall mirror`。只有实机通过后才将此适配器用于客机实时同步。

单窗口大厅实测归档在 `build/title_pvp_wall_mirror_probe/run-hall-20261201-103702`。首个玩家回合由克伦蒂触发探针。创建读回通过，`TSMOD_WALL_PROBE` 在 `10:12` 登记为原版地图机关并占用该格，HP 为 50。HP 50→25 的读回超时，当时 actor 仍有效且占用该格，日志未输出实际 HP。移除读回通过，actor、机关枚举及占用记录均已清除。原版同局继续交接给吉拉。客机实时同步仍待独立确认机关 HP 写入与双端读回。

复测包 `build/title_pvp_wall_hp_probe` 沿用同一阵容和 `wallcycle 10:12`。创建读回通过后调用一次 `AddHP(name, -25)`，记录调用、实际 HP、朝向和占格。只有原版机关读回仍为 50 HP 且朝向一致时，才再调用一次 `ApplyDamage(name, 25)`，最后独立验证清理。Lua 桩已覆盖扣血成功、无变化、HP 变为其他值以及创建失败。

单窗口复测归档在 `build/title_pvp_wall_hp_probe/run-hall-20261201-105051`。冰墙创建后读回 50 HP、朝向 0、占用 `10:12`。`AddHP(-25)` 和 `ApplyDamage(25)` 均返回 `nil`，调用后原版读回仍为 50 HP、朝向 0，格占用也未变化。随后移除通过，原版正常交接给吉拉。下一轮验证机关属性的原版 HP 写入。

用同一 PAK 和阵容启动 `py -B -X utf8 mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak build/title_pvp_wall_hp_probe/TitlePvP_P.pak --wall-hp-probe`，可验证机关属性的写入路径。该隔离启动选项只将诊断墙 `TSMOD_WALL_PROBE` 的 `AddHP(-25)` 调用转到机关属性写入，要求属性虚表匹配且当前 HP 为 50。日志仍以 `AddHP` 标识这次 Lua 调用，实际 HP、朝向和占格由原版读回。补丁的 stock 哈希、反向还原和 Win64 桩已验证，覆盖普通调用分流、未知属性类型拒绝、50→25 单次写入和共享引用平衡。

原版机关 HP 写入的单窗口实测归档在 `build/title_pvp_wall_hp_probe/run-native-hall-20261201-105536`。`10:12` 创建时读回 50 HP，经过机关解析和 `DDA4C0` 写入后读回 25 HP，朝向 0 和占格一致。移除后 actor 无效、格占用为空且机关索引已清除。隔离补丁 EXE 的 SHA-256 为 `d1d5b8d7256c430ff10d6a1a477128ac6a786122e002da92d3bda711b83f8e5d`。该证据覆盖一段墙的单次非致死写入和移除。多墙、任意有效 HP 及联网交接仍需验证。

同轮用户报告部分单位缺少移动预测高亮。离线标题对战在进入原版移动模式前清除并刷新活动单位的可达格，覆盖双方换阵营及重新进入选格。修正版为 `build/title_pvp_field_objects_move_refresh`，Lua 桩验证两席位刷新调用顺序、场地机关不触发刷新。同一大厅复测中，克伦蒂移动至 `9:12` 后对 `9:11` 施放冰墙，原版在 `8:11` 和 `10:11` 生成各 50 HP 的墙段。用户确认冰墙格不可落脚。此前缺少移动高亮的具体单位及其画面恢复情况尚待确认。日志归档在 `build/title_pvp_field_objects_move_refresh/run-hall-20261201-102527`。

大厅双端首次冰墙实测归档在 `build/title_pvp_ice_wall_live/run-hall-20261201-111854`。房间 `2444bbe195e6` 中，克伦蒂从 `9:13` 向 `9:11` 施放，扣 2 TP。客机 rev 11 读回三段 50 HP 冰墙，随后 rev 16 和 24 分别读回两席剑兵击破的 `10:11` 与 `9:11`。主机实际移动到 `9:11`，客机 rev 31 读回位置。剩余的 `8:11` 在交接时移除，客机 rev 34 读回空快照。用户另报告上回合拆墙后某个原址仍无法落脚，旧日志未定位该次尝试。

旧墙格复测包 `build/title_pvp_ice_wall_move_fix` 让客机确认机关与格占用移除后再同步单位位置。两端在墙格布局变化后的第一次移动选择前等待原版范围刷新，并记录旧墙格的房间可达性与原版占用。房间和 Lua 回归验证拆墙后恢复可达、占用读回、刷新早于移动输入。实机归档在 `build/title_pvp_ice_wall_move_fix/run-hall-177080b80d77`。主机剑兵击破 `10:12`，客机弓兵后续落脚并在 rev 26 待机。客机剑兵击破 `9:12`，主机克伦蒂在 rev 33 落脚。两次均由双端读回相同坐标，剩余墙段在 rev 36 交接移除。

## 双端本地回环

冰墙大厅可用 `pwsh -File .\start_pvp.ps1 -Pak build/title_pvp_ice_wall_move_fix/TitlePvP_P.pak -Match docs/test-fixtures/demo-ice-wall.json -IceWalls` 启动。双方进入 `Load Steam match` 并各点 Ready。该模式为双方启用地形桥，并验证客机的机关 HP 补丁。

使用 `pwsh -File .\start_pvp.ps1` 启动隔离主客机和本地文件桥。默认使用 `build/title_pvp_ready_handoff/TitlePvP_P.pak` 及同目录的 `demo-teleport.json`。可用 `-Pak` 指定其他构建，或用 `-NoBridge` 仅启动两个游戏窗口。文件桥运行在当前终端。按 Ctrl+C 结束文件桥及其焦点辅助进程。

Ready 回归在主客两席模拟库存或状态尚未读回、首次提交失败以及提交后收到滞后的大厅快照。主机交接回归验证满血单位的 HP 上限修正，以及受伤单位和越界读值的拒绝。启动脚本和失焦行为本批完成静态检查，待双端游戏复核。

强制状态大厅首次用 `lab.py launch` 逐端启动，两个进程虽带引擎失焦配置，切窗仍会暂停。通过 `start_pvp.ps1 -Pak build/title_pvp_forced_status/TitlePvP_P.pak -Match docs/test-fixtures/demo-forced-status.json -StatusBridge` 重开后，焦点辅助、双游戏和文件桥同时运行，用户确认切窗恢复正常。辅助仅匹配两个隔离 EXE 路径。启动器优先从构建目录加载同版桥补丁。复测记录在 `build/title_pvp_forced_status/focus-run-20261201-102953`。

关闭正式游戏和旧测试实例，确认同目录没有旧 Python 桥正在写同一 IPC。启动 Steam。先主机后客机：

```powershell
$pack = 'build/title_pvp_pending_observe'
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak "$pack/TitlePvP_P.pak" --optional-host
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak "$pack/TitlePvP_P.pak" --peer
$hostRuntime = 'build/pvp_lab/title-pvp/runtime/TRIANGLE_STRATEGY/Binaries/Win64'
$guestRuntime = 'build/pvp_lab/title-pvp-peer/runtime/TRIANGLE_STRATEGY/Binaries/Win64'
py "$pack/steam_game.py" "$pack/demo-teleport.json" $hostRuntime $guestRuntime --native-attack --host-actions --optional-targets --lab-timers
```

两个窗口经「自定义对战」进入，同一个 profile 架构下可提示「Load Steam match」，各点 Ready。等待客机 Quahaug 用「空间扭曲之言」选友方剑兵和第二落点，再用「空间交换之言」选友方或敌方可交换目标。切换窗口前可先在等待端查看镜头和单位详情。命令确认后必须看到引擎实际位置与房间位置一致，TP 一次扣除且可以继续打到胜负。移动/朝向与后续施法都应测试。若焦点影响推进，切到主机一次并对照日志，不用同房间重发。

`--lab-timers` 把本地手动回合、交接和租约设为 240/120/120 秒；常规 60/20/45 秒。UI 回执超时另算。不同账号的 Steam 路径用相同 PAK 和相同生成目录：

```powershell
py "$pack/steam_pvp.py" host "$pack/demo-teleport.json" --game-dir $hostRuntime --native-attack --host-actions --optional-targets
py "$pack/steam_pvp.py" join <Steam64-lobby-id> --game-dir $guestRuntime
```

两条命令分别在两台机器执行并设置本机目录，替换尖括号内占位符。主机副本须用 `--optional-host` 启动，客机使用原版 EXE。若排查 Steam DLL，使用 `--dll <absolute-path>`。命令 `host --probe` 和 `join <id> --probe` 仅验证通信。

日志分别在两端 Win64 下 `TSMod_TitlePvP.log`，房间命令错误先看桥进程标准输出。关键日志用于依次确认 `host remote confirmed`、`native sequence returned`、`native result`、本地位置 `expected/applied`、`engine handoff` 和胜负。运行 `py mods/tavern_pvp/lab/lab.py status title-pvp`，客机加 `--peer`，可同时看正式存档哈希是否变化。原版大 PAK 通过硬链接提供；只替换隔离目录中的 Mod PAK 和独立测试 EXE。

### 隔离技能实测

#### 禁移状态

`build/title_pvp_immovable_batch` 使用 [大厅阵容](test-fixtures/demo-status.json)。隔离主机启用 `--optional-host --status-duration`，客机启用 `--peer --status-duration --status-write`。文件桥启用 `--native-attack --host-actions --optional-targets --status-bridge --lab-timers`。使用同一构建和新版隔离状态写补丁。

两端进入「自定义对战」并点 Ready。让主机剑兵进入客机修艾特的 **2 至 4 格**射程，再由修艾特施放「影缝之箭」并待机。效果有概率触发。对命中的一次施放，核对只扣 **2 TP**，两端读到 `row=IMMOVABLE`、施术者 `2-1` 和空技能 FName。原版基础时长为 2 回合，本阵容的武器强化预计延长到 3 回合。

主机剑兵接管时，确认移动格不可用、脚下指令菜单仍可打开，待机后继续交接。状态读回 0 后再次移动，核对双方位置和预测格没有残留。这一场验证三招共用的原版状态槽。足扫的前方攻击和 Ivy Beam 的原版地面限制由目录与房间回归覆盖。

房间回归检查三招、主客席位、精确回报、状态到期和移动恢复。Lua 桩检查客机等待原版读回并在到期清除，隔离 EXE 静态检查核对选择表、原版调用和无标记参数的回退。打包和双文件桥回归通过。

大厅日志已确认客机修艾特扣 2 TP，主机剑兵 HP 381→198。双方读回 `IMMOVABLE` 3→2 回合、来源 `2-1`、空技能 FName。主机剑兵在 rev 62 接管后原地待机。归档截至 rev 65，禁移归零及移动恢复仍待核对。只有实际施放的影缝之箭记为实机证据，足扫和 Ivy Beam 保留自动回归证据。

#### 隐身与火吸收

`build/title_pvp_status_protection` 复用隔离状态读写。安娜「隐身」自施 2 TP，基础 2 回合。芙蕾德丽卡「火吸收」选择友军，2 TP，基础 3 回合。房间回归检查双席位施法、主机精确回报、客机快照和交接清除。Lua 桩核对原版行、施术者、空技能 FName、重复快照及到期清除。隔离二进制、打包、双文件桥和有限状态验证通过。本批未启动新实机，隐身解除与火伤转回复的玩法由主机原版结算。

#### 麻痹、沉默与复合状态

`build/title_pvp_ailment_actions` 使用 [大厅阵容](test-fixtures/demo-status-disable.json) 和隔离状态读写，文件桥再启用 `--effects-test`。主机特拉维斯在 rev 28 原版登记重击，随后客机蜜萝在 rev 32 选 `9:11` 施放 Stardust。主机扣 3 TP，双方读回 `PARALYSIS` 2 回合、来源 `2-1` 和空技能 FName，继续交接到 rev 45。现有日志未覆盖特拉维斯下一次接管。Lua 桩验证同一次结算添加麻痹并取消蓄力时，主机状态总数校验接受两项差值。

`build/title_pvp_status_compound` 的 Frosty Fetters 复用 Ice Arrow 单格结冰回报。房间覆盖一次伤害、一次扣费及精确沉默；沉默时允许普攻、移动和待机。状态桥可与隔离地形桥同时部署，已验证补丁组合。

Speech 通过状态与属性桥合用，主客均加 `--buff-read`，文件桥启用 `--effects-test --status-bridge --buff-read`。房间确认独立睡眠与沉默结果和原版速度下降行同一结算，缺少属性回报则保留当前租约。测试用六单位、每单位十个状态与完整属性列验证文件桥上限 1024 字符。两端 EXE 补丁组合已通过静态检查。大厅实测中，客机莱昂纳尔两次各扣 3 TP。第一次两名目标同时沉默并降速，第二次两名目标同时睡眠并降速，双端交接至 rev 60。阵容见 [demo-status-compound.json](test-fixtures/demo-status-compound.json)，双端日志在 `build/title_pvp_status_triggers/run-hall-20261201-092237`。

Flame Shield 复用同一组合桥，扣 1 TP，状态 `COUNTER_FIRE` 与耐火属性各 2 回合。Delayed Damage 复用普通状态桥，扣 1 TP，记录 `DELAY_DAMAGE_1T`。房间模拟主机回合开始引爆、邻格受伤及状态清除。

Sights Set 自施 2 TP，状态 `AMBUSH_BY_BOW` 1 回合。施术者通过主机原版技能建立射击旗标。回合末射击造成的 HP 变化由原版交接回报提供。双席位回归覆盖自施、镜像、交接伤害和清除，Lua 桩确认待机或攻击结束会执行原版中断回调。

#### Dragon Shield 与客机攻击确认

大厅实测中，主机本尼迪克扣 4 TP，本尼迪克和剑兵各获得 1 次护盾。剑兵被影缝之箭命中后，护盾归零，HP 保持 522。随后黑暗之箭命中，HP 522→359。未受击的本尼迪克跨轮仍保留 1 次。双端日志在 `build/title_pvp_status_count_thunder/run-hall-20261201-092945`。

同一轮中，房间收到客机普攻和 Mighty Strike，主机六次在原版选格阶段退回。日志中 `DecideAITarget()` 返回 0，确认消息却为 `nil`，其中四次还读到上一次保留格 `10:10`，指令目标格为 `10:11`。修正版按原版顺序先执行 `OnStartUnitAction()`，再装载指令、移动光标并等待 0.4 秒。结算前仍核对确认消息、目标格和原版攻击参数。

`build/title_pvp_remote_attack_start/run-hall-20261201-093718` 的双端日志记录修艾特普攻令本尼迪克 HP 500→409，剑兵 Mighty Strike 扣 2 TP 并使目标 HP 522→366，双方随后交接至 rev 24。Lua 专项回归覆盖动作启动顺序及错误攻击参数的退回。

#### 冰盾、复活与怒天

`build/title_pvp_status_shields_charge` 的双席位房间回归覆盖冰盾两个原版槽的施加、反伤和清除，Miraculous Light 的一次复活及回读，以及怒天登记蓄力后由原版交接回报同步扣费、全体敌军伤害和一回合麻痹。怒天测试由仍存活的友军接管下一轮，使施术者释放后的 0 TP 可直接核对。这三招的伤害与状态结果来自模拟主机回报。

该构建的 158 条常规契约通过有限状态验证，72 条完整结算共 17,136 次转移，86 条准入与拒绝共 4,128 次转移。另外三条道具契约通过 812 次转移。逐招证据见 [技能证据](skill-evidence.json)。

#### 愤怒与魅惑的强制行动

`build/title_pvp_forced_status` 复用精确状态桥。主机启用 `--optional-host --status-duration`，客机启用 `--peer --status-duration --status-write`。文件桥启用 `--native-attack --host-actions --optional-targets --status-bridge --lab-timers`，使用 [大厅阵容](test-fixtures/demo-forced-status.json)。用主机艾拉德尔的 Provoke 验证客机受术者，再用客机蜜萝的 Power of Love 验证主机受术者。将愤怒目标和施术者、魅惑目标和原队友分别放在彼此可攻击的距离，核对原版自动动作、HP、状态消耗和下一名可控单位。

有限状态验证覆盖 72 条完整结算和 92 条准入与拒绝，共 21,552 次常规转移。专项房间回归核对两类回报中的状态行、状态清除、伤害与逻辑席位。Lua 桩核对只在主机交接期放行原版 AI，愤怒优先，以及 AI 返回后可上报终局。隔离 EXE 的状态读写、库存组合与撤销检查通过。

首次大厅实测中，Provoke 命中两名客机单位，主机原版 AI 完成四次强制行动，双端读回愤怒递减与到期。客机 Heart Stealer 第二次施放命中，扣 2 TP，原版 AI 将主机剑兵从 `10:15` 移到 `11:16`，双端读回魅惑 2→1 并继续交接。该轮没有观察到两种状态的强制攻击伤害。归档在 `build/title_pvp_forced_status/run-hall-20261201-101252`。

失焦复测同场也复现了两招的普攻缺失。愤怒受术者移到施术者 `8:10` 的相邻格 `8:11`、`9:10`，魅惑剑兵移到原队友 `11:11` 的相邻格 `11:10`。这些格高均为 0，主机交接及客机快照均没有对应 HP 变化。新日志记录原版 AI 选招、目标确认和命中或未命中结果。用 `-StockAiTargeting` 保留原版 AI 确认入口做对照。原版确认对照存于 `build/title_pvp_forced_status/stock-ai-20261201-104304`。客机蜜萝被 Provoke 后令艾拉德尔 HP 538→511→468，双端在 rev 42 读回并继续交接。艾拉德尔被 Heart Stealer 魅惑后使原队友 HP 522→342，双端在 rev 75 读回，魅惑 2→1。两招的强制普攻沿用这份原版对照证据。新版 `build/title_pvp_forced_dispatch_v2` 将原版 AI 确认与客机手动确认分流，已通过跳板反汇编、原版 Lua 桩和房间二次选格回归。后续双端测试优先核对王之盾。

#### 王之盾

`build/title_pvp_forced_dispatch_v2` 用 enum 12 的标准回合读写同步王之盾，并保留 enum 6 的单回合挑衅。房间与 Lua 桩覆盖双席位扣 4 TP、无敌军时也可施放、两个状态分别读回及原版槽清除。隔离 EXE 已核对反射枚举、回合槽、写入和补丁组合。旧候选把物理反击槽误当成无敌，造成首轮交接失败。大厅双端实测归档于 `build/title_pvp_forced_dispatch_v2/kings-shield-20261201-110156`。在 rev 3 完成首轮交接。艾拉德尔在 rev 43 施放王之盾，TP 5→1，双端读回自身 1 回合无敌和蜜萝、剑兵各 1 回合挑衅。蜜萝的攻击记录未命中。另一名受挑衅剑兵的原版攻击确认返回 0 并触发伤害回调，艾拉德尔 HP 保持 538。客机手动剑兵普攻同样完成结算，HP 仍为 538。艾拉德尔下次待机后，两端在 rev 62 读回无敌归零，蜜萝普攻使其 HP 538→494，双方继续交接到 rev 67。

用 `pwsh -File .\start_pvp.ps1 -Pak build/title_pvp_forced_dispatch_v2/TitlePvP_P.pak -Match docs/test-fixtures/demo-forced-status.json -StatusBridge` 启动代表测试。先让艾拉德尔待机，验证两端首轮交接，再测试王之盾。用户已确认通过此启动器启用焦点辅助后切窗正常。

#### 原版异常状态行读回

`build/title_pvp_status_row_readback` 使用 [大厅阵容](test-fixtures/demo-status.json)。隔离主机启用 `--optional-host --status-duration`，客机启用 `--peer --status-duration --status-write`。文件桥启用 `--native-attack --host-actions --optional-targets --status-bridge --lab-timers`。两端点 Ready 后，主机安娜对客机剑兵使用「投毒」，客机修艾特对主机剑兵使用「黑暗之箭」。让受术单位待机至状态到期，并继续交接。核对两端 `native status slot` 中的 `row=POISON`、`row=BLIND`、精确时长与旧时长一致，以及到期时读回 0。观察交接后的选格高亮。

现有房间协议按原版时长同步，精确状态行记入诊断日志。二进制补丁、房间结算及 Lua 桩通过。大厅实测中，主机安娜扣 1 TP，客机剑兵 HP 522→466，回合开始扣至 436，两端精确读回 `POISON` 3→2 并继续交接。客机「黑暗之箭」三次均未完成主机原版目标确认。随后安娜原地待机回复至 490 HP，房间因旧上限 480 拒绝 rev 42 的回合交接。该轮缺少状态归零记录。归档目录为 `build/title_pvp_status_row_readback/run-hall-20261201-073533`，PAK SHA-256 为 `3913e00a00df78f67da3ac18bb370e58120a0426ee7dab3861cb209308ae6c77`。

`build/title_pvp_status_handoff` 沿用该阵容与隔离参数。原版武器永久修正行将安娜的房间最大 HP 更新至 490，原地待机后正常交接。客机「黑暗之箭」复用属性增减益的原版动作启动顺序，主机确认目标 `10:15` 并扣 1 TP，客机读回 `BLIND` 2→1→0。主机「投毒」扣 1 TP，客机剑兵 HP 522→444→414→384→354，双端精确读回 `POISON` 3→2→1→0。rev 56 交接给客机修艾特。归档为 `build/title_pvp_status_handoff/run-hall-20261201-074300`。梅迪娜变体及来源同步仍待后续批次。

`build/title_pvp_status_source` 使用同一阵容。主机安娜投毒命中客机修艾特，双端读到 `POISON source=1-1`。客机修艾特用黑暗之箭命中主机剑兵，双端读到 `BLIND source=2-1`。双方继续交接到 rev 29。该轮只验证普通施术者的原版读取。日志见 `build/title_pvp_status_source/run-hall-20261201-075505`。

#### 精确状态槽同步

`build/title_pvp_status_exact_hall` 使用同一大厅阵容和双端启动参数，回环目录为 `run-hall-20261201-080725`。PAK SHA-256 为 `2911c3c50b32204cec822a074c2386250a6f85230fcdc064d00e5c93500fe6f1`。房间回归覆盖等时长变体、失效来源、空技能名、错误记录和满阵容长度。Lua 桩覆盖槽回报未对齐时禁止恢复客机输入。两端点 Ready。客机修艾特可从 `9:7` 移到 `10:11`，再对 `10:15` 的主机剑兵使用黑暗之箭。主机安娜可先移到 `9:12`，待修艾特就位后使用投毒。让受术单位待机至状态消失，再核对下一单位接管和预测格。日志应显示原版状态行、施术者、余量和 `attack=0`。该轮主机安娜从 `9:10` 投毒，客机修艾特从 `10:11` 发起黑暗之箭，两招均扣 1 TP。两端都读到各状态 3→2→1→0，命中时施术者分别为 `1-1` 和 `2-1`，技能名均为 0。客机明确读回两个状态归零，双端 rev 68 同步切到客机剑兵。原始日志与快照已归档。梅迪娜毒变体、同槽复施和施术者阵亡待专门实测。

#### 愈合与周期回血

`build/title_pvp_status_regeneration` 使用 [大厅阵容](test-fixtures/demo-regeneration.json) 和上述异常状态桥启动参数。PAK SHA-256 为 `9e140ad6862baefc32f645b1dc2126fc8c606bd13bdbcd852ccf86e74ad2f672`。客机科迪莉娅对 `10:8` 的客机剑兵使用「愈合」，主机于 rev 29 确认，扣 1 TP，剑兵维持 492 HP。两端读回活化 3 回合，状态行为 `REGENE`，施术者 `2-1`，技能 FName 为空。剑兵回合开始，两端 HP 升到 522，两端读回 2 回合并在 rev 36 交接给主机安娜。日志位于 `build/title_pvp_status_regeneration/run-hall-20261201-082331`。房间回归覆盖周期 HP 采集，Lua 桩覆盖客机读回门控及到期清除。

#### 道具消耗目录与回报容量

`build/title_pvp_item_cost_gate` 通过 `verify_host_actions`、`verify_fixed_map_battle` 和 `verify_optional_online`。回归核对梅迪娜三条道具技能在两席位的原版和模拟目录中均受库存限制。文件读取接受大于 512 字符的主机结算和交接回报，仍拒绝超长或带尾随内容的报文。构建包 SHA-256 为 `fa94c9db1518a87ba4a0bff2442fb4e45e140f8b0ca84f5af7ca0dc65ffeae36`。

库存副本专项包使用 `build.py --inventory-probe` 构建。隔离主机、客机和本地文件桥均加 `--inventory-probe`。进入大厅后，探针对两阵营的回复药库存分别写入 1 和 10，重复写入 TEAM_A 的目标值，独立读回两个数字，再恢复并读回原值。如果某一阵营的初始数量已等于目标值，探针改写下一档。成功后在两端选 Ready，待机一次并确认交接。双端日志均应有 `Steam PvP inventory probe ... passed=true`。三招道具技能继续受库存门控。

`build/title_pvp_inventory_readback` 双端日志均记录 `baseline=0/0 writes=1/10 repeat=1 read=1/10 reset=0/0 restored=0/0 passed=true`，并在 rev 27 聚焦主机安娜。PAK SHA-256 为 `77d403fc257742424dc6016bdd2be8a9a1fadb7f6b67516b011a83f6d262cea7`，归档在 `build/title_pvp_inventory_readback/run-hall-20261201-083752`。该批只验证了库存副本读写和后续交接。

库存消费的房间回归使用主机提供的道具 ID、消耗前数量和消耗后数量。两席位的天使之药均接受精确的 10→0，同时同步回血。缺失回报、错道具、错数量、客机自行报告、重复回报和库存不足都被拒绝。原版消费及客机写后读回通过隔离双端补证。

`build/title_pvp_inventory_consume_safe` 使用常规构建和 [大厅阵容](test-fixtures/demo-inventory.json)。主机加 `--optional-host --inventory-probe`，客机加 `--peer --inventory-probe`，文件桥加 `--native-attack --host-actions --optional-targets --inventory-bridge --lab-timers`。让主机安娜或剑兵普攻击伤客机单位，轮到客机梅迪娜且至少有 4 TP 时施放「天使之药」，然后继续交接。主机应回报一次 `@I:ITEM_BATTLE_HEAL_HP_REGULAR:10:0`，客机应记录对应逻辑席位在本地 TEAM_A 上读回 0 并同步回血。日志目录为 `build/title_pvp_inventory_consume_safe/run-hall-20261201-085050`，PAK SHA-256 为 `e5cfb2efd1a168185e510c4f5048b183bad8ae8b1e74f8b2c3999e8e6fdb9ae1`。该版仅使用库存桥。

`build/title_pvp_inventory_menu_fix` 沿用上面的阵容与启动参数。用户确认客机可施放「天使之药」。客机指令菜单在 rev 25 读到 10 瓶，主机在 rev 26 确认目标 `9:9`，原版序列 168 扣 TP 5→1，只回报一次 `@I:ITEM_BATTLE_HEAL_HP_REGULAR:10:0`。主机在 TEAM_B、客机在 TEAM_A 读回 0 瓶。客机剑兵 HP 338→488，双端在 rev 33 聚焦客机剑兵。原版 EXE 字节校验、Windows x64 桩、Lua 桩和房间回归也已通过。归档及 PAK 哈希见 [实测批次记录](skill-evidence.json)。

库存组合版 `build/title_pvp_inventory_composed` 仍用同一库存桥。速效药复用原版行动顺序，下毒额外启用精确状态桥。下毒的隔离主机加 `--optional-host --inventory-probe --status-duration`，客机加 `--peer --inventory-probe --status-duration --status-write`，文件桥用 `--native-attack --host-actions --optional-targets --inventory-bridge --status-bridge`。

对该构建运行 `verify_skill_contract.py`。下毒 308 次转移验证 1 TP、1 枚解毒药丸、`POISON_P019` 五回合、施术者快照，以及缺失状态回报时保留库存。速效药 200 次验证 2 TP、1 枚速度强化药、优先行动标记和主机交接。天使之药另有 294 次回归。三招均覆盖两席位、库存不足、拒绝无效或重复消耗、双端快照。另通过生成 Lua 命令桩、客机读回回归，以及 `verify_status_write_binary.py` 的隔离 EXE 组合静态检查。原版命中和施加结果由模型输入提供，本批未启动游戏。

#### 空格待机和朝向

`build/title_pvp_standby_facing` 在跳过指令后只清理一次格子显示，朝向提交时立即锁定并隐藏光标。主机在移动后打开技能指令，用空格跳过，立即按方向键并确认。检查初次选向响应、攻击高亮是否清除及交接。日志 `facing ready` 记录危险区域刷新及朝向模式就绪的时间，便于定位余下等待。

大厅复测中，用户反馈这次操作顺畅。主机 rev 9、15 的朝向模式初始化各记录约 2 毫秒，日志覆盖站定待机和后续交接。双方在 rev 18 切到客机修艾特。Lua 桩另外验证指令菜单跳过后只调用一次格子清理，且确认朝向时光标已锁定并隐藏。日志归档为 `build/title_pvp_standby_facing/run-hall-20261201-075004`，PAK SHA-256 为 `d0e9c7e92dc9e5b8d9d80776a2b4db663146c796123368ce12918db743ccad4b`。

#### 移动范围和后续场景

冰墙大厅复测房间 `177080b80d77` 中，客机路德鲁夫在 `10:12` 选择 `7:12`、`6:11` 和 `6:13` 时，被同步范围拦截。此时克伦蒂占据 `9:12`。原版被动 `RUN_AWAY` 对应移动力 +1 的修正，旧房间只计算基础 4 格。修正版 `build/title_pvp_nearby_enemy_move` 根据存活敌军位置动态计算移动预算。房间回归重放三次移动并验证撤销、占用和禁移。修正版实机用冰墙大厅阵容，客机路德鲁夫从 `9:11` 选 `6:9`，主机克伦蒂在 `9:13`，用于核对两格距离边界和实际落脚。大厅复测 `3c6a03b5f16a` 的双端日志归档于构建目录下的 `run-hall-3c6a03b5f16a`。截至 rev 53 已确认普通移动与撤销，日志还未记录额外第 5 格的落脚。

移动标志诊断使用 `build/title_pvp_native_move_read` 和 [大厅阵容](test-fixtures/demo-buff-readback.json)。主机加 `--optional-host --move-read`，客机加 `--peer`，文件桥加 `--native-attack --host-actions --lab-timers`。主机在移动选择阶段将光标分别停在高亮内外的空格，核对 `native MOVABLE` 的 true 和 false，随后确认高亮内的落点并待机，检查客机落点和交接。诊断只观测现有原版标志，移动授权仍沿用当前房间规则。

大厅双端日志确认范围外 `7:10=false`，范围内 `8:12=true`。原版确认移动后，`8:12` 的标志已清除。主机 rev 4 和客机 rev 10 均读回本尼迪克从 `9:15` 到 `8:12`，随后轮到客机吉拉。日志和状态快照在 `build/title_pvp_native_move_read/run-hall-20261201-055124`，PAK SHA-256 为 `87624d260550d1bdc08f9403a637a8ef3523a96cc74afe3d9b06982ec649c975`。

后续整组可达格诊断在本尼迪克、主机剑兵和客机吉拉的选格阶段分别读到 35、34、28 个空格，与房间集合完全一致。吉拉移到 `8:10`，双端均读回落点。客机待机换到剑兵时，转储显示原版鼠标回调 `10AC3C5` 读取空活动单位的 `+0x68`。崩溃档案在 `build/title_pvp_native_move_range/run-hall-20261201-055541`。修正版 `build/title_pvp_move_range_cursor_guard` 的双端均启用 `--move-read`，回环参数同上。复测重点是吉拉移动并待机后，客机剑兵能否继续选格，以及换人时是否出现残留高亮。

修正版实测中，吉拉移动到 `9:9` 后交接给客机剑兵。剑兵移到 `10:11`，撤回 `10:7` 后再移到 `10:11` 并待机，随后切回主机本尼迪克。崩溃目录未出现新转储。主机 rev 20 同一回合的后续取样出现原版 0 格、房间 44 格，说明需要先确认原版高亮仍在有效阶段，再把全表用于移动授权。目视高亮待用户反馈。日志与快照在 `build/title_pvp_move_range_cursor_guard/run-hall-20261201-055916`。

新增或改动原版基础接口时，先用最小阵容安排隔离双端验证。复用已验证基础接口的技能先跑专项自动回归，再按机制、地图及兼容的启动参数合批。每一招分别记录发起席位、原版目标和代价、主机回报、客机引擎读回及后续交接。按相关选择阶段检查移动和攻击预测，覆盖取消、空格跳过及换人。涉及互斥桥接参数的场景分开运行。

每批实测都在 [技能证据记录](skill-evidence.json) 的 `runs` 下登记。用唯一批次名记录日期、地图、阵容 fixture、PAK 路径和 SHA-256、主客机及桥接参数、隔离 profile 和双端日志。路径相对仓库根目录。先归档双端日志，再在 `skills` 下按 `阵容ID/命令ID` 写入证据等级、限定场景的结论和对应 `run`。自动回归项记录测试名和验证范围。历史记录按现有证据保留，缺失的批次信息需从当时的日志补核。

实测包被后续已验证版本接替时，可在原批次记录 `superseded_by` 指向新批次。对照各技能的证据范围后，清理已接入本地主线且失去独立复现用途的旧 PAK。保留原批次哈希和日志。清理旧隔离 profile 前，检查它是否仍被现有批次引用，以及是否含独有日志或存档。

Raging Beast 和 Haste 使用 [增益大厅阵容](test-fixtures/demo-buff-readback.json)。主机加 `--optional-host --buff-read`，客机加 `--peer --buff-read`。文件桥加 `--native-attack --host-actions --optional-targets --effects-test --buff-read --lab-timers`，双端须使用同一构建的增益回报格式。主机本尼迪克对主机剑兵施放 Raging Beast，客机吉拉对客机剑兵施放 Haste。核对 2 和 1 TP、原版回报与客机读回，记录施放 Haste 前后的主机行动条，再继续到两种增益归零并完成交接。

Moment of Truth 和 Deadly Blaze 可用 [混合增减益大厅阵容](test-fixtures/demo-mixed-buffs.json) 合批，沿用同一组启动参数。让主机尤里欧对 TP 未满的主机剑兵施放 Moment of Truth，核对扣费、剑兵 TP 和两项增益。让客机安娜攒到 4 TP 并移动到敌方剑兵相邻格，再施放 Deadly Blaze。核对命中时的伤害和两项双防下降，记录客机读回和到期后的交接。

黏着箭、助力[TP0]、Blue Night 和 INCREASE_LUCK 可用 [条件增减益大厅阵容](test-fixtures/demo-stat-conditions.json) 合批，沿用同一组启动参数。让至少一名友军花完 TP，再用德西玛尔施放助力[TP0]，核对范围内 TP 为 0 的友军获得 3 回合力量与魔力提升。客机阿奇博尔德在距离 2 至 4 格对敌施放黏着箭，随后可用银箭等普通行动。蜜萝在相邻格施放 Blue Night。记录回避下降、双方 TP 变化、两项降攻及客机读回。

`build/title_pvp_move_buff_observer` 可在该批次同时观察原版移动标志。主机、客机和文件桥均在上述增益参数上加 `--move-read`。日志中 `native move range unavailable` 表示活动单位原点未标记，此时没有完整可达格样本。有效对照会记录两组格数和集合差异。

该批次已确认艾泽娜在自身格施放 INCREASE_LUCK，主机扣 1 TP 并为己方三人各应用 3 回合幸运提升，客机 rev 14 逐人读回。归档见 [技能证据记录](skill-evidence.json)。

同一批次客机 Sticky Bomb 和 Blue Night 请求到达主机，但主机原版确认消息为空，保留格仍为上一招的落点。候选构建 `build/title_pvp_stat_remote_start` 将 Haste 的原版动作启动顺序用于属性技能远端重放，仍要求原版确认消息和目标格吻合。当前回归覆盖 Sticky Bomb 的重放顺序与确认门槛。

修正版大厅中，客机阿奇博尔德选 `9:11`，主机确认 Sticky Bomb 并扣 TP `3 → 2`，客机 rev 22 读回回避下降 3 回合。客机蜜萝随后对同一格施放 Blue Night，主机读回德西玛尔 TP `2 → 1`，蜜萝结算为 `5 → 5`。客机 rev 29 读回力量和魔攻各下降 3 回合，双方之后继续交接。双端日志见 [技能证据记录](skill-evidence.json)。

草地火冰重叠使用 `demo-terrain-reactions.json` 和 `--grass-arena` 构建。隔离主机以 `--optional-host --terrain-bridge` 启动，隔离客机以 `--peer --terrain-bridge` 启动。文件回环指定 `--native-attack --host-actions --optional-targets --effects-test --terrain-bridge --lab-timers`。分别将冰攻覆盖仍燃烧的格和火攻覆盖仍冻结的格，检查主机回报 `@F:` 熄火与 `@R:` 地形变更。后者用 `I` 清除冰面、`W` 生成积水、`D` 清除积水、`N` 清除积雪。原版没有生成积水时应只回报清除。客机逐格读回后才能输入。

积雪清理使用街道阵容 `demo-gelid-barrage.json`。让吉邦娜站在积雪或已冻结格，选择与敌军同一轴的方向施放「寒地冰锥」。核对所选格之外的同轴冰格、主机 `@R:N` 清雪回报和客机 `snow clear mirror` 读回，随后核对观战期间高亮消失且可以继续交接。

投网和冰棺使用 [大厅阵容](test-fixtures/demo-net-launcher-icy-tomb.json) 和相同的地形桥启动参数。延斯对主机剑兵投网时记录双方施术前后的 TP、主机原版行动条上剑兵的位置，以及实际交接。冰棺先用范围冰魔法冻住主机单位脚下与相邻空格，再由客机克伦蒂施放。检查主机 HP 回报与 `@R:I`、客机的逐格融冰读回，以及相邻空格的冰是否保留。

魔幻光束和解除异常使用 [大厅阵容](test-fixtures/demo-beam-status-cure.json)。隔离主机用 `--optional-host --status-duration`，客机用 `--peer --status-duration --status-write`。文件桥用 `--native-attack --host-actions --optional-targets --status-bridge --effects-test --lab-timers`。让剑兵与安娜分别站在 `9:11`、`9:10`，安娜给剑兵投毒，剑兵以普攻击伤安娜。吉拉在 `9:15` 解除剑兵异常，检查 1 TP、主机清除回报及客机读回 0。奈维在 `9:7` 沿列施放魔幻光束，检查 4 TP、安娜回血、剑兵受伤，以及之后的光标和原版调度交接。

街区融雪复测使用 `demo-area-fire-street.json`。隔离主机以 `--optional-host --terrain-bridge` 启动，隔离客机以 `--peer --terrain-bridge` 启动。文件回环同时指定 `--native-attack --host-actions --optional-targets --effects-test --terrain-bridge --lab-timers`。重放客机芙蕾德丽卡在 `17:24` 选 `14:23` 的炎击魔法。核对主机 `native result` 的额外融雪格集合、客机逐格 `snow melt mirror ... applied=true`、TP 只扣一次及后续移动或交接。效果是否自然消退需要另测。

大厅过量疗法使用 `demo-overheal.json`。隔离主机以 `--optional-host` 启动，隔离客机以 `--peer --overheal-bridge` 启动。文件回环指定 `--native-attack --host-actions --optional-targets --overheal-bridge --lab-timers`。客机科迪莉娅攒到 4 TP 后对满血剑兵施放「过量疗法」，再让剑兵受击。实测主机扣 4 TP，客机引擎读回 927、852 HP，之后主机结算降至常规上限以下的 321 HP，客机收到 321 HP 快照。

## 已接入技能的有限状态验证

常规构建 `build/title_pvp_skill_contract_current` 的 141 条开放记录均通过双席位有限状态验证。测试枚举指定事件在每个可达协议状态中的转移，并与生产房间逐步对照。

- 72 条覆盖选择、主机撤回或中止、结算、双端快照和交接，共 17,136 次转移检查。生成的 Lua 目录和原版命令分派还通过四种 Lua 桩场景，分别检查目标确认、原版拒绝、参数不符和保留格不符。
- 其余 69 条覆盖各技能启用所需的房间配置、提交权限、过期请求、不完整回报、撤回和中止，共 3,312 次转移检查。合法效果结算沿用逐技能记录中列出的专项自动回归或实机证据。

有限模型从本回合剩余一次行动的状态出发，使用固定时钟。原版命中、伤害、治疗、TP 变化及位移由测试场景给出。验证范围是联网指令和状态传递，本轮未启动游戏。新增 71 条自动证据后，覆盖表为 116 条自动回归、25 条实机证据和 61 条关闭。逐招结果及构建哈希见 [技能证据记录](skill-evidence.json)。

```powershell
$audit = 'build/title_pvp_skill_contract_recheck'
py -B -X utf8 mods/title_pvp/build.py $audit
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
py -B -X utf8 mods/title_pvp/tests/verify_skill_contract.py $audit
if ($LASTEXITCODE -ne 0) { throw 'Skill contract verification failed' }
```

## 迁移日自动验证

本次使用重新构建的 `build/title_pvp_handoff_audit` 和从历史构建取回的无个人数据阵容。历史 fixture 已保存在 [test-fixtures/](test-fixtures/)。跑新版时可执行：

```powershell
$audit = 'build/title_pvp_next_audit'
py mods/title_pvp/build.py $audit --keep-stage
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Copy-Item docs/test-fixtures/*.json $audit
$withCatalog = @('verify_host_actions','verify_fixed_map_battle','verify_optional_online',
  'verify_engine_ice','verify_tp_skills','verify_turn_priority')
foreach ($test in $withCatalog) {
  py "mods/title_pvp/tests/$test.py" $audit
  if ($LASTEXITCODE -ne 0) { throw "$test failed" }
}
$standalone = @('verify_turn_model','verify_bulwark_sync','verify_effects_probe',
  'verify_optional_selection_binary','verify_remote_weapon_lua','verify_spectator_lua')
foreach ($test in $standalone) {
  py "mods/title_pvp/tests/$test.py"
  if ($LASTEXITCODE -ne 0) { throw "$test failed" }
}
py tools/verify_stage.py $audit
```

| 检查 | 结果与类型 |
| --- | --- |
| host_actions、fixed_map_battle、optional_online | 通过。房间与两个真实文件桥的主机权威、退回/重复/占用校验、Teleport、Swap、终局一致。引擎结算是模拟，部分 Lua 用桩。 |
| engine_ice、bulwark_sync、effects_probe | 通过。单向冰面、三回合房间到期、施法去重、诊断消息和陷阱预览、延迟类型保留。 |
| tp_skills、turn_priority、turn_model | 通过。TP 赠予与上限、1440 个顺序对照案例、25/50 个可达状态及 350/700 条转移、租约超时。 |
| optional_selection_binary | 通过。原版 EXE 哈希、二段跳表、分支、写入、消息和八向常量的静态证据。 |
| remote_weapon_lua、spectator_lua | 通过。Lua 5.1 桩检查武器命令、交接现场读数、等待观察、ACK 后仍需本地读回。 |
| verify_stage | 通过。两个语言表各一个预期的文案编辑，尺寸、哈希一致。 |

测试中故意提交拒绝命令，桥打印错误属预期。迁移日没有操作游戏对局，没有把包重新部署到运行时。

## 共享原版回报回归

`build/title_pvp_shared_native_receipts` 打包并核验 11 项资源，暂存目录检查通过。生成的 `deployment.json` 与 `title_pvp_effect_contracts` 字节一致，SHA-256 为 `50ea32b7a96c1e324e58813892243d4cb7fae49eeeff75c995080f1a71f3dc6c`。

| 检查范围 | 验证结果 |
| --- | --- |
| 房间和本地双文件桥 | 固定大厅走到模拟胜负。原版目标退回、Teleport、Swap、蓄力、异常状态、范围火冰、TP 及回合优先级回归通过。 |
| Lua 5.1 桩 | 两种主机回报继续兼容现有字段。交接缺少增益读数时等待，读数恢复后按原顺序回报熄火、地形反应、异常状态及增益。客机等待和本地读回门控通过。 |
| 隔离二进制检查 | 选向分支、地形、异常状态读写和过量治疗回归通过。 |

本轮验证的证据来自房间模拟、文件桥、Lua 桩及隔离二进制检查。当前构建的双端原游戏通关仍待实测。

## 保留的实机观察

- **`title_pvp_buff_mirror` 大厅回环。** 本尼迪克对 `10:15` 的主机剑兵施放 Bulwark，扣 TP `3 → 2`，主机回报强化双防各 3 回合。客机逐项读回强化物防 `DEF_UP_III_S` 和强化魔防 `MDF_UP_III_S`，rev 8、11、23、35 依次为 3、2、1、0。双方基础双防均为 0，rev 35 均切至客机克伦蒂。完整日志为 `build/title_pvp_buff_mirror/run-hall-20261201-043817` 下的 `host-final.log` 和 `guest-final.log`。PAK SHA-256 为 `90ec59bffbed058c66e784054d915913ebee56b25c34bceb49115004bea438e4`。

- **`title_pvp_stat_buffs_v2` 大厅回环。** 主机本尼迪克对 `10:15` 剑兵结算 Raging Beast，TP `5 → 3`，强化力量和魔攻各 3 回合。客机 rev 26 的逐项读回均为 2。客机吉拉先后确认 Haste 落点 `10:7`、`10:8`，主机光标到格后，确认消息均为 nil，保留格依次为 `0:0`、`10:15`。现有证据范围截至两端退出时的 rev 28。PAK 与双端日志见 [实测批次记录](skill-evidence.json)。

- **`title_pvp_stat_target_diag` 大厅回环。** 主机本尼迪克扣 TP `3 → 1`，回报强化力量和魔攻各 3。客机逐项读回 2、1、0，rev 43 两项归零，rev 46 再次换人。客机吉拉对自己和同队剑兵施放 Haste 时，主机当前单位与请求一致，双方队伍均为 1，命令与攻击参数均正确，原版未提交目标。主机原版保留格仍为上一技能的 `10:15`。双端日志见 [实测批次记录](skill-evidence.json)。

- **`title_pvp_haste_action_start` 大厅回环。** 客机吉拉先在 `8:7` 自施 Haste，随后两次对 `10:7` 的客机剑兵施放。主机三次均收到原版目标确认并各扣 1 TP，客机读回 4 回合，包括剑兵的刷新。rev 71 吉拉的速度增益归零，两端交接到主机本尼迪克，剑兵仍剩 2 回合。用户在首个增益到期后结束测试。双端日志见 [实测批次记录](skill-evidence.json)。

- **`title_pvp_delay_outcome` 大厅回环。** 客机延斯从 `11:11` 投网目标剑兵 `11:15`，主机原版结果表记录 `hit=true miss=false`，TP `3 → 2`，所有单位 HP 保持原值。用户观察剑兵从主机行动条第 2 位降到第 4 位，下一单位由主机交接给克伦蒂。日志在 `build/title_pvp_delay_outcome/run-hall-20261201-032009` 的两份 `*-net-confirmed.log`。

- **`title_pvp_weapon_movement` 大厅回环。** 克伦蒂从 `9:7` 移到第 5 格 `9:12`，客机 rev 13、主机 rev 14 均读回该落点。克伦蒂在该格发起范围冰魔法，主机结算，客机逐格读回四格冰，再交接给延斯。日志在 `build/title_pvp_weapon_movement/run-hall-20261201-031609` 的两份 `*-movement.log`。

- **`title_pvp_snow_readback` 大厅回环。** 客机延斯从 `11:11` 选主机剑兵 `11:15`，主机序列 147 扣 TP `3 → 2`，客机收到回报后继续交接。主机依序选中奈维、克伦蒂、延斯、剑兵。日志未采集施法前的行动条，需补命中和前后顺序证据。随后剑兵站到冰格 `10:13`，客机克伦蒂选它施放 Icy Tomb。主机序列 82 扣 TP `5 → 2`，剑兵 HP `522 → 314`，回报 `@R:I10:13`。客机读回该格融冰和伤害，快照保留相邻空冰格 `10:14`，随后继续交接。两份日志和快照在 `build/title_pvp_snow_readback/run-hall-20261201-031021`，PAK SHA-256 为 `b28f6eb4d03aef3cff69cf40e10ffb175aefe4cacfe012960e881c1b0372dc7d`。

- **`title_pvp_snow_clear` 街道回环。** 吉邦娜在 `16:1` 选 `18:1`，主机序列 199 扣 TP `3 → 0`，结冰回报含 `17:1;18:1;19:1;20:1`，清雪回报为 `@R:N17:1;N18:1;N19:1;N20:1`。客机两类回报均逐格读回 `applied=true`。主机下一单位回报 `2-2`，客机延斯进入命令阶段，之后继续交接。该次施法各单位 HP 未变化。归档在 `build/title_pvp_snow_clear/run-20261201-030404` 的两份 `*-gelid-barrage.log`，PAK SHA-256 为 `3b2907a61c1f42d6b6e697981e4ce226615d9f3d98a8f8245191e24934a1b9b8`。

- **`title_pvp_area_ice`。** 主机奈维 rev 4 在 `9:15` 施法，原版序列 30 回报 `8:15;9:14;9:15;9:16;10:15`。客机克伦蒂 rev 13 在 `9:10` 施法，主机回报 `8:10;9:9;9:10;9:11;10:10`。两次 TP 均 `3 → 1`，客机十条 `ice mirror` 均为 `applied=true`。克伦蒂随后移到 `8:8`，rev 18 交接给客机剑兵。

- **换位后的剑兵移动与攻击。** 同一场回环中，客机剑兵从交换后的 `10:10` 发起移动，rev 40 读回 `7:9`。rev 41 再次从本地 `10:10` 校正至 `7:9`。主机随后回报剑兵仍在 `7:9`，主机方瑟雷诺亚 HP `496 → 281`，剑兵 HP `522 → 461`，客机 rev 42 显示同一结果，rev 44 交接给主机剑兵。`title_pvp_spectator_readback` 增加取消观察选择后的第二次读回，Lua 桩通过，仍需实机验证旧格回退是否消失。

- **`title_pvp_charge_line` 大厅回环。** 两端 Ready 后，主机移动两名单位并通过原版 CT 交接给客机琥珀。客机传送剑兵，主机确认 `11:7 → 9:9`，序列 107 回报琥珀 TP `3 → 1`。客机 rev 13 读回剑兵 `9:9`，随后琥珀移动至 `10:10` 并交接。客机在 rev 30 发起换位，主机序列 214 回报琥珀 `10:10 → 9:9`、剑兵 `9:9 → 10:10`、TP `3 → 1`。客机 rev 31 经 `8:15` 中转，读回两者目的地。下一条客机命令为 `wait east`，主机正常交接。客机 rev 34 一度读到琥珀在 `9:11` 并立即校正至 `9:9`。换位后移动的输入分支仍需复核。

- **Teleport 旧回环。** 客机先记录 `OPTIONAL_EFFECT_ATTACKTARGET_MOVE → UNIT_WORK_CANCEL`，重选才有 `UNIT_WORK_END`。主机记录 `host original secondary confirmed 11:7 → 11:11`，攻击序列 107，随后回报施术者 TP 3→1。客机记录剑兵 `local=11:7 expected=11:11 applied=11:11`。两边之后继续移动与攻击。
- **Swap Unit 旧回环。** 主机序列 214，原版施术者 `9:7 → 11:7`、剑兵 `11:7 → 9:7`、TP 3→1。客机最初在 rev 13 持有旧格，rev 14 提交移动，rev 16 已能应用剑兵新格并纠正施术者。用户观察最终对齐，提到焦点可能导致延迟。日志证明过早开放输入，未单独证明焦点是根因。新格位写入和等待门控属于后续版本。
- **保留版启动。** `pending_observe/loopback.log` 保留两份 profile 已就绪的记录。隔离 runtime 的游戏日志在新 launch 时会清空重建，不宜用当前空日志否定以前已经记录的结果。
