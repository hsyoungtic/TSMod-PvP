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
| `build/title_pvp_pending_observe` | 最新已部署隔离包。等待功能已自动，双窗口启动过，尚未实测该功能。 |
| `build/title_pvp_handoff_audit` | 本次由实际源重新打包且通过检查。未部署和未启动。 |
| `build/title_pvp_fixed_map_v2` / `title_pvp_fixed_map` | 新版客机空格中转自动验证 / 旧版主机交换实机。 |
| `build/title_pvp_optional_online` | Teleport 隔离双端实机通过，后续可移动和攻击。 |
| `build/title_pvp_interrupt_rotation_probe` | 离线原生回调与陷阱预览诊断包。 |
| 其他版本和 ZIP | 历史产物。较新的文件日期不代表源码版本和测试覆盖。 |

历史构建的 `stage/` 已清理。手动运行 `verify_stage.py` 时使用带 `--keep-stage` 的新构建。

### 原版行动顺序预览

`build/title_pvp_turn_preview_v3` 使用 `start_pvp.ps1 -TurnPreview -Pak build/title_pvp_turn_preview_v3/TitlePvP_P.pak -Match docs/test-fixtures/demo-net-launcher-icy-tomb.json` 启动隔离双端。只读原版探针仅装在主机，需要 Python `keystone-engine`。双方 Ready 后先待机交接，再由客机延斯向主机剑兵投网。对照主机原版行动条、主机 `engine handoff` 或 `native result` 里的 `@AT:`，以及客机暂停菜单 `PvP turn order` 和 `turn preview` 日志。记录首位、后续位次、投网命中及下一次成功交接。空回报 `@AT:-` 表示该次只有实际活动者可用。

房间回归通过权限校验、重复单位、退场单位拒绝、快照编码和交接清理。Lua 桩通过重复项、无效首槽和采样不可用回退。Windows Steam 原版 EXE 已验证只读补丁和原版确认补丁可共同应用并逐字节撤销。`build/title_pvp_turn_preview_v2/run-hall` 记录了投网命中、扣 1 TP 和后续交接。该轮的预览回退为空，现场读取确认队列前六项是 `DE4FA0` 布局。v3 补入该布局并修正窄字符串的 FName 查询。

v3 大厅双端日志归档于 `build/title_pvp_turn_preview_v3/run-hall`。逐项比对了七次主机回报和客机读回，六个位置与重复单位一致。延斯在 rev 16 对 `1-1` 投网命中并扣 1 TP。客机在 rev 14 看到 `1-1` 排在 `1-2` 前，在 rev 19 看到两者反转。投网结算当下回报 `@AT:-`，有效新顺序在随后一次 `engine_next` 到达。这轮实机验证覆盖首轮、待机和投网后的低频交接预览。技能回报即时更新仍缺实机样本。

### 客机原版行动条与普通 CT

`build/title_pvp_native_bar_lab_v2/run-hall` 记录首次交接的单字段 `@CT:` 和后续交接中该段缺失。原版单位常有非零 `+0x434`，旧版增量调用会清掉它。该轮已确认延斯投网命中并扣 1 TP，客机日志未记录原版条成功重建。

新版启动命令如下。

```powershell
pwsh -NoProfile -File ./start_pvp.ps1 -NativeTurnBar -Pak build/title_pvp_native_bar_lab_v5/TitlePvP_P.pak -Match docs/test-fixtures/demo-net-launcher-icy-tomb.json
```

主机每次交接按存活阵容键排序回报普通 CT、同分结余和延迟。客机确认活动者一致后批量校正并读回三个字段，再经 `ResetAtBar` 重建常规队列。只有队列前六项与主机相符才保留原版条。队列不符时尝试恢复原值，暂停菜单仍提供主机的只读预览。v4 通过房间回归、Lua 桩、原版 EXE 补丁逐字节撤销、Win64 合成内存的三字段读写及权限检查，以及 11 个 PAK 文件校验。

大厅双端 Ready 后，待机到客机延斯的可操作回合，对照两边原版条，再向主机剑兵投网并待机。核对主机 `@CT:` 有四个三字段值。客机 `guest native bar` 中 `corrected` 是校正的单位数，`queue=true` 表示本机队列与主机相符。

v4 日志归档在 `build/title_pvp_native_bar_lab_v4/run-hall`。rev 9 校正两个单位后前六项一致。rev 12 三字段已一致，三个同分单位的位次仍不同，客机按预期隐藏原版条。rev 14 延斯投网命中主机剑兵并扣 1 TP。rev 17 主机队列将剑兵移到延斯之后，客机只读预览同步。rev 20、24、33 客机重建相同的六项队列。

v5 校正普通单位预测排序的阵营键。Win64 合成内存验证仅交换排序值 0 和 1，保留其他阵营值，补丁可逐字节撤销。

v5 大厅双端日志归档于 `build/title_pvp_native_bar_lab_v5/run-hall`。用户确认客机行动时可见原版行动条。逐项核对九次主机交接与客机只读预览，六个位置均一致。客机原版队列在 rev 9、13、22、25、36 五次刷新均为 `queue=true`。延斯先后对主机剑兵和奈维投网，两次均命中并扣 1 TP，后续交接均对齐。

v5 跨阵营同分补验已归档在 `build/title_pvp_native_bar_lab_v5/run-hall-cross-team-tie`。前三名单位原地待机，延斯在 rev 12 登场时三名单位均为 CT 25、结余 20、延迟 0，复现了 v4 的同分条件。客机无需校正 CT，原版队列与主机逐项一致，为 `2-2;1-1;1-2;2-1;2-2;1-1`。

主线构建 `build/title_pvp_native_bar_main_v2` 默认启用原版行动条。标准、状态、增益、状态加增益、冰墙五种组合的双端 EXE 均通过补丁安装和逐字节还原，回退快照保留只读顺序。启动脚本可用 `-NoNativeTurnBar` 关闭原版行动条，或用 `-TurnPreview` 只启用主机队列采样。

主线状态加增益组合的大厅双端日志归档于 `build/title_pvp_native_bar_main_v2/run-hall-status-buff`。启动传入 `-StatusBridge -BuffRead`，由构建默认启用行动条。用户确认原版行动条显示正常。十次主机交接同时携带状态、增益、队列和 CT，客机只读顺序均匹配。六次原版行动条刷新均与主机前六位一致。吉拉先后对自己和客机剑兵施放加速，每次扣 1 TP。客机剑兵在 rev 30 读回 4 回合速度增益，rev 34 取得行动权，原版队列再次匹配。状态桥在本场回报了空状态槽，有效异常状态的组合施加与冰墙组合仍沿用各自专项证据。

## 场地单位接口验证

由仓库根构建常规包，再运行 `py -B -X utf8 mods/title_pvp/tests/verify_field_objects.py build/title_pvp_field_objects_checked`。回归覆盖主机权限、无效回报拒绝、墙格阻挡、创建、更新、移除、文件 IPC 与 Lua 客机读回。新版 `--effects-probe` 离线包记录原版地图机关的模板、位置、HP 变化和原版陷阱检查及激活返回值，跳过选向用的 `GHOST_TRAP`。冰墙的客机原版阻挡登记、正式陷阱管理器与踩格结算仍待实机验证。

大厅单窗口原版探针使用 `build/title_pvp_field_objects_probe_checked`，日志与阵容归档在 `run-hall-20261201-101945`。克伦蒂在 `9:12` 对横排施放冰墙，原版序列 55 扣 2 TP，`8:12`、`9:12`、`10:12` 同时结冰并各生成 50 HP 的地图机关。剑兵攻击 `10:12`，该段 HP 50→0，随即进入下一单位回合。原版 `GetUnitGopId` 对这些机关返回空值，机关枚举名为 `UNIT_MASTER_OBJ_ICE_ROCK` 或其数字后缀。二次施放时可复用该枚举名，联网对象身份需要区分不同批次。延斯使用序列 169 在 `11:9` 和 `11:10` 放置弹簧陷阱，两次均确认朝向并扣 1 TP。剑兵踩格后原版 `CheckTrapOnMap` 和 `CheckAndActivationTrapOnMap` 均返回 1，随后进入路德鲁夫回合。此次记录属于单窗口原版证据。

冰墙镜像探针包为 `build/title_pvp_wall_mirror_probe`。隔离大厅开启 `TSMod_TitlePvP.effects-probe` 后，在同一 Win64 目录写入 `TSMod_TitlePvP.effects-replay` 一行 `wallcycle 10:12`。进入首个玩家回合时自动执行创建、将 HP 50 调整至 25、移除。每一步等待原版地图机关枚举、格占用和 actor 读回一致；日志各有一条 `PvP effects wall mirror`。只有实机通过后才将此适配器用于客机实时同步。

单窗口大厅实测归档在 `build/title_pvp_wall_mirror_probe/run-hall-20261201-103702`。首个玩家回合由克伦蒂触发探针。创建读回通过，`TSMOD_WALL_PROBE` 在 `10:12` 登记为原版地图机关并占用该格，HP 为 50。HP 50→25 的读回超时，当时 actor 仍有效且占用该格，日志未输出实际 HP。移除读回通过，actor、机关枚举及占用记录均已清除。原版同局继续交接给吉拉。客机实时同步仍待独立确认机关 HP 写入与双端读回。

复测包 `build/title_pvp_wall_hp_probe` 沿用同一阵容和 `wallcycle 10:12`。创建读回通过后调用一次 `AddHP(name, -25)`，记录调用、实际 HP、朝向和占格。只有原版机关读回仍为 50 HP 且朝向一致时，才再调用一次 `ApplyDamage(name, 25)`，最后独立验证清理。Lua 桩已覆盖扣血成功、无变化、HP 变为其他值以及创建失败。

单窗口复测归档在 `build/title_pvp_wall_hp_probe/run-hall-20261201-105051`。冰墙创建后读回 50 HP、朝向 0、占用 `10:12`。`AddHP(-25)` 和 `ApplyDamage(25)` 均返回 `nil`，调用后原版读回仍为 50 HP、朝向 0，格占用也未变化。随后移除通过，原版正常交接给吉拉。下一轮验证机关属性的原版 HP 写入。

用同一 PAK 和阵容启动 `py -B -X utf8 mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak build/title_pvp_wall_hp_probe/TitlePvP_P.pak --wall-hp-probe`，可验证机关属性的写入路径。该隔离启动选项只将诊断墙 `TSMOD_WALL_PROBE` 的 `AddHP(-25)` 调用转到机关属性写入，要求属性虚表匹配且当前 HP 为 50。日志仍以 `AddHP` 标识这次 Lua 调用，实际 HP、朝向和占格由原版读回。补丁的 stock 哈希、反向还原和 Win64 桩已验证，覆盖普通调用分流、未知属性类型拒绝、50→25 单次写入和共享引用平衡。

原版机关 HP 写入的单窗口实测归档在 `build/title_pvp_wall_hp_probe/run-native-hall-20261201-105536`。`10:12` 创建时读回 50 HP，经过机关解析和 `DDA4C0` 写入后读回 25 HP，朝向 0 和占格一致。移除后 actor 无效、格占用为空且机关索引已清除。隔离补丁 EXE 的 SHA-256 为 `d1d5b8d7256c430ff10d6a1a477128ac6a786122e002da92d3bda711b83f8e5d`。该证据覆盖一段墙的单次非致死写入和移除。多墙、任意有效 HP 及联网交接仍需验证。

同轮用户报告部分单位缺少移动预测高亮。离线标题对战在进入原版移动模式前清除并刷新活动单位的可达格，覆盖双方换阵营及重新进入选格。修正版为 `build/title_pvp_field_objects_move_refresh`，Lua 桩验证两席位刷新调用顺序、场地机关不触发刷新。同一大厅复测中，克伦蒂移动至 `9:12` 后对 `9:11` 施放冰墙，原版在 `8:11` 和 `10:11` 生成各 50 HP 的墙段。用户确认冰墙格不可落脚。此前缺少移动高亮的具体单位及其画面恢复情况尚待确认。日志归档在 `build/title_pvp_field_objects_move_refresh/run-hall-20261201-102527`。

## 双端本地回环

使用 `pwsh -File .\start_pvp.ps1` 启动隔离主客机和本地文件桥。不指定 `-Pak` 时优先选取最新的默认启用行动条构建，其次使用 `build/title_pvp_ready_handoff/TitlePvP_P.pak`，最后选取最新的标题 PvP 构建。默认读取同目录的 `demo-teleport.json`。可用 `-Pak` 指定其他构建，或用 `-NoBridge` 仅启动两个游戏窗口。文件桥运行在当前终端。按 Ctrl+C 结束文件桥及其焦点辅助进程。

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

两条命令分别在两台机器执行并设置本机目录，替换尖括号内占位符。按上述命令用同一主线包准备隔离副本，主机用 `--optional-host`，客机用 `--peer`。主机在提供大厅配置前校验其行动条读桥，客机校验本地写桥。兼容客机默认显示原版条，其他客机继续使用暂停菜单的顺序预览。跨两台机器的 Steam 实测尚待完成。若排查 Steam DLL，使用 `--dll <absolute-path>`。命令 `host --probe` 和 `join <id> --probe` 仅验证通信。

日志分别在两端 Win64 下 `TSMod_TitlePvP.log`，房间命令错误先看桥进程标准输出。关键日志用于依次确认 `host remote confirmed`、`native sequence returned`、`native result`、本地位置 `expected/applied`、`engine handoff` 和胜负。运行 `py mods/tavern_pvp/lab/lab.py status title-pvp`，客机加 `--peer`，可同时看正式存档哈希是否变化。原版大 PAK 通过硬链接提供；只替换隔离目录中的 Mod PAK 和独立测试 EXE。

### 隔离技能实测

每批的 PAK/部署哈希、日志路径、fixture 与归档见 [技能证据](skill-evidence.json) 的 runs；本节只记录操作步骤与结论。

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

Speech 通过状态与属性桥合用，主客均加 `--buff-read`，文件桥启用 `--effects-test --status-bridge --buff-read`。房间确认独立睡眠与沉默结果和原版速度下降行同一结算，缺少属性回报则保留当前租约。测试用六单位、每单位十个状态与完整属性列验证文件桥上限 1024 字符。两端 EXE 补丁组合已通过静态检查。大厅实测中，客机莱昂纳尔两次各扣 3 TP。第一次两名目标同时沉默并降速，第二次两名目标同时睡眠并降速，双端交接至 rev 60。阵容见 [demo-status-compound.json](test-fixtures/demo-status-compound.json)。

Flame Shield 复用同一组合桥，扣 1 TP，状态 `COUNTER_FIRE` 与耐火属性各 2 回合。Delayed Damage 复用普通状态桥，扣 1 TP，记录 `DELAY_DAMAGE_1T`。房间模拟主机回合开始引爆、邻格受伤及状态清除。

Sights Set 自施 2 TP，状态 `AMBUSH_BY_BOW` 1 回合。施术者通过主机原版技能建立射击旗标。回合末射击造成的 HP 变化由原版交接回报提供。双席位回归覆盖自施、镜像、交接伤害和清除，Lua 桩确认待机或攻击结束会执行原版中断回调。

#### Dragon Shield 与客机攻击确认

大厅实测中，主机本尼迪克扣 4 TP，本尼迪克和剑兵各获得 1 次护盾。剑兵被影缝之箭命中后，护盾归零，HP 保持 522。随后黑暗之箭命中，HP 522→359。未受击的本尼迪克跨轮仍保留 1 次。

同一轮中，房间收到客机普攻和 Mighty Strike，主机六次在原版选格阶段退回。日志中 `DecideAITarget()` 返回 0，确认消息却为 `nil`，其中四次还读到上一次保留格 `10:10`，指令目标格为 `10:11`。修正版按原版顺序先执行 `OnStartUnitAction()`，再装载指令、移动光标并等待 0.4 秒。结算前仍核对确认消息、目标格和原版攻击参数。

双端日志记录修艾特普攻令本尼迪克 HP 500→409，剑兵 Mighty Strike 扣 2 TP 并使目标 HP 522→366，双方随后交接至 rev 24。Lua 专项回归覆盖动作启动顺序及错误攻击参数的退回。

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

现有房间协议按原版时长同步，精确状态行记入诊断日志。二进制补丁、房间结算及 Lua 桩通过。大厅实测中，主机安娜扣 1 TP，客机剑兵 HP 522→466，回合开始扣至 436，两端精确读回 `POISON` 3→2 并继续交接。客机「黑暗之箭」三次均未完成主机原版目标确认。随后安娜原地待机回复至 490 HP，房间因旧上限 480 拒绝 rev 42 的回合交接。该轮缺少状态归零记录。

`build/title_pvp_status_handoff` 沿用该阵容与隔离参数。原版武器永久修正行将安娜的房间最大 HP 更新至 490，原地待机后正常交接。客机「黑暗之箭」复用属性增减益的原版动作启动顺序，主机确认目标 `10:15` 并扣 1 TP，客机读回 `BLIND` 2→1→0。主机「投毒」扣 1 TP，客机剑兵 HP 522→444→414→384→354，双端精确读回 `POISON` 3→2→1→0。rev 56 交接给客机修艾特。梅迪娜变体及来源同步仍待后续批次。

`build/title_pvp_status_source` 使用同一阵容。主机安娜投毒命中客机修艾特，双端读到 `POISON source=1-1`。客机修艾特用黑暗之箭命中主机剑兵，双端读到 `BLIND source=2-1`。双方继续交接到 rev 29。该轮只验证普通施术者的原版读取。

#### 精确状态槽同步

`build/title_pvp_status_exact_hall` 使用同一大厅阵容和双端启动参数。房间回归覆盖等时长变体、失效来源、空技能名、错误记录和满阵容长度。Lua 桩覆盖槽回报未对齐时禁止恢复客机输入。两端点 Ready。客机修艾特可从 `9:7` 移到 `10:11`，再对 `10:15` 的主机剑兵使用黑暗之箭。主机安娜可先移到 `9:12`，待修艾特就位后使用投毒。让受术单位待机至状态消失，再核对下一单位接管和预测格。日志应显示原版状态行、施术者、余量和 `attack=0`。该轮主机安娜从 `9:10` 投毒，客机修艾特从 `10:11` 发起黑暗之箭，两招均扣 1 TP。两端都读到各状态 3→2→1→0，命中时施术者分别为 `1-1` 和 `2-1`，技能名均为 0。客机明确读回两个状态归零，双端 rev 68 同步切到客机剑兵。梅迪娜毒变体、同槽复施和施术者阵亡待专门实测。

#### 愈合与周期回血

`build/title_pvp_status_regeneration` 使用 [大厅阵容](test-fixtures/demo-regeneration.json) 和上述异常状态桥启动参数。客机科迪莉娅对 `10:8` 的客机剑兵使用「愈合」，主机于 rev 29 确认，扣 1 TP，剑兵维持 492 HP。两端读回活化 3 回合，状态行为 `REGENE`，施术者 `2-1`，技能 FName 为空。剑兵回合开始，两端 HP 升到 522，两端读回 2 回合并在 rev 36 交接给主机安娜。房间回归覆盖周期 HP 采集，Lua 桩覆盖客机读回门控及到期清除。

#### 道具消耗目录与回报容量

`build/title_pvp_item_cost_gate` 通过 `verify_host_actions`、`verify_fixed_map_battle` 和 `verify_optional_online`。回归核对梅迪娜三条道具技能在两席位的原版和模拟目录中均受库存限制。文件读取接受大于 512 字符的主机结算和交接回报，仍拒绝超长或带尾随内容的报文。

库存副本专项包使用 `build.py --inventory-probe` 构建。隔离主机、客机和本地文件桥均加 `--inventory-probe`。进入大厅后，探针对两阵营的回复药库存分别写入 1 和 10，重复写入 TEAM_A 的目标值，独立读回两个数字，再恢复并读回原值。如果某一阵营的初始数量已等于目标值，探针改写下一档。成功后在两端选 Ready，待机一次并确认交接。双端日志均应有 `Steam PvP inventory probe ... passed=true`。三招道具技能继续受库存门控。

`build/title_pvp_inventory_readback` 双端日志均记录 `baseline=0/0 writes=1/10 repeat=1 read=1/10 reset=0/0 restored=0/0 passed=true`，并在 rev 27 聚焦主机安娜。该批只验证了库存副本读写和后续交接。

库存消费的房间回归使用主机提供的道具 ID、消耗前数量和消耗后数量。两席位的天使之药均接受精确的 10→0，同时同步回血。缺失回报、错道具、错数量、客机自行报告、重复回报和库存不足都被拒绝。原版消费及客机写后读回通过隔离双端补证。

`build/title_pvp_inventory_consume_safe` 使用常规构建和 [大厅阵容](test-fixtures/demo-inventory.json)。主机加 `--optional-host --inventory-probe`，客机加 `--peer --inventory-probe`，文件桥加 `--native-attack --host-actions --optional-targets --inventory-bridge --lab-timers`。让主机安娜或剑兵普攻击伤客机单位，轮到客机梅迪娜且至少有 4 TP 时施放「天使之药」，然后继续交接。主机应回报一次 `@I:ITEM_BATTLE_HEAL_HP_REGULAR:10:0`，客机应记录对应逻辑席位在本地 TEAM_A 上读回 0 并同步回血。该版仅使用库存桥。

`build/title_pvp_inventory_menu_fix` 沿用上面的阵容与启动参数。用户确认客机可施放「天使之药」。客机指令菜单在 rev 25 读到 10 瓶，主机在 rev 26 确认目标 `9:9`，原版序列 168 扣 TP 5→1，只回报一次 `@I:ITEM_BATTLE_HEAL_HP_REGULAR:10:0`。主机在 TEAM_B、客机在 TEAM_A 读回 0 瓶。客机剑兵 HP 338→488，双端在 rev 33 聚焦客机剑兵。原版 EXE 字节校验、Windows x64 桩、Lua 桩和房间回归也已通过。

库存组合版 `build/title_pvp_inventory_composed` 仍用同一库存桥。速效药复用原版行动顺序，下毒额外启用精确状态桥。下毒的隔离主机加 `--optional-host --inventory-probe --status-duration`，客机加 `--peer --inventory-probe --status-duration --status-write`，文件桥用 `--native-attack --host-actions --optional-targets --inventory-bridge --status-bridge`。

对该构建运行 `verify_skill_contract.py`。下毒 308 次转移验证 1 TP、1 枚解毒药丸、`POISON_P019` 五回合、施术者快照，以及缺失状态回报时保留库存。速效药 200 次验证 2 TP、1 枚速度强化药、优先行动标记和主机交接。天使之药另有 294 次回归。三招均覆盖两席位、库存不足、拒绝无效或重复消耗、双端快照。另通过生成 Lua 命令桩、客机读回回归，以及 `verify_status_write_binary.py` 的隔离 EXE 组合静态检查。原版命中和施加结果由模型输入提供，本批未启动游戏。

#### 空格待机和朝向

`build/title_pvp_standby_facing` 在跳过指令后只清理一次格子显示，朝向提交时立即锁定并隐藏光标。主机在移动后打开技能指令，用空格跳过，立即按方向键并确认。检查初次选向响应、攻击高亮是否清除及交接。日志 `facing ready` 记录危险区域刷新及朝向模式就绪的时间，便于定位余下等待。

大厅复测中，用户反馈这次操作顺畅。主机 rev 9、15 的朝向模式初始化各记录约 2 毫秒，日志覆盖站定待机和后续交接。双方在 rev 18 切到客机修艾特。Lua 桩另外验证指令菜单跳过后只调用一次格子清理，且确认朝向时光标已锁定并隐藏。

#### 移动范围和后续场景

移动标志诊断使用 `build/title_pvp_native_move_read` 和 [大厅阵容](test-fixtures/demo-buff-readback.json)。主机加 `--optional-host --move-read`，客机加 `--peer`，文件桥加 `--native-attack --host-actions --lab-timers`。主机在移动选择阶段将光标分别停在高亮内外的空格，核对 `native MOVABLE` 的 true 和 false，随后确认高亮内的落点并待机，检查客机落点和交接。诊断只观测现有原版标志，移动授权仍沿用当前房间规则。

大厅双端日志确认范围外 `7:10=false`，范围内 `8:12=true`。原版确认移动后，`8:12` 的标志已清除。主机 rev 4 和客机 rev 10 均读回本尼迪克从 `9:15` 到 `8:12`，随后轮到客机吉拉。

后续整组可达格诊断在本尼迪克、主机剑兵和客机吉拉的选格阶段分别读到 35、34、28 个空格，与房间集合完全一致。吉拉移到 `8:10`，双端均读回落点。客机待机换到剑兵时，转储显示原版鼠标回调 `10AC3C5` 读取空活动单位的 `+0x68`。修正版 `build/title_pvp_move_range_cursor_guard` 的双端均启用 `--move-read`，回环参数同上。复测重点是吉拉移动并待机后，客机剑兵能否继续选格，以及换人时是否出现残留高亮。

修正版实测中，吉拉移动到 `9:9` 后交接给客机剑兵。剑兵移到 `10:11`，撤回 `10:7` 后再移到 `10:11` 并待机，随后切回主机本尼迪克。崩溃目录未出现新转储。主机 rev 20 同一回合的后续取样出现原版 0 格、房间 44 格，说明需要先确认原版高亮仍在有效阶段，再把全表用于移动授权。目视高亮待用户反馈。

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

## 街区移动与跳跃验收

使用 [街区阵容](test-fixtures/demo-move-effects-street.json) 和隔离构建 `title_pvp_move_effect_acceptance_v2`。主机用 `--optional-host --buff-read --move-read`，客机用 `--peer --buff-read --move-read`。文件桥用 `--native-attack --host-actions --optional-targets --effects-test --buff-read --move-read --lab-timers`。

进入移动选择并等原版危险范围刷新后，`native move range` 记录席位、单位、修订、原点、移动与跳跃效果的剩余回合，以及 Z=0 上的原版 MOVABLE 格、房间可达格和差集。原点没有移动标志时记录 `unavailable`。`native MOVABLE` 在光标移动及原版确认事件时采样。确认会改变原版标志，判断可见高亮时以选择阶段的整表和确认前的光标采样为准。

房间自动回归使用同一阵容。剑兵出生格 `18:0` 的基础可达格为 25，移动加一是 33，跳跃加一是 29，两项一起是 38，移动减一是 18。`16:3` 区分单独跳跃提升与单独移动提升，`23:1` 区分单独移动提升与单独跳跃提升。回归检查移动、撤销、主机报告效果到期后恢复基础范围，以及客机快照中的效果清零。

隔离双端实测到 rev 53。Bird of Prey 给主机剑兵施加移动、跳跃各 4 回合，客机读回 4→3。剑兵从 `18:0` 走到新增高亮格 `16:3`，两端落点一致。客机艾拉德尔发起 Sprint，主机扣 1 TP，客机读回移动提升 3 回合并移到 `12:24`。弗拉纳甘施放 Fortress 后，客机读回物防提升、移动下降各 3→2，主机带移动下降时原版与房间均为 18 格，并成功落脚。自然归零仅由房间回归覆盖。

同一主机剑兵由基础的原版 19 格、房间 25 格，增加到受术后的原版 29 格、房间 38 格。用日志中的占位重放，将该剑兵的模型基础移动从 5 调到 4，可逐格复现这两次原版读数。本尼迪克有相同现象，弗拉纳甘使用现有基础移动 4 即能复现。客机剑兵 rev 19、37 的 `21:24` 及艾拉德尔增益后 rev 45 的 `20:24` 属于原版标记而房间未准入的格。街区范围一致性验收仍待修正，未采到对上述格实际按下确认的记录。见 [双端证据](skill-evidence.json)。

### 原版高亮与房间准入复验

隔离房间 `2792edaf3eb6` 判定未通过。客机剑兵从 `17:24` 选择 `19:24` 和 `21:24`，两格在确认前均读到原版 `MOVABLE=true`。原版发出确认事件后，客机按同步范围拒绝，单位留在原点。对照格 `18:24` 与 `20:24` 均成功落脚并撤销，双端读回同一位置。

原版白盒把 `19:24` 定义为高度 3 的 `MAGMA`，房间的街区地形白名单将它排除，直接横向路径也因此中断。用上一轮日志重放，仅在房间地图副本中加入该格，客机剑兵的 `21:24` 与 Sprint 后艾拉德尔的 `20:24` 便从拒绝变为接受。原版范围以外仍有房间独有格，复验维持原构建的准入逻辑。双端日志和构建哈希见 [技能证据记录](skill-evidence.json)。

主线构建 `build/title_pvp_movement_skills_main_v4` 可用 `start_pvp.ps1 -BuffRead -Pak build/title_pvp_movement_skills_main_v4/TitlePvP_P.pak -Match docs/test-fixtures/demo-move-effects-street.json` 启动。两端使用同一构建的 39 槽原版效果回报。主线回归通过 73 条结算与 102 条准入契约，另通过街区高差、撤销及效果归零的房间专项。奥罗拉 `WIDE_SLASH` 和德西玛尔 `HP4_ATK` 的形状和效果来自原版数据，逐招命中和客机效果读回尚无实机记录。

## 已接入技能的有限状态验证

以下为一次历史基线回归的冻结记录，具体条数已过时；当前统计以 [机制矩阵](coverage.md) 的自动块和 [技能证据](skill-evidence.json) 为准。方法为枚举指定事件在每个可达协议状态中的转移，并与生产房间逐步对照。

- 72 条覆盖选择、主机撤回或中止、结算、双端快照和交接，共 17,136 次转移检查。生成的 Lua 目录和原版命令分派还通过四种 Lua 桩场景，分别检查目标确认、原版拒绝、参数不符和保留格不符。
- 其余 69 条覆盖各技能启用所需的房间配置、提交权限、过期请求、不完整回报、撤回和中止，共 3,312 次转移检查。合法效果结算沿用逐技能记录中列出的专项自动回归或实机证据。

有限模型从本回合剩余一次行动的状态出发，使用固定时钟。原版命中、伤害、治疗、TP 变化及位移由测试场景给出。验证范围是联网指令和状态传递，本轮未启动游戏。逐招结果及构建哈希见 [技能证据记录](skill-evidence.json)。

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

`build/title_pvp_shared_native_receipts` 打包并核验 11 项资源，暂存目录检查通过。生成的 `deployment.json` 与 `title_pvp_effect_contracts` 字节一致。

| 检查范围 | 验证结果 |
| --- | --- |
| 房间和本地双文件桥 | 固定大厅走到模拟胜负。原版目标退回、Teleport、Swap、蓄力、异常状态、范围火冰、TP 及回合优先级回归通过。 |
| Lua 5.1 桩 | 两种主机回报继续兼容现有字段。交接缺少增益读数时等待，读数恢复后按原顺序回报熄火、地形反应、异常状态及增益。客机等待和本地读回门控通过。 |
| 隔离二进制检查 | 选向分支、地形、异常状态读写和过量治疗回归通过。 |

本轮验证的证据来自房间模拟、文件桥、Lua 桩及隔离二进制检查。当前构建的双端原游戏通关仍待实测。

## 状态类第二批与代码洞扩容

`build/title_pvp_skills_b6` 打包并核验 11 项资源。客机状态写入器的选择器表和行名迁入共享 `.tsinv` 段，并与库存桥共用映射；原代码洞只保留写入逻辑。

| 检查 | 结果与类型 |
| --- | --- |
| verify_status_write_binary | 通过（真实 Steam EXE 副本）。新增四行选择器、行名偏移、库存桥共存、回退哈希恢复原版。 |
| verify_host_actions | 通过。掩护（自身/队友）、守护、时间停止的双席位精确状态回报；掩护报告 9，守护 3，时间停止 2 且施术者不受影响。 |
| verify_skill_contract | 通过。72 条结算与 96 条准入契约，含新增状态类的准入与命令分派。 |
| fixed_map、optional_online、engine_ice、tp_skills、turn_priority | 通过。主机权威、位移、地形、TP 与行动顺序无回归。 |
| turn_model、bulwark_sync、effects_probe、optional_selection_binary、remote_weapon_lua、spectator_lua | 通过。房间、Lua 桩和隔离二进制无回归。 |

证据来自隔离 EXE 二进制补丁、房间模拟与 Lua 桩。四条技能的双端原游戏实机确认待补。见 [技能证据](skill-evidence.json) 的 `2026-12-01-status-class`。

复跑自动化：

```powershell
python mods/title_pvp/tests/verify_host_actions.py build/title_pvp_skills_b6
python mods/title_pvp/tests/verify_skill_contract.py build/title_pvp_skills_b6
python mods/title_pvp/tests/verify_status_write_binary.py "E:\SteamLibrary\steamapps\common\TRIANGLE STRATEGY\TRIANGLE_STRATEGY\Binaries\Win64\TRIANGLE_STRATEGY-Win64-Shipping.exe"
```

实机验证：

```powershell
pwsh -File .\start_pvp.ps1 -Pak build\title_pvp_skills_b5\TitlePvP_P.pak -Match docs\test-fixtures\demo-status-class.json -StatusBridge
```

两个窗口进入「自定义对战 → Load Steam match」并点 Ready。第一队由主机控制：p001 瑟雷诺亚、p023 弗拉纳甘、p029 琥珀；第二队为三名剑兵。依次验证：

1. 瑟雷诺亚用「掩护」选中弗拉纳甘，扣 2 TP；受保护者显示 `COVER`，瑟雷诺亚显示 `COVER_MASTER`，客机同样读到。
2. 弗拉纳甘用「掩护」选中瑟雷诺亚，复跑同一状态槽。
3. 弗拉纳甘用「守护」自选，扣 4 TP；两端显示 `CHANGE_AROUND_UNIT_PARAM` 3 回合。
4. 琥珀用「时间停止」，扣 3 TP；施术者以外的存活单位显示 `STOP` 2 回合，琥珀仍能继续行动并正常交接。
5. 推进一回合，确认状态回合数递减，客机指令与移动未残留。

需要反向验证客机施放时，改用 `docs\test-fixtures\demo-status-class-peer.json`，技能单位在第二队，其余步骤相同。两端 `TSMod_TitlePvP.log` 与文件桥输出保留用于归档。

## 离线脚本施法探针

`build/title_pvp_skill_probe*` 用 `--skill-probe` 打包。探针只在隔离离线主机生效：运行时 Win64 目录存在 `TSMod_TitlePvP.skill-probe`（内容 `trace`）、`TSMod_TitlePvP.txt`（本地布阵串）和 `TSMod_TitlePvP.skill-cast`（施法脚本）时加载，按脚本选技能、选目标、施放，未列出的单位自动待机，结果写入 `TSMod_TitlePvP.log`。

施法脚本每行：`cast <side>-<slot> <技能键/commandId/AttackParam> <x>:<y>`。技能列优先按 `nativeSkills` 的键匹配，应写完整 `BATTLE_ABILITY_*`；短名（如 `COVER_P001`）匹配不到时记为 `rejected ... catalog`。

```powershell
py mods/title_pvp/build.py build/title_pvp_skill_probe --skill-probe
py mods/title_pvp/tests/run_skill_probe.py --pak build/title_pvp_skill_probe/TitlePvP_P.pak
```

`run_skill_probe.py` 写入标记后启动隔离主机，并默认自动驱动原生标题菜单：回车露菜单、上 5 次回到「新游戏」、下 3 次到「自定义对战 / 制作人员」，点击确认后再点「Play PvP」（`--no-auto-enter` 可关闭，`--enter-delay` 调整标题等待秒数）。探针模式下 `battlebase_append.lua` 会跳过「Player N - take control」交接弹窗，之后全自动施放。日志关键行：`PvP skill probe ready`、`begin`、`ok/reject`、`native`、`reposition`，以及 `cast <技能> | ... -> ...` 快照。启动隔离主机前必须先关闭正式游戏，否则 lab 拒绝启动。

2026-12-01 实机（`build/title_pvp_skill_probe12`，真实引擎）：7 招全部 `native/ok`。
- TIME_BREAK：除施术者外全场获得 STOP，施术者 TP 3→0。
- DOUBLE_TURN：获得 ACT_TWICE，TP 3→0。
- COVER_P001：施术者 COVER_MASTER、友军 COVER，TP 3→1。
- COVER：干净状态单独施放正常（施术者 COVER_MASTER、友军 COVER）。换到第三名友军时正常转移，且同一单位可同时带 COVER 与 COVER_MASTER。仅“互相掩护”（A 掩护 B，又让 B 掩护 A）时引擎会解除旧配对且不重建，判定为禁止互掩护的机制，不是探针问题。
- GUARDIAN：干净状态单独施放正常施加 CHANGE_AROUND_UNIT_PARAM；施术者带 TEMPTATION 时不出现。判定为魅惑改变临时阵营/控制后友方光环不施加的真实交互，设计口径待确认。
- GOLD_RUSH / WHISPER：原版最大射程 4，初始阵营相距约 8；探针用快照重定位靠近目标后施放成功，命中 TEMPTATION。

Lua 桩回归：`py mods/title_pvp/tests/verify_skill_probe.py`。

## 关闭技能第一批

`build/title_pvp_skills_a_final` 打包并核验 11 项资源。本轮把三条可复用既有接口的关闭技能接入：翠西 `DOUBLE_TURN` 走自身额外行动，莱昂纳尔 `GOLD_RUSH` 与 `WHISPER` 复用魅惑状态桥。

| 检查 | 结果与类型 |
| --- | --- |
| verify_host_actions | 通过。双席位测试自身 ACT_TWICE 结算后进入额外行动集合，主机交接追加行动；两招魅惑分别读回一回合 `TEMPTATION_1T` 与 `TEMPTATION`，交接后由原版结算队友伤害。 |
| verify_skill_contract | 通过。72 条结算契约与 96 条准入契约，共 21,744 次状态转移。 |
| fixed_map_battle、optional_online、engine_ice、tp_skills、turn_priority | 通过。主机权威、位移、地形、TP 和行动顺序无回归。 |
| turn_model、bulwark_sync、effects_probe、optional_selection_binary、remote_weapon_lua、spectator_lua | 通过。房间、Lua 桩与隔离二进制检查无回归。 |

证据来自房间模拟、Lua 桩和静态/二进制检查。三条技能的双端原游戏实机确认待补。见 [技能证据](skill-evidence.json) 的 `2026-12-01-skills-batch-a`。

## 关闭技能第三批：属性增益

`build/title_pvp_buffs`（`--skill-probe`）接入 5 条以原版 `BuffEffectId` 结算的关闭技能：本尼迪克 `Bird of Prey`、艾拉德尔 `Sprint`、奥罗拉 `Wide Slash`、弗拉纳甘 `Fortress`、德西玛尔 `HP4_ATK`。`buff_schema.py` 新增 `MOV_UP_II`、`JMP_UP_II`、`DB_MOV_DOWN_II`、`DB_AGI_DOWN_II_M`、`DEF_UP_II_L`；`original_combat.py` 允许带增减益的 `FRONT3` 与 `EXISTS_UNIT_HP4` 伤害招；`sync_match.py` 的 `reachable()` 按 `MOV_UP_II`/`DB_MOV_DOWN_II` 调整移动预算、按 `JMP_UP_II` 调整跳跃，客机提交移动前使用同一批可达格。

| 检查 | 结果与类型 |
| --- | --- |
| verify_skill_contract | 通过。73 条结算契约、105 条准入契约，共 1600/630 次状态访问与 17,396/5,040 次转移断言。 |
| verify_engine_ice | 通过。新增移动增益使房间可达格严格扩增、减速严格收缩；原有增益与冰火回归无变化。 |
| verify_host_actions、verify_skill_probe、verify_spectator_lua、verify_remote_weapon_lua、verify_field_objects | 通过。房间、Lua 桩、客机等待与场地对象无回归。 |
| 真实引擎探针 | `build/title_pvp_buffs` 隔离主机，5 招均 `native/ok`：`MOVE_UP_2` TP 4→3；`MOV_UP_P008` TP 3→2；`FORTRESS_P023` TP 3→2；`WIDE_SLASH` TP 3→1（该次未命中）；`HP4_ATK` TP 3→1、目标 HP 500→354。 |

探针只确认施放、费用和直接伤害；增益时长与客机镜像由 `verify_engine_ice` 和增益桥覆盖。日志见 `build/title_pvp_buffs/run-skill-probe.log`，证据见 [技能证据](skill-evidence.json) 的 `2026-12-01-buff-skills-b`。

## 关闭技能第四批：火点与冰面

`build/title_pvp_terrain`（`--skill-probe`）复用既有地形桥接入芙蕾德丽卡 `Blazing Chains` 与克伦蒂 `Glacial Moon`。`original_combat.py` 把 `FLAME_CHAIN` 归入 `fire_point`、把半径二的 `ICE_SPECIAL` 归入 `ice_area`，并把强化解除（`DB_UN_BUFF`）作为零回合增益回报放行。客机按原作回报的地形格和增益时长同步。

| 检查 | 结果与类型 |
| --- | --- |
| verify_skill_contract | 通过。73 条结算契约、107 条准入契约，共 1600/642 次状态访问与 17,396/5,136 次转移断言。 |
| verify_engine_ice | 通过。新增冰川月用例确认半径二冰面只取原作回报格、目标增益被零回合回报清空；既有火点/冰面/移动增益无回归。 |
| verify_host_actions、verify_spectator_lua、verify_remote_weapon_lua、verify_field_objects | 通过。 |
| 真实引擎探针 | `build/title_pvp_terrain` 隔离主机，2 招均 `native/ok`：`FLAME_CHAIN` TP 3→1、目标 HP 487→312；`ICE_SPECIAL` TP 3→0、三名敌人受伤（312→63、553→359、522→351）。 |

探针不读取地形，燃烧格与原作一致由房间地形回报与契约覆盖。日志见 `build/title_pvp_terrain/run-skill-probe.log`，证据见 [技能证据](skill-evidence.json) 的 `2026-12-01-terrain-skills-c`。

## 保留的实机观察

- **`title_pvp_buff_mirror` 大厅回环。** 本尼迪克对 `10:15` 的主机剑兵施放 Bulwark，扣 TP `3 → 2`，主机回报强化双防各 3 回合。客机逐项读回强化物防 `DEF_UP_III_S` 和强化魔防 `MDF_UP_III_S`，rev 8、11、23、35 依次为 3、2、1、0。双方基础双防均为 0，rev 35 均切至客机克伦蒂。

- **`title_pvp_stat_buffs_v2` 大厅回环。** 主机本尼迪克对 `10:15` 剑兵结算 Raging Beast，TP `5 → 3`，强化力量和魔攻各 3 回合。客机 rev 26 的逐项读回均为 2。客机吉拉先后确认 Haste 落点 `10:7`、`10:8`，主机光标到格后，确认消息均为 nil，保留格依次为 `0:0`、`10:15`。现有证据范围截至两端退出时的 rev 28。PAK 与双端日志见 [实测批次记录](skill-evidence.json)。

- **`title_pvp_stat_target_diag` 大厅回环。** 主机本尼迪克扣 TP `3 → 1`，回报强化力量和魔攻各 3。客机逐项读回 2、1、0，rev 43 两项归零，rev 46 再次换人。客机吉拉对自己和同队剑兵施放 Haste 时，主机当前单位与请求一致，双方队伍均为 1，命令与攻击参数均正确，原版未提交目标。主机原版保留格仍为上一技能的 `10:15`。双端日志见 [实测批次记录](skill-evidence.json)。

- **`title_pvp_haste_action_start` 大厅回环。** 客机吉拉先在 `8:7` 自施 Haste，随后两次对 `10:7` 的客机剑兵施放。主机三次均收到原版目标确认并各扣 1 TP，客机读回 4 回合，包括剑兵的刷新。rev 71 吉拉的速度增益归零，两端交接到主机本尼迪克，剑兵仍剩 2 回合。用户在首个增益到期后结束测试。双端日志见 [实测批次记录](skill-evidence.json)。

- **`title_pvp_delay_outcome` 大厅回环。** 客机延斯从 `11:11` 投网目标剑兵 `11:15`，主机原版结果表记录 `hit=true miss=false`，TP `3 → 2`，所有单位 HP 保持原值。用户观察剑兵从主机行动条第 2 位降到第 4 位，下一单位由主机交接给克伦蒂。

- **`title_pvp_weapon_movement` 大厅回环。** 克伦蒂从 `9:7` 移到第 5 格 `9:12`，客机 rev 13、主机 rev 14 均读回该落点。克伦蒂在该格发起范围冰魔法，主机结算，客机逐格读回四格冰，再交接给延斯。

- **`title_pvp_snow_readback` 大厅回环。** 客机延斯从 `11:11` 选主机剑兵 `11:15`，主机序列 147 扣 TP `3 → 2`，客机收到回报后继续交接。主机依序选中奈维、克伦蒂、延斯、剑兵。日志未采集施法前的行动条，需补命中和前后顺序证据。随后剑兵站到冰格 `10:13`，客机克伦蒂选它施放 Icy Tomb。主机序列 82 扣 TP `5 → 2`，剑兵 HP `522 → 314`，回报 `@R:I10:13`。客机读回该格融冰和伤害，快照保留相邻空冰格 `10:14`，随后继续交接。

- **`title_pvp_snow_clear` 街道回环。** 吉邦娜在 `16:1` 选 `18:1`，主机序列 199 扣 TP `3 → 0`，结冰回报含 `17:1;18:1;19:1;20:1`，清雪回报为 `@R:N17:1;N18:1;N19:1;N20:1`。客机两类回报均逐格读回 `applied=true`。主机下一单位回报 `2-2`，客机延斯进入命令阶段，之后继续交接。该次施法各单位 HP 未变化。

- **`title_pvp_area_ice`。** 主机奈维 rev 4 在 `9:15` 施法，原版序列 30 回报 `8:15;9:14;9:15;9:16;10:15`。客机克伦蒂 rev 13 在 `9:10` 施法，主机回报 `8:10;9:9;9:10;9:11;10:10`。两次 TP 均 `3 → 1`，客机十条 `ice mirror` 均为 `applied=true`。克伦蒂随后移到 `8:8`，rev 18 交接给客机剑兵。

- **换位后的剑兵移动与攻击。** 同一场回环中，客机剑兵从交换后的 `10:10` 发起移动，rev 40 读回 `7:9`。rev 41 再次从本地 `10:10` 校正至 `7:9`。主机随后回报剑兵仍在 `7:9`，主机方瑟雷诺亚 HP `496 → 281`，剑兵 HP `522 → 461`，客机 rev 42 显示同一结果，rev 44 交接给主机剑兵。`title_pvp_spectator_readback` 增加取消观察选择后的第二次读回，Lua 桩通过，仍需实机验证旧格回退是否消失。

- **`title_pvp_charge_line` 大厅回环。** 两端 Ready 后，主机移动两名单位并通过原版 CT 交接给客机琥珀。客机传送剑兵，主机确认 `11:7 → 9:9`，序列 107 回报琥珀 TP `3 → 1`。客机 rev 13 读回剑兵 `9:9`，随后琥珀移动至 `10:10` 并交接。客机在 rev 30 发起换位，主机序列 214 回报琥珀 `10:10 → 9:9`、剑兵 `9:9 → 10:10`、TP `3 → 1`。客机 rev 31 经 `8:15` 中转，读回两者目的地。下一条客机命令为 `wait east`，主机正常交接。客机 rev 34 一度读到琥珀在 `9:11` 并立即校正至 `9:9`。换位后移动的输入分支仍需复核。

- **Teleport 旧回环。** 客机先记录 `OPTIONAL_EFFECT_ATTACKTARGET_MOVE → UNIT_WORK_CANCEL`，重选才有 `UNIT_WORK_END`。主机记录 `host original secondary confirmed 11:7 → 11:11`，攻击序列 107，随后回报施术者 TP 3→1。客机记录剑兵 `local=11:7 expected=11:11 applied=11:11`。两边之后继续移动与攻击。
- **Swap Unit 旧回环。** 主机序列 214，原版施术者 `9:7 → 11:7`、剑兵 `11:7 → 9:7`、TP 3→1。客机最初在 rev 13 持有旧格，rev 14 提交移动，rev 16 已能应用剑兵新格并纠正施术者。用户观察最终对齐，提到焦点可能导致延迟。日志证明过早开放输入，未单独证明焦点是根因。新格位写入和等待门控属于后续版本。
- **保留版启动。** 保留两份 profile 已就绪的记录。隔离 runtime 的游戏日志在新 launch 时会清空重建，不宜用当前空日志否定以前已经记录的结果。

## 新增技能与共用效果接口

时间停止的隔离双端归档见 `build/title_pvp_status_live_review_v4/run-hall-47c64b0a9dd3`。rev 23 主机原版序列 213 扣 3 TP。客机对非施术者的五人逐一读回 STOP 2→1→0。琥珀在 rev 25 能继续移动，双方在 rev 39 把焦点交给瑟雷诺亚，rev 44 交给弗拉纳甘。本局无庇护施放记录。

庇护在整合候选房间 `6a19656852df` 通过主机执行、客机原版读回和交接。rev 34 原版序列 212 扣 4 TP（5→1），弗拉纳甘读回 `CHANGE_AROUND_UNIT_PARAM` 3 回合，来源为自身，原版技能名为 `BATTLE_ABILITY_GUARDIAN`。客机匹配同一状态及来源，rev 36 两端确认弗拉纳甘从 `10:12` 移至 `10:13`，rev 39 两端焦点交给客机剑兵。原版自然到期、相邻队友伤害减免和客机主动发起另记。归档在 `build/title_pvp_effect_integration/run-hall-6a19656852df`。

## 有难同当的配对状态

`build/title_pvp_cover_pair` 同时开放瑟雷诺亚与弗拉纳甘的「有难同当」。主机按原版执行，报告受保护者的 `COVER`（原版内部时长 99、施术者来源与技能 FName）及施术者的 `COVER_MASTER`（2 回合、受保护者来源）。房间按快照校验唯一的双向来源。客机先清理过时的配对，用原版攻击上下文安装受保护者的状态，再读回原版生成的计时状态，只有两边完全一致才继续接受输入。计时修正只更新仍指向对应受保护者的既存槽。

本地候选通过两种技能的准确快照、清除与交接回归、73 条结算与 107 条准入契约，以及客机 Lua 的回读、计时、清除和高亮回归。隔离 Steam EXE 检查原版调用地址、分支及状态与库存补丁的组合回退。双端使用大厅 `demo-status-class.json`。先由瑟雷诺亚对相邻的弗拉纳甘施放，再由弗拉纳甘对琥珀施放，观察两种技能来源。敌方剑兵攻击受保护者时保持施术者在两格内，核对原版伤害分担。推进至施术者的后续回合观察到期，并让原施术者改选第三人核对旧配对解除。客机主动发起使用 `demo-status-class-peer.json`。

首局 `d3330f722a54` 的主机仅结算一次弗拉纳甘对琥珀的施放。主机保存正确的技能来源 `h`，客机计时槽正确，但受保护者的技能 FName 读为 `unmapped(11773642/16777216)`，导致同一修订反复拆装并阻塞交接。双端原始日志在 `build/title_pvp_cover_pair/run-hall-d3330f722a54`。

`build/title_pvp_cover_pair_v2` 将写桥标记移出 FName 的栈槽。客机对单个房间修订只执行一轮配对写入，后续轮询继续精确读回，匹配后恢复输入。原版 EXE 字节回归、模拟实测坏值的 Lua 回归、房间回报、73 条结算、107 条准入及 11 项打包资源验证通过。隔离大厅 `75299500a227` 已实测两种技能的双端配对读回。弗拉纳甘施放后客机读回 `h`，只安装一次，随后剑兵接管、移动并攻击琥珀。主机报告弗拉纳甘与琥珀各损失 90 HP，客机同步两笔伤害。瑟雷诺亚施放后客机读回 `e`，亦只安装一次。弗拉纳甘同时持有两个不同方向的护卫状态后，在修订 45 的客机本地回合推进中提前清除了琥珀的护卫。主机仍报告计时 1，客机当时限制同一修订的任何再次写入，导致客机等待同步。日志保存在 `build/title_pvp_cover_pair_v2/run-hall-75299500a227`。

`build/title_pvp_cover_pair_v3` 在客机原版行动顺序追赶期间暂缓配对写入，抵达主机指定行动者后再对齐。此时只对写入后仍无法读回的修订停止重试，已成功读回的配对可在客机本地提前到期后恢复。Lua 回归覆盖上述两条路径。双端复测 `59fb83ec90ce` 先由瑟雷诺亚保护弗拉纳甘，再由弗拉纳甘保护琥珀。两次剑兵命中分别触发每人 185 和 74 HP 的分担，双端同步。瑟雷诺亚下一次待机后，修订 57 双端读回计时 2→1，弗拉纳甘的计时仍为 2。客机本地追赶期间曾短暂递减，恢复主机快照后继续接受操作，双端最终对齐到修订 70。自然归零由房间与 Lua 回归覆盖，这次实机结束时仍有有效配对。归档在 `build/title_pvp_cover_pair_v3/run-hall-59fb83ec90ce`。

## 自施额外行动与 Gold Rush 金钱对照

- `build/title_pvp_double_turn_self` 通过双席房间回归、73 条结算与 103 条准入契约。翠西仅可选自身，扣 3 TP。本尼迪克仍按原路径选择其他队友。验证翠西时，记录自施当轮、下一次正常行动和同一轮追加系列，检查追加时移动与行动次数重置、TP 沿用且此后能正常交接。
- `build/title_pvp_extra_series_whisper` 通过 73 条结算与 104 条准入契约。两席均验证 Whisper 命中时的两回合精确魅惑、未命中仍耗 1 TP、主机独占回报及强制行动交接。客机命令用生成目录的原版参数与坐标在 Lua 桩中重建。Act Again 与 Whisper 的真实引擎路径仍待实测。
- 旧隔离验证包使用两端各自的原版余额。新余额协议见 [双席战斗余额](#双席战斗余额)。
- `build/title_pvp_gold_rush_probe` 在隔离版开放莱昂纳尔 Gold Rush，复用一回合魅惑状态行。大厅阵容 `demo-gold-rush-host.json` 和 `demo-gold-rush-guest.json` 随验证包提供。使用 `start_pvp.ps1 -StatusBridge -NoNativeTurnBar` 并显式传入对应的 `-Pak` 和 `-Match`。
- 两端隔离 Win64 目录各有 `TSMod_GoldRush.funds`。高余额轮已从两端原版读回 0 → 10000。之后用相同主机阵容和站位设为 0 再试。以各自 `TSMod_TitlePvP.log` 中的 `configured` 实际读回和 `verified=true` 确认金额生效。如果读回为 nil 或设置未验证，保留原始日志。可随后交换主客余额，用客机阵容对比客机预测与主机权威结算。
- 让莱昂纳尔攒足 4 TP，保持相同目标、站位与高度，范围内安排两名相邻敌人及一名友军。先记录技能可选性、预测和提示，确认后比对主机 `Gold Rush funds before/after`、`Steam PvP native result` 与客机 HP、魅惑和后续轮转。若零金时技能不可选，也记录原版提示及当时读回的余额。本轮已完成有款可施放、扣款后余款不足无法再次施放的对照。修订 42 主机余额 10000 → 2500，TP 5 → 1，两名敌人各受 362 点伤害。客机读回两名敌人的一回合魅惑，随后同步原版强制行动与状态清除。再次轮到莱昂纳尔时日志显示至少 4 TP，用户确认技能因余额不足无法再次施放。本轮未单独执行零余额开局或客机主动施放。归档位于 `build/title_pvp_gold_rush_probe/evidence`。

## Blazing Chains 与 Glacial Moon

`build/title_pvp_elemental_dispel` 使用 `-BuffRead` 启用属性和施法时的地形回报，可加 `-StatusBridge` 记录独立状态。合并版的本地文件桥还支持 `-SkillBridge`，用于同时启用增益同步和完整地形反应，自然熄火与融雪同步依赖这一地形桥。该组合与异常状态桥分开运行。Steam 对战入口尚未开放增益桥。

- 房间模型覆盖双席发起、主机回报伤害和 TP、Blazing Chains 的单格火与移动下降，以及 Glacial Moon 的半径 2 冻格和多个正面效果清除。Glacial Moon 的原版攻击表仅开启移除全部正面增益。用例同时保留目标既有减益、独立中毒和友军、未命中及圈外敌军的增益。缺失或越界回报保持当前租约和战场状态。
- Lua 桩覆盖半径 2 的轴向与斜向格，客机逐 ID 清除归零的增益并读回，同时保留减益。未启动原版游戏。
- `verify_engine_ice.py` 修改原版攻击表重建技能目录，确认半径改为 1 或范围改为单点时，地形和驱散准入均失败。同时移除全部减益的配置也会被拒绝。
- `verify_skill_contract.py` 通过 73 条结算与 107 条准入契约。房间和 Lua 专项以及 `verify_stage.py` 均通过。

## 双席战斗余额

- 布阵器的「起始战斗余额」两栏或对局 JSON 的 `battle_funds: [5000, 10000]` 按主机、客机顺序配置。两项均为 0 到 100,000 的整数。两栏都留空可导出旧格式。战斗余额独立于部署预算。
- 隔离双端用 `start_pvp.ps1 -StatusBridge -NoNativeTurnBar`，显式传入 `build/title_pvp_battle_funds_v3/TitlePvP_P.pak` 和 `docs/test-fixtures/demo-battle-funds.json`。Steam 主机使用 `--native-attack --host-actions --status-bridge`，主客均需兼容的隔离状态桥。跨机器 Steam 实测待完成。
- 房间将两席余额放进快照。打开莱昂纳尔指令菜单时，Lua 临时提供本机席位余额。主机处理客机施放时，按客机余额重建原版确认和结算。如果原版已扣 7,500，就采用原版扣款。若客机出招时原版余额保持不变，则必须读到准确的 TP 消耗和敌方命中或未命中，房间才通过 `@G:<席位>:<扣前>:<扣后>` 一次扣费。两条路径均恢复运行时原余额，再提交 HP、格位及状态回报。
- v2 大厅修订 41 确认客机的原版技能序列已执行，金币仍为 10,000，旧版因此执行 `native_abort`，双端显示平局。修订 42 的快照余额仍为 5,000／10,000。日志与快照在 `build/title_pvp_battle_funds_v2/evidence`。
- v3 的 Lua 桩覆盖原版扣款、房间补扣、原版未命中，以及错误 TP、无目标结果和异常部分扣费。大厅实测修订 41 中，客机莱昂纳尔扣 4 TP，主机剑兵 HP 从 522 降至 160，客机在修订 42 读回一回合魅惑，并在修订 50 读回清除。双端修订 77 仍显示主机 5,000、客机 2,500，莱昂纳尔已回到 5 TP，用户确认无法第二次施放。日志和快照归档在 `build/title_pvp_battle_funds_v3/evidence`。

### 回合 TP 重复回复

v3 的主机日志在莱昂纳尔扣至 1 TP 后，下一次交接回报 2，房间又加至 3。再下一次交接回报 4，双端快照为 5。修正版 `title_pvp_native_tp_handoff` 直接采用完整交接的主机 TP。双席房间回归覆盖首回合 2 TP、施放扣 4 TP、随后四次自身交接按 1 → 2 → 3 → 4 → 5 恢复，以及余额不足拒绝再次施放。技能契约、Lua 桩、双文件桥与打包校验均通过。修正版未启动游戏。
- v3 实测命令显式关闭了原版行动条。用当前主线构建复测余额与行动条时，仅传入 `-StatusBridge`，由启动器默认启用行动条。客机可操作回合的 `guest native bar` 日志应出现 `queue=true`。两项功能各有双端实测，余额施放与原版行动条同场仍待复验。
