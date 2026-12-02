# 隔离运行与回归基线

[实验索引](README.md) · [现行构建与验证](../testing.md)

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

## 历史构建索引

| 目录 | 可复现结论 |
| --- | --- |
| `build/title_pvp_pending_observe` | 最新已部署隔离包。等待功能已自动，双窗口启动过，尚未实测该功能。 |
| `build/title_pvp_handoff_audit` | 本次由实际源重新打包且通过检查。未部署和未启动。 |
| `build/title_pvp_fixed_map_v2` / `title_pvp_fixed_map` | 新版客机空格中转自动验证 / 旧版主机交换实机。 |
| `build/title_pvp_optional_online` | Teleport 隔离双端实机通过，后续可移动和攻击。 |
| `build/title_pvp_interrupt_rotation_probe` | 离线原生回调与陷阱预览诊断包。 |
| 其他版本和 ZIP | 历史产物。较新的文件日期不代表源码版本和测试覆盖。 |

历史构建的 `stage/` 已清理。手动运行 `verify_stage.py` 时使用带 `--keep-stage` 的新构建。

## 自定义人数对局存档

运行新构建目录中的 `planner.py`，点「打开对局」载入现有 JSON，也可以直接在两侧摆放单位再导出。存档沿用 `teams` 数组，双方名单各自决定实际出战人数。常规构建每队可放 1 至 9 人，仍受本侧部署格、金币预算及英雄唯一性限制。例如港口第二队只有 6 个有效部署格。网络对局使用 `start_pvp.ps1 -Pak <构建 PAK> -Match <对局 JSON>`，游戏内按现有流程加载并 Ready。

`--max-units N` 可在构建时设定更低上限，适用范围为 1 至 9。网页竞拍默认仍是每队 3 个名额，显式构建参数也可覆盖该上限。旧游戏内短格式配置仅能使用地图自带的部署点，超过就需要由布阵器导出含坐标的配置。

`verify_saved_rosters.py` 对大厅 81 种有序人数配对检查存档、生成 Lua 加载、房间 Ready、主机交接和客机快照，并拒绝空队、超员和过长配置。本批使用自动验证，未启动原版游戏。

### 3v2 大厅完整实机

`build/title_pvp_roster_e2e` 使用 [3v2 阵容](../test-fixtures/demo-compound-3v2.json)、地形和增益桥以及原版行动条，两端从标题加载并自动 Ready。脚本先由主机吉拉自施加速、芙蕾德丽卡对客机剑兵施放燃烧锁链，再由客机克伦蒂对吉拉施放冰月。之后双方移动与普攻，在 rev 98 客机剑兵击倒主机最后一名弓兵，两端分别记下 Defeat 和 Victory。

- 加速扣 1 TP，客机读回 4 回合。燃烧锁链扣 2 TP，客机剑兵 HP 522→297，移动下降读回 3 回合。大厅目标格回报 `dry`，该场未覆盖起火。
- 冰月扣 4 TP，命中三名敌人，客机读回全部 13 个冻格。吉拉 HP 294→132，主机结算前后均回报 3 回合加速，后续客机读回正常倒计时。离线原版玩家结算也保留加速，见 [冰月驱散对照](field-terrain.md#冰月驱散对照)。

## 早期双端启动与 Steam 对照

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

## 已接入技能的有限状态验证

以下为一次历史基线回归的冻结记录，具体条数已过时；当前统计以 [机制矩阵](../coverage.md) 的自动块和 [技能证据](../skill-evidence.json) 为准。方法为枚举指定事件在每个可达协议状态中的转移，并与生产房间逐步对照。

- 72 条覆盖选择、主机撤回或中止、结算、双端快照和交接，共 17,136 次转移检查。生成的 Lua 目录和原版命令分派还通过四种 Lua 桩场景，分别检查目标确认、原版拒绝、参数不符和保留格不符。
- 其余 69 条覆盖各技能启用所需的房间配置、提交权限、过期请求、不完整回报、撤回和中止，共 3,312 次转移检查。合法效果结算沿用逐技能记录中列出的专项自动回归或实机证据。

有限模型从本回合剩余一次行动的状态出发，使用固定时钟。原版命中、伤害、治疗、TP 变化及位移由测试场景给出。验证范围是联网指令和状态传递，本轮未启动游戏。逐招结果及构建哈希见 [技能证据记录](../skill-evidence.json)。

```powershell
$audit = 'build/title_pvp_skill_contract_recheck'
py -B -X utf8 mods/title_pvp/build.py $audit
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
py -B -X utf8 mods/title_pvp/tests/verify_skill_contract.py $audit
if ($LASTEXITCODE -ne 0) { throw 'Skill contract verification failed' }
```

## 迁移日自动验证

本次使用重新构建的 `build/title_pvp_handoff_audit` 和从历史构建取回的无个人数据阵容。历史 fixture 已保存在 [test-fixtures/](../test-fixtures/)。跑新版时可执行：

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

## 保留版启动记录

- **保留版启动。** 保留两份 profile 已就绪的记录。隔离 runtime 的游戏日志在新 launch 时会清空重建，不宜用当前空日志否定以前已经记录的结果。
