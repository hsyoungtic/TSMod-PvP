# 技能效果、库存与战斗余额

[实验索引](README.md) · [现行构建与验证](../testing.md)

## 禁移状态

`build/title_pvp_immovable_batch` 使用 [大厅阵容](../test-fixtures/demo-status.json)。隔离主机启用 `--optional-host --status-duration`，客机启用 `--peer --status-duration --status-write`。文件桥启用 `--native-attack --host-actions --optional-targets --status-bridge --lab-timers`。使用同一构建和新版隔离状态写补丁。

两端进入「自定义对战」并点 Ready。让主机剑兵进入客机修艾特的 **2 至 4 格**射程，再由修艾特施放「影缝之箭」并待机。效果有概率触发。对命中的一次施放，核对只扣 **2 TP**，两端读到 `row=IMMOVABLE`、施术者 `2-1` 和空技能 FName。原版基础时长为 2 回合，本阵容的武器强化预计延长到 3 回合。

主机剑兵接管时，确认移动格不可用、脚下指令菜单仍可打开，待机后继续交接。状态读回 0 后再次移动，核对双方位置和预测格没有残留。这一场验证三招共用的原版状态槽。足扫的前方攻击和 Ivy Beam 的原版地面限制由目录与房间回归覆盖。

房间回归检查三招、主客席位、精确回报、状态到期和移动恢复。Lua 桩检查客机等待原版读回并在到期清除，隔离 EXE 静态检查核对选择表、原版调用和无标记参数的回退。打包和双文件桥回归通过。

大厅日志已确认客机修艾特扣 2 TP，主机剑兵 HP 381→198。双方读回 `IMMOVABLE` 3→2 回合、来源 `2-1`、空技能 FName。主机剑兵在 rev 62 接管后原地待机。归档截至 rev 65，禁移归零及移动恢复仍待核对。只有实际施放的影缝之箭记为实机证据，足扫和 Ivy Beam 保留自动回归证据。

## 隐身与火吸收

`build/title_pvp_status_protection` 复用隔离状态读写。安娜「隐身」自施 2 TP，基础 2 回合。芙蕾德丽卡「火吸收」选择友军，2 TP，基础 3 回合。房间回归检查双席位施法、主机精确回报、客机快照和交接清除。Lua 桩核对原版行、施术者、空技能 FName、重复快照及到期清除。隔离二进制、打包、双文件桥和有限状态验证通过。本批未启动新实机，隐身解除与火伤转回复的玩法由主机原版结算。

## 麻痹、沉默与复合状态

`build/title_pvp_ailment_actions` 使用 [大厅阵容](../test-fixtures/demo-status-disable.json) 和隔离状态读写，文件桥再启用 `--effects-test`。主机特拉维斯在 rev 28 原版登记重击，随后客机蜜萝在 rev 32 选 `9:11` 施放 Stardust。主机扣 3 TP，双方读回 `PARALYSIS` 2 回合、来源 `2-1` 和空技能 FName，继续交接到 rev 45。现有日志未覆盖特拉维斯下一次接管。Lua 桩验证同一次结算添加麻痹并取消蓄力时，主机状态总数校验接受两项差值。

`build/title_pvp_status_compound` 的 Frosty Fetters 复用 Ice Arrow 单格结冰回报。房间覆盖一次伤害、一次扣费及精确沉默；沉默时允许普攻、移动和待机。状态桥可与隔离地形桥同时部署，已验证补丁组合。

Speech 通过状态与属性桥合用，主客均加 `--buff-read`，文件桥启用 `--effects-test --status-bridge --buff-read`。房间确认独立睡眠与沉默结果和原版速度下降行同一结算，缺少属性回报则保留当前租约。测试用六单位、每单位十个状态与完整属性列验证文件桥上限 1024 字符。两端 EXE 补丁组合已通过静态检查。大厅实测中，客机莱昂纳尔两次各扣 3 TP。第一次两名目标同时沉默并降速，第二次两名目标同时睡眠并降速，双端交接至 rev 60。阵容见 [demo-status-compound.json](../test-fixtures/demo-status-compound.json)。

Flame Shield 复用同一组合桥，扣 1 TP，状态 `COUNTER_FIRE` 与耐火属性各 2 回合。Delayed Damage 复用普通状态桥，扣 1 TP，记录 `DELAY_DAMAGE_1T`。房间模拟主机回合开始引爆、邻格受伤及状态清除。

Sights Set 自施 2 TP，状态 `AMBUSH_BY_BOW` 1 回合。施术者通过主机原版技能建立射击旗标。回合末射击造成的 HP 变化由原版交接回报提供。双席位回归覆盖自施、镜像、交接伤害和清除，Lua 桩确认待机或攻击结束会执行原版中断回调。

## Dragon Shield 与客机攻击确认

大厅实测中，主机本尼迪克扣 4 TP，本尼迪克和剑兵各获得 1 次护盾。剑兵被影缝之箭命中后，护盾归零，HP 保持 522。随后黑暗之箭命中，HP 522→359。未受击的本尼迪克跨轮仍保留 1 次。

同一轮中，房间收到客机普攻和 Mighty Strike，主机六次在原版选格阶段退回。日志中 `DecideAITarget()` 返回 0，确认消息却为 `nil`，其中四次还读到上一次保留格 `10:10`，指令目标格为 `10:11`。修正版按原版顺序先执行 `OnStartUnitAction()`，再装载指令、移动光标并等待 0.4 秒。结算前仍核对确认消息、目标格和原版攻击参数。

双端日志记录修艾特普攻令本尼迪克 HP 500→409，剑兵 Mighty Strike 扣 2 TP 并使目标 HP 522→366，双方随后交接至 rev 24。Lua 专项回归覆盖动作启动顺序及错误攻击参数的退回。

## 冰盾、复活与怒天

`build/title_pvp_status_shields_charge` 的双席位房间回归覆盖冰盾两个原版槽的施加、反伤和清除，Miraculous Light 的一次复活及回读，以及怒天登记蓄力后由原版交接回报同步扣费、全体敌军伤害和一回合麻痹。怒天测试由仍存活的友军接管下一轮，使施术者释放后的 0 TP 可直接核对。这三招的伤害与状态结果来自模拟主机回报。

该构建的 158 条常规契约通过有限状态验证，72 条完整结算共 17,136 次转移，86 条准入与拒绝共 4,128 次转移。另外三条道具契约通过 812 次转移。逐招证据见 [技能证据](../skill-evidence.json)。

## 愤怒与魅惑的强制行动

`build/title_pvp_forced_status` 复用精确状态桥。主机启用 `--optional-host --status-duration`，客机启用 `--peer --status-duration --status-write`。文件桥启用 `--native-attack --host-actions --optional-targets --status-bridge --lab-timers`，使用 [大厅阵容](../test-fixtures/demo-forced-status.json)。用主机艾拉德尔的 Provoke 验证客机受术者，再用客机蜜萝的 Power of Love 验证主机受术者。将愤怒目标和施术者、魅惑目标和原队友分别放在彼此可攻击的距离，核对原版自动动作、HP、状态消耗和下一名可控单位。

有限状态验证覆盖 72 条完整结算和 92 条准入与拒绝，共 21,552 次常规转移。专项房间回归核对两类回报中的状态行、状态清除、伤害与逻辑席位。Lua 桩核对只在主机交接期放行原版 AI，愤怒优先，以及 AI 返回后可上报终局。隔离 EXE 的状态读写、库存组合与撤销检查通过。

首次大厅实测中，Provoke 命中两名客机单位，主机原版 AI 完成四次强制行动，双端读回愤怒递减与到期。客机 Heart Stealer 第二次施放命中，扣 2 TP，原版 AI 将主机剑兵从 `10:15` 移到 `11:16`，双端读回魅惑 2→1 并继续交接。该轮没有观察到两种状态的强制攻击伤害。归档在 `build/title_pvp_forced_status/run-hall-20261201-101252`。

失焦复测同场也复现了两招的普攻缺失。愤怒受术者移到施术者 `8:10` 的相邻格 `8:11`、`9:10`，魅惑剑兵移到原队友 `11:11` 的相邻格 `11:10`。这些格高均为 0，主机交接及客机快照均没有对应 HP 变化。新日志记录原版 AI 选招、目标确认和命中或未命中结果。用 `-StockAiTargeting` 保留原版 AI 确认入口做对照。原版确认对照存于 `build/title_pvp_forced_status/stock-ai-20261201-104304`。客机蜜萝被 Provoke 后令艾拉德尔 HP 538→511→468，双端在 rev 42 读回并继续交接。艾拉德尔被 Heart Stealer 魅惑后使原队友 HP 522→342，双端在 rev 75 读回，魅惑 2→1。两招的强制普攻沿用这份原版对照证据。新版 `build/title_pvp_forced_dispatch_v2` 将原版 AI 确认与客机手动确认分流，已通过跳板反汇编、原版 Lua 桩和房间二次选格回归。后续双端测试优先核对王之盾。

## 王之盾

`build/title_pvp_forced_dispatch_v2` 用 enum 12 的标准回合读写同步王之盾，并保留 enum 6 的单回合挑衅。房间与 Lua 桩覆盖双席位扣 4 TP、无敌军时也可施放、两个状态分别读回及原版槽清除。隔离 EXE 已核对反射枚举、回合槽、写入和补丁组合。旧候选把物理反击槽误当成无敌，造成首轮交接失败。大厅双端实测归档于 `build/title_pvp_forced_dispatch_v2/kings-shield-20261201-110156`。在 rev 3 完成首轮交接。艾拉德尔在 rev 43 施放王之盾，TP 5→1，双端读回自身 1 回合无敌和蜜萝、剑兵各 1 回合挑衅。蜜萝的攻击记录未命中。另一名受挑衅剑兵的原版攻击确认返回 0 并触发伤害回调，艾拉德尔 HP 保持 538。客机手动剑兵普攻同样完成结算，HP 仍为 538。艾拉德尔下次待机后，两端在 rev 62 读回无敌归零，蜜萝普攻使其 HP 538→494，双方继续交接到 rev 67。

用 `pwsh -File .\start_pvp.ps1 -Pak build/title_pvp_forced_dispatch_v2/TitlePvP_P.pak -Match docs/test-fixtures/demo-forced-status.json -StatusBridge` 启动代表测试。先让艾拉德尔待机，验证两端首轮交接，再测试王之盾。用户已确认通过此启动器启用焦点辅助后切窗正常。

## 原版异常状态行读回

`build/title_pvp_status_row_readback` 使用 [大厅阵容](../test-fixtures/demo-status.json)。隔离主机启用 `--optional-host --status-duration`，客机启用 `--peer --status-duration --status-write`。文件桥启用 `--native-attack --host-actions --optional-targets --status-bridge --lab-timers`。两端点 Ready 后，主机安娜对客机剑兵使用「投毒」，客机修艾特对主机剑兵使用「黑暗之箭」。让受术单位待机至状态到期，并继续交接。核对两端 `native status slot` 中的 `row=POISON`、`row=BLIND`、精确时长与旧时长一致，以及到期时读回 0。观察交接后的选格高亮。

现有房间协议按原版时长同步，精确状态行记入诊断日志。二进制补丁、房间结算及 Lua 桩通过。大厅实测中，主机安娜扣 1 TP，客机剑兵 HP 522→466，回合开始扣至 436，两端精确读回 `POISON` 3→2 并继续交接。客机「黑暗之箭」三次均未完成主机原版目标确认。随后安娜原地待机回复至 490 HP，房间因旧上限 480 拒绝 rev 42 的回合交接。该轮缺少状态归零记录。

`build/title_pvp_status_handoff` 沿用该阵容与隔离参数。原版武器永久修正行将安娜的房间最大 HP 更新至 490，原地待机后正常交接。客机「黑暗之箭」复用属性增减益的原版动作启动顺序，主机确认目标 `10:15` 并扣 1 TP，客机读回 `BLIND` 2→1→0。主机「投毒」扣 1 TP，客机剑兵 HP 522→444→414→384→354，双端精确读回 `POISON` 3→2→1→0。rev 56 交接给客机修艾特。梅迪娜变体及来源同步仍待后续批次。

`build/title_pvp_status_source` 使用同一阵容。主机安娜投毒命中客机修艾特，双端读到 `POISON source=1-1`。客机修艾特用黑暗之箭命中主机剑兵，双端读到 `BLIND source=2-1`。双方继续交接到 rev 29。该轮只验证普通施术者的原版读取。

## 精确状态槽同步

`build/title_pvp_status_exact_hall` 使用同一大厅阵容和双端启动参数。房间回归覆盖等时长变体、失效来源、空技能名、错误记录和满阵容长度。Lua 桩覆盖槽回报未对齐时禁止恢复客机输入。两端点 Ready。客机修艾特可从 `9:7` 移到 `10:11`，再对 `10:15` 的主机剑兵使用黑暗之箭。主机安娜可先移到 `9:12`，待修艾特就位后使用投毒。让受术单位待机至状态消失，再核对下一单位接管和预测格。日志应显示原版状态行、施术者、余量和 `attack=0`。该轮主机安娜从 `9:10` 投毒，客机修艾特从 `10:11` 发起黑暗之箭，两招均扣 1 TP。两端都读到各状态 3→2→1→0，命中时施术者分别为 `1-1` 和 `2-1`，技能名均为 0。客机明确读回两个状态归零，双端 rev 68 同步切到客机剑兵。梅迪娜毒变体、同槽复施和施术者阵亡待专门实测。

## 愈合与周期回血

`build/title_pvp_status_regeneration` 使用 [大厅阵容](../test-fixtures/demo-regeneration.json) 和上述异常状态桥启动参数。客机科迪莉娅对 `10:8` 的客机剑兵使用「愈合」，主机于 rev 29 确认，扣 1 TP，剑兵维持 492 HP。两端读回活化 3 回合，状态行为 `REGENE`，施术者 `2-1`，技能 FName 为空。剑兵回合开始，两端 HP 升到 522，两端读回 2 回合并在 rev 36 交接给主机安娜。房间回归覆盖周期 HP 采集，Lua 桩覆盖客机读回门控及到期清除。

## 道具消耗目录与回报容量

`build/title_pvp_item_cost_gate` 通过 `verify_host_actions`、`verify_fixed_map_battle` 和 `verify_optional_online`。回归核对梅迪娜三条道具技能在两席位的原版和模拟目录中均受库存限制。文件读取接受大于 512 字符的主机结算和交接回报，仍拒绝超长或带尾随内容的报文。

库存副本专项包使用 `build.py --inventory-probe` 构建。隔离主机、客机和本地文件桥均加 `--inventory-probe`。进入大厅后，探针对两阵营的回复药库存分别写入 1 和 10，重复写入 TEAM_A 的目标值，独立读回两个数字，再恢复并读回原值。如果某一阵营的初始数量已等于目标值，探针改写下一档。成功后在两端选 Ready，待机一次并确认交接。双端日志均应有 `Steam PvP inventory probe ... passed=true`。三招道具技能继续受库存门控。

`build/title_pvp_inventory_readback` 双端日志均记录 `baseline=0/0 writes=1/10 repeat=1 read=1/10 reset=0/0 restored=0/0 passed=true`，并在 rev 27 聚焦主机安娜。该批只验证了库存副本读写和后续交接。

库存消费的房间回归使用主机提供的道具 ID、消耗前数量和消耗后数量。两席位的天使之药均接受精确的 10→0，同时同步回血。缺失回报、错道具、错数量、客机自行报告、重复回报和库存不足都被拒绝。原版消费及客机写后读回通过隔离双端补证。

`build/title_pvp_inventory_consume_safe` 使用常规构建和 [大厅阵容](../test-fixtures/demo-inventory.json)。主机加 `--optional-host --inventory-probe`，客机加 `--peer --inventory-probe`，文件桥加 `--native-attack --host-actions --optional-targets --inventory-bridge --lab-timers`。让主机安娜或剑兵普攻击伤客机单位，轮到客机梅迪娜且至少有 4 TP 时施放「天使之药」，然后继续交接。主机应回报一次 `@I:ITEM_BATTLE_HEAL_HP_REGULAR:10:0`，客机应记录对应逻辑席位在本地 TEAM_A 上读回 0 并同步回血。该版仅使用库存桥。

`build/title_pvp_inventory_menu_fix` 沿用上面的阵容与启动参数。用户确认客机可施放「天使之药」。客机指令菜单在 rev 25 读到 10 瓶，主机在 rev 26 确认目标 `9:9`，原版序列 168 扣 TP 5→1，只回报一次 `@I:ITEM_BATTLE_HEAL_HP_REGULAR:10:0`。主机在 TEAM_B、客机在 TEAM_A 读回 0 瓶。客机剑兵 HP 338→488，双端在 rev 33 聚焦客机剑兵。原版 EXE 字节校验、Windows x64 桩、Lua 桩和房间回归也已通过。

库存组合版 `build/title_pvp_inventory_composed` 仍用同一库存桥。速效药复用原版行动顺序，下毒额外启用精确状态桥。下毒的隔离主机加 `--optional-host --inventory-probe --status-duration`，客机加 `--peer --inventory-probe --status-duration --status-write`，文件桥用 `--native-attack --host-actions --optional-targets --inventory-bridge --status-bridge`。

对该构建运行 `verify_skill_contract.py`。下毒 308 次转移验证 1 TP、1 枚解毒药丸、`POISON_P019` 五回合、施术者快照，以及缺失状态回报时保留库存。速效药 200 次验证 2 TP、1 枚速度强化药、优先行动标记和主机交接。天使之药另有 294 次回归。三招均覆盖两席位、库存不足、拒绝无效或重复消耗、双端快照。另通过生成 Lua 命令桩、客机读回回归，以及 `verify_status_write_binary.py` 的隔离 EXE 组合静态检查。原版命中和施加结果由模型输入提供，本批未启动游戏。

## 增减益大厅对照

Raging Beast 和 Haste 使用 [增益大厅阵容](../test-fixtures/demo-buff-readback.json)。主机加 `--optional-host --buff-read`，客机加 `--peer --buff-read`。文件桥加 `--native-attack --host-actions --optional-targets --effects-test --buff-read --lab-timers`，双端须使用同一构建的增益回报格式。主机本尼迪克对主机剑兵施放 Raging Beast，客机吉拉对客机剑兵施放 Haste。核对 2 和 1 TP、原版回报与客机读回，记录施放 Haste 前后的主机行动条，再继续到两种增益归零并完成交接。

Moment of Truth 和 Deadly Blaze 可用 [混合增减益大厅阵容](../test-fixtures/demo-mixed-buffs.json) 合批，沿用同一组启动参数。让主机尤里欧对 TP 未满的主机剑兵施放 Moment of Truth，核对扣费、剑兵 TP 和两项增益。让客机安娜攒到 4 TP 并移动到敌方剑兵相邻格，再施放 Deadly Blaze。核对命中时的伤害和两项双防下降，记录客机读回和到期后的交接。

黏着箭、助力[TP0]、Blue Night 和 INCREASE_LUCK 可用 [条件增减益大厅阵容](../test-fixtures/demo-stat-conditions.json) 合批，沿用同一组启动参数。让至少一名友军花完 TP，再用德西玛尔施放助力[TP0]，核对范围内 TP 为 0 的友军获得 3 回合力量与魔力提升。客机阿奇博尔德在距离 2 至 4 格对敌施放黏着箭，随后可用银箭等普通行动。蜜萝在相邻格施放 Blue Night。记录回避下降、双方 TP 变化、两项降攻及客机读回。

`build/title_pvp_move_buff_observer` 可在该批次同时观察原版移动标志。主机、客机和文件桥均在上述增益参数上加 `--move-read`。日志中 `native move range unavailable` 表示活动单位原点未标记，此时没有完整可达格样本。有效对照会记录两组格数和集合差异。

该批次已确认艾泽娜在自身格施放 INCREASE_LUCK，主机扣 1 TP 并为己方三人各应用 3 回合幸运提升，客机 rev 14 逐人读回。归档见 [技能证据记录](../skill-evidence.json)。

同一批次客机 Sticky Bomb 和 Blue Night 请求到达主机，但主机原版确认消息为空，保留格仍为上一招的落点。候选构建 `build/title_pvp_stat_remote_start` 将 Haste 的原版动作启动顺序用于属性技能远端重放，仍要求原版确认消息和目标格吻合。当前回归覆盖 Sticky Bomb 的重放顺序与确认门槛。

修正版大厅中，客机阿奇博尔德选 `9:11`，主机确认 Sticky Bomb 并扣 TP `3 → 2`，客机 rev 22 读回回避下降 3 回合。客机蜜萝随后对同一格施放 Blue Night，主机读回德西玛尔 TP `2 → 1`，蜜萝结算为 `5 → 5`。客机 rev 29 读回力量和魔攻各下降 3 回合，双方之后继续交接。双端日志见 [技能证据记录](../skill-evidence.json)。

## 魔幻光束与解除异常

魔幻光束和解除异常使用 [大厅阵容](../test-fixtures/demo-beam-status-cure.json)。隔离主机用 `--optional-host --status-duration`，客机用 `--peer --status-duration --status-write`。文件桥用 `--native-attack --host-actions --optional-targets --status-bridge --effects-test --lab-timers`。让剑兵与安娜分别站在 `9:11`、`9:10`，安娜给剑兵投毒，剑兵以普攻击伤安娜。吉拉在 `9:15` 解除剑兵异常，检查 1 TP、主机清除回报及客机读回 0。奈维在 `9:7` 沿列施放魔幻光束，检查 4 TP、安娜回血、剑兵受伤，以及之后的光标和原版调度交接。

## 过量疗法

大厅过量疗法使用 `demo-overheal.json`。隔离主机以 `--optional-host` 启动，隔离客机以 `--peer --overheal-bridge` 启动。文件回环指定 `--native-attack --host-actions --optional-targets --overheal-bridge --lab-timers`。客机科迪莉娅攒到 4 TP 后对满血剑兵施放「过量疗法」，再让剑兵受击。实测主机扣 4 TP，客机引擎读回 927、852 HP，之后主机结算降至常规上限以下的 321 HP，客机收到 321 HP 快照。

## 状态类第二批与代码洞扩容

`build/title_pvp_skills_b6` 打包并核验 11 项资源。客机状态写入器的选择器表和行名迁入共享 `.tsinv` 段，并与库存桥共用映射；原代码洞只保留写入逻辑。

| 检查 | 结果与类型 |
| --- | --- |
| verify_status_write_binary | 通过（真实 Steam EXE 副本）。新增四行选择器、行名偏移、库存桥共存、回退哈希恢复原版。 |
| verify_host_actions | 通过。掩护（自身/队友）、守护、时间停止的双席位精确状态回报；掩护报告 9，守护 3，时间停止 2 且施术者不受影响。 |
| verify_skill_contract | 通过。72 条结算与 96 条准入契约，含新增状态类的准入与命令分派。 |
| fixed_map、optional_online、engine_ice、tp_skills、turn_priority | 通过。主机权威、位移、地形、TP 与行动顺序无回归。 |
| turn_model、bulwark_sync、effects_probe、optional_selection_binary、remote_weapon_lua、spectator_lua | 通过。房间、Lua 桩和隔离二进制无回归。 |

证据来自隔离 EXE 二进制补丁、房间模拟与 Lua 桩。四条技能的双端原游戏实机确认待补。见 [技能证据](../skill-evidence.json) 的 `2026-12-01-status-class`。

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

## 关闭技能第一批

`build/title_pvp_skills_a_final` 打包并核验 11 项资源。本轮把三条可复用既有接口的关闭技能接入：翠西 `DOUBLE_TURN` 走自身额外行动，莱昂纳尔 `GOLD_RUSH` 与 `WHISPER` 复用魅惑状态桥。

| 检查 | 结果与类型 |
| --- | --- |
| verify_host_actions | 通过。双席位测试自身 ACT_TWICE 结算后进入额外行动集合，主机交接追加行动；两招魅惑分别读回一回合 `TEMPTATION_1T` 与 `TEMPTATION`，交接后由原版结算队友伤害。 |
| verify_skill_contract | 通过。72 条结算契约与 96 条准入契约，共 21,744 次状态转移。 |
| fixed_map_battle、optional_online、engine_ice、tp_skills、turn_priority | 通过。主机权威、位移、地形、TP 和行动顺序无回归。 |
| turn_model、bulwark_sync、effects_probe、optional_selection_binary、remote_weapon_lua、spectator_lua | 通过。房间、Lua 桩与隔离二进制检查无回归。 |

证据来自房间模拟、Lua 桩和静态/二进制检查。三条技能的双端原游戏实机确认待补。见 [技能证据](../skill-evidence.json) 的 `2026-12-01-skills-batch-a`。

## 关闭技能第三批：属性增益

`build/title_pvp_buffs`（`--skill-probe`）接入 5 条以原版 `BuffEffectId` 结算的关闭技能：本尼迪克 `Bird of Prey`、艾拉德尔 `Sprint`、奥罗拉 `Wide Slash`、弗拉纳甘 `Fortress`、德西玛尔 `HP4_ATK`。`buff_schema.py` 新增 `MOV_UP_II`、`JMP_UP_II`、`DB_MOV_DOWN_II`、`DB_AGI_DOWN_II_M`、`DEF_UP_II_L`；`original_combat.py` 允许带增减益的 `FRONT3` 与 `EXISTS_UNIT_HP4` 伤害招；`sync_match.py` 的 `reachable()` 按 `MOV_UP_II`/`DB_MOV_DOWN_II` 调整移动预算、按 `JMP_UP_II` 调整跳跃，客机提交移动前使用同一批可达格。

| 检查 | 结果与类型 |
| --- | --- |
| verify_skill_contract | 通过。73 条结算契约、105 条准入契约，共 1600/630 次状态访问与 17,396/5,040 次转移断言。 |
| verify_engine_ice | 通过。新增移动增益使房间可达格严格扩增、减速严格收缩；原有增益与冰火回归无变化。 |
| verify_host_actions、verify_skill_probe、verify_spectator_lua、verify_remote_weapon_lua、verify_field_objects | 通过。房间、Lua 桩、客机等待与场地对象无回归。 |
| 真实引擎探针 | `build/title_pvp_buffs` 隔离主机，5 招均 `native/ok`：`MOVE_UP_2` TP 4→3；`MOV_UP_P008` TP 3→2；`FORTRESS_P023` TP 3→2；`WIDE_SLASH` TP 3→1（该次未命中）；`HP4_ATK` TP 3→1、目标 HP 500→354。 |

探针只确认施放、费用和直接伤害；增益时长与客机镜像由 `verify_engine_ice` 和增益桥覆盖。日志见 `build/title_pvp_buffs/run-skill-probe.log`，证据见 [技能证据](../skill-evidence.json) 的 `2026-12-01-buff-skills-b`。

## 增益早期实机记录

- **`title_pvp_buff_mirror` 大厅回环。** 本尼迪克对 `10:15` 的主机剑兵施放 Bulwark，扣 TP `3 → 2`，主机回报强化双防各 3 回合。客机逐项读回强化物防 `DEF_UP_III_S` 和强化魔防 `MDF_UP_III_S`，rev 8、11、23、35 依次为 3、2、1、0。双方基础双防均为 0，rev 35 均切至客机克伦蒂。

- **`title_pvp_stat_buffs_v2` 大厅回环。** 主机本尼迪克对 `10:15` 剑兵结算 Raging Beast，TP `5 → 3`，强化力量和魔攻各 3 回合。客机 rev 26 的逐项读回均为 2。客机吉拉先后确认 Haste 落点 `10:7`、`10:8`，主机光标到格后，确认消息均为 nil，保留格依次为 `0:0`、`10:15`。现有证据范围截至两端退出时的 rev 28。PAK 与双端日志见 [实测批次记录](../skill-evidence.json)。

- **`title_pvp_stat_target_diag` 大厅回环。** 主机本尼迪克扣 TP `3 → 1`，回报强化力量和魔攻各 3。客机逐项读回 2、1、0，rev 43 两项归零，rev 46 再次换人。客机吉拉对自己和同队剑兵施放 Haste 时，主机当前单位与请求一致，双方队伍均为 1，命令与攻击参数均正确，原版未提交目标。主机原版保留格仍为上一技能的 `10:15`。双端日志见 [实测批次记录](../skill-evidence.json)。

- **`title_pvp_haste_action_start` 大厅回环。** 客机吉拉先在 `8:7` 自施 Haste，随后两次对 `10:7` 的客机剑兵施放。主机三次均收到原版目标确认并各扣 1 TP，客机读回 4 回合，包括剑兵的刷新。rev 71 吉拉的速度增益归零，两端交接到主机本尼迪克，剑兵仍剩 2 回合。用户在首个增益到期后结束测试。双端日志见 [实测批次记录](../skill-evidence.json)。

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

## 双席战斗余额

- 布阵器的「起始战斗余额」两栏或对局 JSON 的 `battle_funds: [5000, 10000]` 按主机、客机顺序配置。两项均为 0 到 100,000 的整数。两栏都留空可导出旧格式。战斗余额独立于部署预算。
- 隔离双端用 `start_pvp.ps1 -StatusBridge -NoNativeTurnBar`，显式传入 `build/title_pvp_battle_funds_v3/TitlePvP_P.pak` 和 `docs/test-fixtures/demo-battle-funds.json`。Steam 主机使用 `--native-attack --host-actions --status-bridge`，主客均需兼容的隔离状态桥。跨机器 Steam 实测待完成。
- 房间将两席余额放进快照。打开莱昂纳尔指令菜单时，Lua 临时提供本机席位余额。主机处理客机施放时，按客机余额重建原版确认和结算。如果原版已扣 7,500，就采用原版扣款。若客机出招时原版余额保持不变，则必须读到准确的 TP 消耗和敌方命中或未命中，房间才通过 `@G:<席位>:<扣前>:<扣后>` 一次扣费。两条路径均恢复运行时原余额，再提交 HP、格位及状态回报。
- v2 大厅修订 41 确认客机的原版技能序列已执行，金币仍为 10,000，旧版因此执行 `native_abort`，双端显示平局。修订 42 的快照余额仍为 5,000／10,000。日志与快照在 `build/title_pvp_battle_funds_v2/evidence`。
- v3 的 Lua 桩覆盖原版扣款、房间补扣、原版未命中，以及错误 TP、无目标结果和异常部分扣费。大厅实测修订 41 中，客机莱昂纳尔扣 4 TP，主机剑兵 HP 从 522 降至 160，客机在修订 42 读回一回合魅惑，并在修订 50 读回清除。双端修订 77 仍显示主机 5,000、客机 2,500，莱昂纳尔已回到 5 TP，用户确认无法第二次施放。日志和快照归档在 `build/title_pvp_battle_funds_v3/evidence`。
