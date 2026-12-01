# 当前状态 · 2026-12-01

## 接手入口

项目在上游 TSMod 上实现《三角战略》的标题菜单 PvP。当前先完成与原引擎兼容的技能接入和固定地图双端通关。当前开发入口是 `mods/title_pvp`，主机原版结算，客机使用原版 UI 选择，接收权威快照并观察。客机完整演出留到双端测试优化。

1. 查 [架构与协议](docs/architecture.md)，理解房间、桥接和原版调度。
2. 查 [原生接口、RVA 和排除路线](docs/native-research.md)，从已定位入口继续。
3. 查 [机制矩阵](docs/coverage.md) 和 [逐单位技能 CSV](docs/skill-coverage.csv)，按证据等级确定范围。
4. 按 [构建与测试](docs/testing.md) 复现。同一命令行下同时保留两个旧桥接进程会竞争 IPC 文件。
5. 查 [工作区清单](docs/worktree.md)，迁移时 PvP 源目录仍未跟踪，不能只复制 Git 提交。

## 下一轮实测

街道隔离版 `build/title_pvp_snow_clear` 已验证吉邦娜从 `16:1` 选 `18:1`，主机序列 199 扣 3 TP，回报 `17:1` 至 `20:1` 四格结冰与清雪。客机逐格读回，然后轮到客机延斯并继续多次交接。冰锥命中敌军、取消和观战等阶段的高亮仍待实机核对。阵容及日志位置见 [构建与测试](docs/testing.md)。

<!-- skill-coverage:begin -->
技能目录共 202 条，已开放 141 条，其中 24 条有实机证据、45 条通过自动回归、72 条已有代码，另有 61 条关闭。
<!-- skill-coverage:end -->

大厅已验证客机延斯 Net Launcher 由主机命中并扣 1 TP，剑兵在主机行动条上由第 2 位降到第 4 位。客机克伦蒂 Icy Tomb 已验证主机扣费、伤害、融冰与交接。继续以主机原版结算为准，客机读回后才恢复行动，行动与攻击高亮只在相应选择阶段显示。

## 现有可运行版本

- `build/title_pvp_shared_native_receipts` 将主机施法与回合交接的效果和地形回报收拢到同一套 Lua 拼接与房间应用逻辑。增益读取失败时，交接等待完整回报。部署目录与 `title_pvp_effect_contracts` 字节一致。打包及自动回归结果见 [构建与测试](docs/testing.md#共享原版回报回归)。

- `build/title_pvp_effect_contracts` 将属性增减益目录改为按原版效果行、目标形态和同步能力导出，检查武器替换和延长后的时长。与上一版的完整部署目录逐项一致。助力[TP0] 回归按原版中文说明改为 TP 为 0 的友军。

- `build/title_pvp_stat_remote_start` 复用 Haste 的原版动作启动顺序，已在大厅验证客机 Sticky Bomb 和 Blue Night 由主机确认并结算，客机读回两招的原版减益。前一版 `build/title_pvp_move_buff_observer` 验证艾泽娜施放 INCREASE_LUCK 后客机逐人读回，也确认移动原点无标志时应记录为不可取样。TP3_TIGHTEN 仍待实机。

- `build/title_pvp_move_range_cursor_guard` 给双端移动诊断加入原版鼠标回调空值保护。旧版大厅中，吉拉移到 `8:10` 后双端已同步，客机在接管剑兵时崩溃，转储显示鼠标回调 `10AC3C5` 读 `0x68`。修正版已通过六项回归。大厅复测中，吉拉移到 `9:9` 后成功交接给客机剑兵，剑兵移动、撤销、再次移动并待机，继续交接到主机本尼迪克。

- `build/title_pvp_native_move_read` 大厅实测确认主机本尼迪克在移动选择中读到 `7:10=false`、`8:12=true`。确认落点后同格标志已清除，两端读回 `8:12` 并继续交接。主机为客机单位计算原版移动范围仍待验证。

- `build/title_pvp_stat_conditions_v3` 接入阿奇博尔德 Sticky Bomb、德西玛尔 TP3_TIGHTEN、蜜萝 Blue Night 和艾泽娜 INCREASE_LUCK。主机原版确认目标并回报 TP 与效果，客机逐项读回。房间回归覆盖回避下降、条件增益、吸取 TP 和幸运提升。四招待合批实机。

- `build/title_pvp_self_stat_buffs` 接入修艾特 Focus 和艾拉德尔 On the Attack。原版表和房间回归确认自施及 1 TP 消耗，客机 Lua 桩覆盖幸运、命中、力量和物防的独立效果读回。待与其他属性技能合批实机验证。

- `build/title_pvp_haste_action_start` 在主机重放 Haste 时把原版 `OnStartUnitAction()` 移到选格前，并使用原版 AI 的 0.4 秒等待。大厅实测确认客机吉拉自施和给客机剑兵施放，主机每次扣 1 TP，客机读回 4 回合。rev 71 吉拉归零并交接，剑兵仍剩 2 回合，测试在此结束。施法前后行动条位置待核对。

- `build/title_pvp_stat_target_diag` 大厅确认 Raging Beast 主机施放扣 2 TP，强化力量和魔攻均从 3 自然到期，客机读回至 0 后继续交接。Haste 自施和对友军均在主机原版确认阶段被拒，当前单位、队伍和命令参数吻合。日志目录为 `run-hall-20261201-052521`。

- `build/title_pvp_stat_mixed` 在隔离增益模式接入尤里欧 Moment of Truth 和安娜 Deadly Blaze。房间已验证混合 TP 与增益回报，以及命中、未命中和双防下降。Lua 桩已验证客机多个原版效果写入后的整体复核。双端实机待合批。

- `build/title_pvp_stat_buffs_v2` 大厅双端已验证首回合交接。本尼迪克对主机剑兵施放 Raging Beast，主机扣 2 TP 并回报强化力量和魔攻各 3 回合，客机在 rev 26 读回各 2 回合。客机吉拉两次确认 Haste 的目标格，主机原版确认均未返回，未进入结算。双端进程已退出。日志目录为 `run-hall-20261201-051554`。

- `build/title_pvp_buff_mirror` 在隔离双端按原版效果 ID 同步 Bulwark 的基础及强化双防，主机在施法和交接时回报，客机校时后读回。大厅实测确认主机施放扣 1 TP，客机强化双防逐项读回 3→2→1→0，双方基础效果始终为 0。rev 35 双端均切至客机克伦蒂。完整日志见 `run-hall-20261201-043817`。
- `build/title_pvp_buff_readback_verified` 保留原版增益读取的诊断日志，旧测试 PAK 已清理。在大厅本尼迪克的 Bulwark 中，主机剑兵读回强化物防与魔防 `3,3 → 2,2 → 1,1 → 0,0`。客机读回基础效果，且在主机到期、客机发出专项清理的 rev 35 仍有 `1,1`。原版效果 ID、回合和逐条移除是后续同步的基准。档案位于 `run-hall-20261201-042956`。
- `build/title_pvp_backward_toss` 接入特拉维斯 Backward Toss。客机复用单格位移技能确认，实际伤害和目标落点由主机原版回报。房间测试覆盖空落点和占用场景，打包已通过，原版落点实机待合批。
- `build/title_pvp_div_beam` 接入奈维的直线武器技。按原版能力和攻击参数识别敌军受伤、友军回血，沿用主机原版确认和全单位 HP 回报。房间双席位模拟及打包检查已通过，待与吉拉解除异常合批实测。
- `build/title_pvp_status_cure` 接入吉拉 Heal What Ails You，复用主机异常状态回报和客机逐项清除。房间及 Lua 桩验证扣 1 TP、同时清除两项状态、保留其他单位的睡眠，以及客机读回门控。尚待集中实机验证。
- `build/title_pvp_command_lifecycle` 在下一单位接管时按原版顺序重绑面板并重建 Lua 指令缓存。移动或观战时左键查看其他单位的普通状态，Tab 打开完整详情。大厅两端日志均记录战前准备标志为 false，用户反馈该轮光标和预测正常。
- `build/title_pvp_native_panel_close` 在取消、待机和换人时调用原版 `EndBattleSimulation()` 并重置命令状态，包含双端镜头和光标跟随。上一轮两端在首个技能提交之前已复现蓝色标记与紫色预测。新版回归和打包已通过，大厅隔离双端等待画面复测。
- `build/title_pvp_native_turn_focus` 补上主机待机的原版动作状态、回合末事件、中断和结束检查。主机公布下一行动者且两端读回后，镜头移到该单位，观战光标移到同步格。本方接管仍由原版附着光标。Lua 桩、双文件桥与打包检查已通过。大厅当前场次使用只包含结束调用链的 `title_pvp_native_turn_finish_v2`，画面实测待记录。
- `build/title_pvp_target_mode_cleanup` 在攻击取消和交接时用原版接口退出攻击模式，切换至移动模式后才解锁光标。打包、双文件桥、Lua 观战与二次选格检查已通过。当前双端正在复测前一版 `title_pvp_turn_preview_cleanup`。
- `build/title_pvp_turn_preview_cleanup` 在交接时锁光标并清原版攻击上下文和待处理输入，进入行动选择时开启原版玩家菜单权限。大厅隔离双端等待复测奈维取消选格后剑兵的鼠标预测与技能菜单。
- `build/title_pvp_delay_outcome` 复用原版伤害和未命中表，大厅日志记录投网 `hit=true miss=false`。用户看到剑兵行动条第 2 位降到第 4 位，并报告剑兵鼠标仍可触发奈维的旧预测以及技能菜单不可见。
- `build/title_pvp_delay_schedule` 让与投网共用原版即时速度修正的伤害招式使用主机原版调度。瑟雷诺亚 Delaying Strike 与特拉维斯 `P013_4` 的目录和房间门控通过回归，招式实机待验证。
- `build/title_pvp_weapon_movement` 从原版装备修正表计入永久移动和跳跃强化。大厅双端验证客机克伦蒂从 `9:7 → 9:12`，双方读回同一落点。她随后发起范围冰魔法并交接给延斯。房间回归拒绝第六格。
- `build/title_pvp_snow_readback` 要求客机对每个清雪格拿到原版明确的 `false` 读数，记录本来已清除的格。Lua 桩和打包检查已通过，大厅双端用该包验证投网和冰棺。新版清雪读回待雪地复测。

- `build/title_pvp_snow_clear` 接入吉邦娜「寒地冰锥」和延斯 Net Launcher。冰锥复用地形反应并增加逐格清雪读回。投网由主机原版结算和交接。攻击取消、失败、结算完成及暂停时清理预测格。新路径通过房间、Lua 桩和隔离二进制检查，已准备街道双端实测。

- 克伦蒂 Icy Tomb 复用逐格融冰，房间模拟与 `build/title_pvp_snow_readback` 大厅实测均已通过。早期专项测试 PAK 已清理。

- `build/title_pvp_terrain_reactions` 由主机回报熄火、融冰、积水及积水消退，客机先清旧地形再应用并读回新地形。草地双端已验证火攻融冰后铺水及冰攻熄火变为干地，之后继续交接。积水消退通过房间和 Lua 桩验证。

- `build/title_pvp_friendly_transit` 在开启移动选格前刷新原版移动格，房间寻路允许经过友军格，并排除所有存活单位占据的落点。草地新版已在双端读回客机剑兵从 `5:5` 移到 `10:5`，芙蕾德丽卡仍在 `7:5`，随后双方继续交接，客机剑兵两次撤销移动均返回 `10:5`。房间测试验证友军所在的 `7:5` 不能落脚、敌军仍阻断路径。用户反馈该轮未发现预测格、视角或移动问题。

- `build/title_pvp_handoff_cursor_lock` 在草地完成一次客机交接后仍在原版鼠标回调崩溃。隔离版 `build/title_pvp_cursor_guard` 让该回调在活动单位为空时走原版清理，草地客机剑兵接到回合并读回移动至 `7:8`。该版也在玩家选行动和选朝向时恢复原版跟随镜头。

- `build/title_pvp_preview_remote` 在取消选格、进入观战、选朝向和接管下一单位时调用原版 `ClearCellInfo()`。主机重放客机选格前会解开光标锁。草地实机确认客机火柱选 `11:5`，主机扣 3 TP，客机读回三个同列火格，之后交接给剑兵与主机奈维。攻击格残留及镜头旋转待双端目视确认。

- 芙蕾德丽卡「火柱」的房间测试覆盖五格横排、纵列和拒绝范围外回报。逐格融冰与清除积水的隔离原版入口已通过静态二进制检查，房间与客机反应同步待接入。
- `build/title_pvp_cursor_range` 在草地回环验证奈维从 `12:12` 选到第 5 格 `14:9`，主机扣 2 TP 并回报火格，客机读回新火格。第 5 格来自原版被动「魔法射程延伸」。此前高亮已移动但确认读取脚下的异常，在这次复测中未再观察到。

- `build/title_pvp_fire_expiry` 已在隔离草地验证奈维点燃 `12:8;12:9;12:10;13:9`，主机在交接时回报这四格自然熄灭，客机逐格读回。

- `build/title_pvp_status_reuse` 已在隔离大厅验证路德鲁夫「催眠箭」、延斯「催眠打击」和蜜萝「阴绿之雾」。催眠箭由客机发起，客机读回睡眠 2→1→0。催眠打击由主机发起，客机读回睡眠 3→2。阴绿之雾使修艾特 HP 477→340，客机读回中毒 4→3→2→1。修艾特抛射普攻通过主机原版确认，箭矢未命中。

- `build/title_pvp_sleep_handoff` 已在大厅验证「困倦匕首」原版命中、跳过受术者行动及受普攻唤醒，客机读回 2→1→0。旧版客机退出发生在光标移动处理，崩溃前主机未回报睡眠。新版交接前关闭输入并清除残留按键，复测通过多次交接。观战残留预测格和蓄力取消仍待核对。

- `build/title_pvp_status_sync` 已在隔离大厅双端验证安娜「投毒」与修艾特「黑暗之箭」。主机原版应用、回合开始扣中毒伤害，客机逐次读回剩余回合并清除至 0。刷新同一目标、施术者阵亡后的持续状态和其他异常状态仍待验证。

- `build/title_pvp_weapon_unlock` 将武器技能与强化登记移到单位部署后。科迪莉娅的「过量疗法」已在大厅通过隔离双端验证，客机发起、主机扣 4 TP，客机引擎读回剑兵 522→927→852 HP，回合继续交接。

- `build/title_pvp_terrain_cross` 按范围火与冰的十字五格核对地形。草地实机中，旧版将 `15:9` 斜角的燃烧格误判为重叠并拒绝冰魔法。新版的自动回归验证斜格不拦截施法、不进入地形回报，真正重叠仍被拦截。新版尚待实机复测。

- `build/title_pvp_single_fire` 将翠西火箭接入单格火焰回报，房间模拟和打包通过。`build/title_pvp_target_guard` 在原版草地验证奈维主机施法、芙蕾德丽卡客机施法及火格读回。两次日志中的确认前光标、确认后光标和原版保留格一致。保留格跳回施术者的异常已在 Lua 桩中验证会取消。

- `build/title_pvp_snow_melt` 已在街区隔离双端验证炎击魔法融雪。主机奈维与客机芙蕾德丽卡各施放一次，均由主机扣 2 TP 并回报五格，客机确认同格积雪消失且积水存在，随后继续行动。该功能使用隔离 EXE 的 `--terrain-bridge` 试验，积水自然消退和草地起火仍待实机。

- `build/title_pvp_ball_throw` 新增碧可蕾塔的单格投球。原版参数允许选择双方单位，房间模拟验证主机击中敌军、客机提交并由主机结算友军，尚待实机。前一版 `build/title_pvp_fire_street_diagnostic` 的街区回环中，双方 `IsBurnable` 均未发现可燃格，两个火魔法继续返回 `dry`。

- `build/title_pvp_fire_unlock_diagnostic` 的大厅回环确认奈维和芙蕾德丽卡均已习得「炎击魔法」。客机芙蕾德丽卡命中奈维，主机扣 2 TP，双方读取 HP 473→338。主机奈维随后施放，客机读取两名受击单位的 HP，双方继续交接。两个落点的主机地形回报均为 `dry`。燃烧格需换可起火的地面复测。

- `build/title_pvp_area_fire` 在效果实验模式开放芙蕾德丽卡和奈维的范围火魔法。火格经主机原版执行后采样，由客机使用原版接口写入并读回。Lua 桩、房间模拟、双文件桥与打包检查通过。矿山双端回环待实机施法验证，暂时拒绝已有火冰重叠的施法。

- `build/title_pvp_area_ice` 开放克伦蒂与奈维的范围冰魔法。主机从原版结算后读取范围格，房间校验格集合，客机补冰并读回。Lua 桩、房间模拟和打包通过，已启动大厅样例 `docs/test-fixtures/demo-area-ice.json` 做双端验证。

- `build/title_pvp_decimal_tp` 开放德西玛尔 `HP5_ATK` 与 `HP7_ATK`，目标筛选由原版完成。房间对耗尽 TP 的招式应用主机确认的零余额，即使结算前两端 TP 有差值。双席位模拟、TP 回归和打包验证通过，尚未实测目标筛选。

- `build/title_pvp_native_conditions` 开放四条单格原版技能。科迪莉娅 `SELF_SAC`、奥罗拉 `LOD_SLASH_P` 的 HP 代价和吉邦娜 `QUAKE`、`REFRESH_WATER` 的地形条件由原版处理，房间只应用结算回报。双席位模拟通过，原版扣血时点和地形限制待实测。

- `build/title_pvp_impact_moves` 为客机开放艾拉德尔 Ram Foe 和霍荷芭拉 Push。两招复用已有主机确认与多单位回报，房间模拟通过，原版击退受阻与实际落点待实测。

- `build/title_pvp_shared_jumps` 为客机开放 Wall Jump、Surmount、Moon Jump 和 Hawk Screw。四招复用单格落点确认和主机结算，原版选格继续校验各招的高度限制。房间模拟通过，未部署实机。

- `build/title_pvp_through_attacks` 为客机开放罗兰 Run Through 和麦克斯韦 Stab Thru（`--host-actions --optional-targets`）。主机确认选中格，实际穿刺落点和伤害由原版结算回报。房间模拟通过，原版选格、穿过多个单位和路径受阻场景待双端实测。

- `build/title_pvp_high_jump` 把麦克斯韦 High Jump 纳入客机单格位移实验。模拟验证空格落点、5 TP、两个敌人受伤和保留普通移动。原版高跳的目标确认和范围伤害待双端实测。

- `build/title_pvp_hook_move` 将翠西 Hook Move 纳入客机单格位移实验。模拟验证落点、0 TP 消耗和动作计数，实机待核对。高跳和穿刺涉及伤害目标与落点的区别，仍按各自原版规则另行适配。

- `build/title_pvp_mini_jump` 开放客机麦克斯韦的 Mini Jump（`--host-actions --optional-targets`）。Lua 桩验证单落点确认，房间模拟验证占用、错误落点、一次扣 TP 与跳跃后的行动保留。新版尚待实机验证。

- `build/title_pvp_charge_status` 在实验路径验证登记前后原版 `CHARGE_TIME` 状态，避免把预期的状态数量增加判为未知变化。Lua 桩与打包检查通过，原版枚举可见性和登记读回待实机核对。现行回环仍用 `title_pvp_charge_line`，已实机验证传送、换位两格读回和待机交接。换位后移动尚待复核。

- `build/title_pvp_charge_line` 把阿奇博尔德的 `PENETRATE_ARROW_II` 接到蓄力实验路径。房间模拟检查直线双目标伤害可在登记后的交接同步。新版目录开放 101 条记录，仍有 101 条待接入。

- `build/title_pvp_full_roster_charge_v2` 纳入 P001–P030 的全部 30 名可玩角色和 6 个士兵模板。P100 是诱饵模板。特拉维斯 Heavy Smash 有实验路径，主机登记后房间进入原版交接，迟发伤害从下一次回报应用。新版通过 Lua 桩、房间模拟和打包验证，尚未实机部署。覆盖表仍有 102 条待接入。

- 新增开发构建 `build/title_pvp_four_heroes`。科迪莉娅、麦克斯韦、阿奇博尔德和格罗马进入阵容，新增 16 条原版命令记录（含普攻），其中 3 条麦克斯韦位移招式仅主机可用。房间双席位模拟验证了四个角色各一条招式的 HP、TP 回报。目录和打包通过验证，实机未部署。

- 最新已部署隔离包为 `build/title_pvp_pending_observe/TitlePvP_P.pak`，SHA-256 `7f3d760a91e04f18ec7461edfdec6f82c57e05810b3fcabbb9f3f5b7d0613456`。同目录带 Python 启动脚本、`deployment.json` 和 `demo-teleport.json`。最新双端启动记录只确认房间和窗口已就绪，后续实机未做。
- 迁移时从当前源另建 `build/title_pvp_handoff_audit`，仅用于验证构建和回归。重新打包可能改变产物哈希。
- 实机已验证的锚点是 `title_pvp_optional_online` 上的 Teleport 双端落点、一次扣 TP 和后续交接，以及 `title_pvp_fixed_map` 上 Swap Unit 的主机原版结算。交换实机中客机最终对齐，但可在读回前从旧格开始走。其后 `fixed_map_v2` 和 `pending_observe` 修复只通过自动回归。
- 固定舞台为城堡大厅 `hall`，四人阵容见 `mods/title_pvp/tests/teleport-match.json`。双端文件桥已用模拟引擎回报跑到终局。没有可验证记录证明当前最新版已用原游戏从准备打到胜负。

## 建议接续顺序

1. **P0 双端基线**。在当前大厅阵容实测 Ready、客机提交后观察、交换两格对齐再下令、动后攻击和胜负。记录双方的本地引擎格位、TP、回执和版本。自动测试中的两份 IPC 快照一致不能替代原游戏读回。
2. **P0 主机回合边界**。新包 `build/title_pvp_native_turn_start` 已接入原版 `OnPreStartActiveUnitCommandSelect`，跳过与行动前阵亡由主机推进，首回合也可回报单位状态。Lua 5.1 桩和房间文件桥测试通过。隔离双端仍需实测连续插入、跳过、阵亡及原版 TP 与房间回合加 TP 的边界。
3. **P1 通用状态和迟发技能**。先做可读回的增益/异常状态标识、时长、来源和去重，统一施法、回合开始、回合结束的报告。然后启用一项蓄力技能，记录登记、消耗、延迟释放和多次插入，验证效果与地形。现有 `UNIT_ABILITY` 回调保留已修复，技能登记和客机状态仍缺。
4. **P1 第二朝向、地图对象和特殊移动**。使用八向枚举，先验证可设置并读回引擎选向值。Springboard 还需持久陷阱、所有者、激活和拆除的同步，预览物仅供选择。移动现在主要应用格位，路径上的陷阱、反应等需要主机原版移动边界。
5. **P2 扩技能、跑完固定局、跨 Steam 双机器测试**。按矩阵逐项扩展可用技能，再验证实际互联网联机、焦点和断线。客机演出到双端联调优化。

工程知识迁移未新增功能，也未提交或推送。最终工作区和证据见 [工作区清单](docs/worktree.md) 与 [测试记录](docs/testing.md)。
