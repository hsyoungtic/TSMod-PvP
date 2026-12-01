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

## 双端本地回环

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
