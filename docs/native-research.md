# 原生兼容性与逆向记录

## 版本和复现

适用 Steam Windows `TRIANGLE_STRATEGY/Binaries/Win64/TRIANGLE_STRATEGY-Win64-Shipping.exe`，SHA-256 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`。下列数字均为模块 RVA；现场 VA 等于模块基址加 RVA。原版是可直接解析的 x64 PE，约 61 MB 的 .text，能读取导入、导出、异常表和 Lua 绑定，现场未发现需要脱壳才能分析上述入口。PDB 未随游戏安装。x64dbg 和 Ghidra 在本机安装树附近曾留有目录，脚本的可重复路径使用 Python pefile/Capstone。

入口定位方法为 Lua 名称的 RIP 相对引用及紧邻的注册回调指针，结合反编译 Lua 的实际调用核对参数。事件名来自资产或 UTF-16 注册时，不能自动当作 Lua 可调用接口。下面“静态”指本版本反汇编或资产可读，“实机”仅覆盖指定用法。未命名的内部函数不依赖猜测命名。

在仓库根执行 `py docs/research/combat_disasm.py DF5790!`（PowerShell 建议引号包裹参数）及 `py docs/research/reverse_combat_native.py`、`py docs/research/reverse_battle_visuals.py`。原工作脚本由忽略的 `build/` 提取到 [research/](research/README.md)。`verify_optional_selection_binary.py` 独立检查已知二选入口和常量。安装树与仓库不是当前父子布局时，调整研究脚本里的原版 EXE 绝对路径或在脚本要求的工作目录运行。

## Lua 绑定表

| 入口与 RVA | 已知 Lua 参数、返回或适用边界 |
| --- | --- |
| `RequestNewGame` `F153C0`、`SetNewGameDifficulty` `F19D50`、`InitializePrepareGameDataLoad` `EBBD30` | 静态标题绑定。实际标题 Lua 用 `SetNewGameDifficulty(0)` 和原版 `OnOpenNewGameUI2()`，让原进度 `OnInit(...)` 先完成。直接初始化调用的完整形参未恢复。 |
| `OpenLevel` `EEC030`、`GetLevelName` `EB7A20`、`SetQuestBattleVariables` `F1A8A0`、`ChangeBattleStart` `EFD040`、`CreateTeamMemberList` `EDC9C0` | 静态标题/酒馆绑定。主线只以 `OpenLevel(registeredLevel)` 在进度初始化后进场，`GetLevelName()` 守卫当前关卡。其他入口留作早期加载研究。 |
| `SYS_DoBattleActionPanel` `F041C0` | 原指令面板。优先从原版 `OpenBattleCommandMenu(false)` 驱动，返回诸如 `UNIT_ATTACK`、`UNIT_STANDBY` 的命令；绑定 ABI 未完全恢复。 |
| `ChangeBattleUnitMoveMode` `ED7780`、`ChangeBattleUnitAttackMode` `ED76D0` | 原版 Lua 分别不带参数、带 `(category, infoGopId)`。普攻需使用武器 GOP，而非技能 ID。 |
| `GetCurrentAttackCommand` `EE2540`、`CheckAttackType` `ED8B20` | 前者返回当前命令表（`Command/Category/InfoGopId/AttackParam` 等）；后者 `(true)` 用于即时行动，迟发回调用 `(false)`。 |
| `IsInBattleUnitSelectActionTargetMode` `EE9E00` | 读取是否正选攻击目标。 |
| `OnCloseBattleCommandMenu` `EEBB70`、`OnActionEndRemainingMoveAction` `EEB8C0` | 前者经 `DE9E70 → DF25A0` 切至模式 `0x14`，后者经 `DE9890` 清预览引用并恢复保留坐标。静态确认，隔离双端待复测。 |
| `OnStartUnitAction` `EEBFC0`、`SYS_WaitRefreshDangerArea` `EF2DF0` | 原版待机在朝向前等待危险格刷新，确认后经 `OnStartUnitAction` 切入执行模式 `0x23`，随后处理回合末事件与原版调度。等待刷新本身的清除效果仍待画面验证。 |
| `EndBattleSimulation` `F05960`、`BattleActionPanelReset` `EFC270` | `EndBattleSimulation` 经 `10C24D0` 清除模拟状态，并调用 `FE8040` 将命令面板 `+0x440` 清零。面板重置经 `10B83E0` 更新当前单位绑定。蓝色格和紫色预测在两端的实际清除仍待复测。 |
| `ChangeUnitFriendlyType` `ED7C80`、`GetTeamId` `EE58E0`、`GetAIType` `EE05A0` | `(unit,bool)`、`(unit)`、`(unit)`。原生 SWD1 实机变为队伍 0、AI 0，访问玩家面板、移格并攻击。局部入口未见第二玩家参数。 |
| `MoveBattleCursor` `EEB310` | `(x,y)`；转到 `D141E0`，构造 X/Y 和零 Z，是选格入口。 |
| `GetAttackTargetCoordinate` `EE1770`、`GetAttackAfterLocation` `EE16C0`、`GetReservedMoveTargetCoordinate` `EE5430` | 初选目标、`(unit)` 攻击后格、普通移动保留格。普通保留格读取 `+0x54/+0x58`，无法查技能二段写入的坐标。 |
| `GetAttackTargetResult` `EE1880`、`OnCancelClick` `F0FFB0` | 目标结果候选读取、Lua 取消。尚未证明结果接口带二段坐标。 |
| `GetAbilityTrapInfo` `EE05D0`、`ReflectAttackerUnitReservedDirection` `EEC650` | 前者供 `GhostTrap:Spawn` 读取原版预览对象，后者 `(unit)` 提交施术者的保留朝向。二段施法朝向仍须单独确认。 |
| `GetDamageInfo` `EE2810`、`GetMissDamageInfo` `EE4C10`、`GetDefenderInfo` `EE2B80` | 无参 Lua 读结算或目标，交换校验用 `GetDefenderInfo()[1].Id`。 |
| `ApplyDamage` `EFC090`、`ApplyDamageThunderPropagation` `EFC110`、`AddHP` `ED4430` | 绑定与伤害/状态提交有关。稳定的快照写法使用 `AddHP(name,delta)` 和 `AddTP(name,delta)`。ApplyDamage 的原生输入上下文仍不适合作为手动播动画接口。 |
| `PlaySequenceForBattle` `F133C0`、`PlayCounterSequence` `F11BC0`、`PlayPursuitSequence` `F12940` | 原版 Lua 传入 `sequenceIndex`、无参、`(1)`。战斗序列会产生正式结算。原版反击追击循环只有在返回真时等待播放。 |
| `SetActorMapGridLocation` `EED970`、`SwapUnitPosition` `EF08A0` | Lua 用 `(name,coord,facing,0,0)`、`(a,b)`。交换原版先布置保留落点，`EF08A0` 为两人分别经 `EE0E00` 取攻击后/预计格，再调用 `EED970`。客机只有最终快照时直接调用交换不能保证立即交换。 |
| `ExecUnitMove` `EDEA50`、`UpdateMoveCellInfo` `EF22E0`、`IsAcquiredAbility` `EE9240` | 原版移动执行、刷新移动格、查询技能。当前原版 EXE 的 `UpdateEvaluationInfo`（`7DFD90`）直接返回。 |
| `AddWeaponSpecialAbility` `ED4B50`、`AddWeaponAbility` `ED4970` | 分别接收地图单位名和能力 ID、地图单位名和强化 ID 列表。两个入口都先查地图单位，须在生成后调用。武器奥义使用装备对象独立记录，`IsAcquiredAbility` 的职业能力查询不包含它。科迪莉娅「过量疗法」已有实机选中记录。 |
| `AddBuffDebuffToUnit` `ED40B0` | `(targetName, attackParamId)`。`DB13F0` 管增减益，`DB1C60` 进入状态组件 `+0x180`。查询状态数量/存在性的 Lua API 不等于查询 Bulwark 防御增益。 |
| `StartFire` `F21C40`、`IsBurning` `F0C250`、`StartFreeze` `F21C80`、`IsFreezing` `F0C550` | 静态 Lua 注册均为 `(x,y)`。目标分别为 `D68D80`、`CF1A50`、`F732D0`、`F776D0`。冰面的读取和写入已有双端日志，燃烧待验证。 |
| `ClearMapConditionData` `EFEF70`、`BackupMapConditionData` `EFC250`、`RestoreMapConditionData` `F15DB0` | 静态追踪显示 Clear 清除游戏实例的备份标记与数组，Restore 遍历备份格并重施地表。逐格清除与剩余时间接口待定位。 |

未标 RVA 的可用 Lua 入口以 `decompiled/.../BattleBase.lua` 为参数权威。`GetUnitStatus(name)` 提供 Hp/Tp，`GetActorMapGridLocation(name)` 返回 X/Y/Z，`GetActorDirectionOnMap(name)` 配合 `CHAR_DIR_*`。`CheckTargetDefendersUnitAlive(name)`、`CheckApplicateAction(name)` 在开始即时施法前检查目标。`BeginPlaySequenceForBattle(name,index,category,skill)`、`BeginPlaySequenceCTForBattle(skill)`、`RegistDelayAbility(name)`、`BeginDelayedAttack()`、`DeleteActiveAbility(name)` 的编排见 [原版回合边界](../mods/title_pvp/host-actions-flow.md)。

## 确认和取消的关键原生分支

1. 原版 `DecideAITarget` 绑定 `EDCF50`，在 `EDCFA5` 恢复栈，`EDCFA9` 尾跳 `DEA9F0`。其模式只有 `0A/0D/10`，原 AI 首选 `0D` 可直接发 `UNIT_WORK_END`，不准备 Teleport 二段。
2. 玩家输入分派 `DE9E80`，常规确认 `DE9ECD..DE9ED3` 设 `RCX=controller`（`rdi-0x30`）、`DL=0x0F` 调 `DF5790`。另见 `DL=0x12` 变体（`DEA41E/DEA49F`）。控制器 mode 在 `+0xE8`，二级跳表 `DF5C98`、`DF5C7C`。首选 `0D` 经 `DF5851` 调 `DD7EF0`，其内 `DD81A0/DD816C/DD81D4` 分别附近发 MOVE、ROTATE、NO_OPTIONAL 消息。
3. Lua `ChangeAttackTargetMoveMode` `ED7560 → DDB230` 置 `0x20`。确认 `DF5AB5` 从虚表 `+0x888` 读光标，`F5E780` 以 flag `0x2000` 验证。成功才在控制器 `+0x38` 所指上下文写 X/Y/Z 偏移 `0x7C/0x80/0x84`（`DF5B04/0A/13`），用 `EEF8A0` 发 `UNIT_WORK_END`，再进入 `0x21`。取消 `DEA035` 经 `DED830` 清 `+0x88` 列表，切换 `0x22`，共用 `DEA08A` 消息路径。
4. Lua 普通旋转 `ED7580 → DDB240` 置 `0x1A`，陷阱 `ED75A0 → DDB250` 置 `0x1D`，都用 `DF25A0` 设置模式。确认 `DF598A` 从光标对象 `+0x1C0` 四元数，经 `13028F0` 转角度。经 `DDC6F0` 将角度归一到 360°，首边界 22.5°、步长 45°，枚举为 `0,4,2,5,1,6,3,7,0`。确认在 `DF5A34` 写上下文 `+0x6C`，发送同一消息并转 `0x1B/0x1E`。取消在 `DEA02D/DEA031` 转 `0x1C/0x1F`。Springboard 的 `GHOST_TRAP` 是预览，创建时使用当前光标格和施术者方向，取消或正式施法前销毁。未验证网络能设置旋转四元数，移动到格不是同一接口。

场地对象静态证据来自原版 PAK 及 SHA-256 为 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889` 的 EXE。冰墙序列 `LS_Ability_Ice_Wall` 的 `EventSpawnGimmick` 使用 `UNIT_MASTER_OBJ_ICE_ROCK` 和 `BATTLE_UNITPARAM_OBJECT_ICE_ROCK`。地图机关原版读回入口为 `GetMapGimmickNameListAll`（RVA `EE4400`），可用单位 ID、位置与 HP 区分冰墙。客机创建后还须验证地图机关及阻挡登记，击破和融化后须验证移除。

`AddHP`（`ED4430`）和 `ApplyDamage`（`EFC090`）只调用战斗单位名称解析入口 `EDEAE0`。`AddHP` 将参数转换为有符号整数，再由 `DDA4C0` 更新战斗单位 HP。`ApplyDamage` 走战斗单位伤害虚表。`GetUnitStatus`（`EE6690`）在战斗单位解析失败后调用机关解析 `EDFEE0`，再通过机关组件和属性接口读 HP。`DestroyActor`（`EDD430`）也查询两套索引。这与大厅实测能读回和移除冰墙、却无法用 `AddHP` 降低其 HP 一致。已检查调用 `EDFEE0` 的 Lua 绑定，尚未找到通用机关 HP 写入接口。

原版机关 HP 的写入候选来自属性接口。`GetUnitStatus` 通过 `[actor+0x220]` 的虚表 `+0x48` 取得共享属性对象，再调用其 `+0xB0`。候选属性主虚表 `3BE0E18`、`3BE0FD8` 的 `+0xB0` 都指向 `DE1F40`，读取属性对象 `+0x408` 的 HP。对应 `attr+0x400` 子接口虚表的 `+0x28` 都指向 `DDA920`，该函数把正伤害转为负差值后调用同一个 `DDA4C0`。隔离桥可先确认实机冰墙的属性类型，再由机关解析取得属性、复用 `DDA4C0` 写入正目标 HP、经原版接口读回，并按 `GetUnitStatus` 的共享引用释放顺序清理。快照中消失的墙继续通过原版移除处理。冰墙属性类型与写入仍待实机确认。

Booby Trap 和 Springboard 通过 `SET_TRAP` 分别使用 `BATTLE_TRAP_DAMAGE` 与 `BATTLE_TRAP_SPRING`。原版 Lua 的 `CheckTrapOnMap` 和 `CheckAndActivationTrapOnMap` 按单位检查和激活。正式陷阱由独立管理器持有。静态核对定位到管理器获取 `F8C6C0` 和按坐标查询 `F8E5F0`。原版由施法上下文经 `F8AF20` 安放并注册陷阱，读取落点和方向。正式注销走 `F939B0`。弹簧的第二次方向确认和移动后的触发结算需要各自读回；客机还需要独立的注册与清除路径。

延斯两个云梯共用 `LS_Ability_Ladder`，以 `DeferredSpawn` 生成两个独立的梯子资产。原版 LadderManager 按种类存放并替换旧梯。需读回梯子两端和客机攀爬连边。炮塔序列同样发出 `EventSpawnGimmick`，模板为 `UNIT_MASTER_OBJ_TURRET`，但另有 `SET_TURRET` 管理器和 `AUTO_ATTACK_BY_BOW` 触发序列。需验证归属、替换，以及自动射击是否只由主机执行。

以下字段基于 Steam Win64 EXE SHA-256 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`。陷阱读桥使用管理器入口 `F8C6C0` 与坐标索引 `F8E5F0`。钢铁和弹簧的登记与激活已由隔离实机核实。途中触发检查 `CD93B0` 另有约束，成功会写 `SysInfo.IS_MOVE_END_WITH_TRAP`（`0x1B`）。安放者、方向、触发和注销按同一原版坐标表采样。

陷阱的正式序列从确认上下文 `+0x6C` 取八向。Lua `GetAbilityTrapInfo()`（`EE05D0`）提供预览、正式对象和触发参数，探针在进入正式序列前采样。格清理走 `F8E5F0` 查找，再走 `F939B0(manager, trap)` 注销。后者按陷阱 `+0x40` 的浮点登记时间匹配。重放多枚同类陷阱时需核对登记身份及逆序删除。

炮塔读桥通过 `F8C730` 读取管理器登记数组 `+0x40`。对象的 `+0x2A0/+0x2A4` 是射击和射击序列计数，`+0x2A8` 是单精度角度（`CF834D`）。编号在本进程内用于区分不同登记。原版断裂查询 `F8FE70` 会消费管理器标志，读桥直接取登记数组。隔离实机已核对登记、射击计数和连续两次替换。

炮塔正式机关事件经 `FBFFF0 → FB0890 → CCEE60` 创建，依赖原版演出上下文。管理器登记和注销走 `F873A0`、`F88D40`。直接 Lua `SpawnUnit` 后查询格位在普通战斗单位解析 `EDEAE0 → CEE389` 崩溃，见 [场地接口验证](experiments/field-terrain.md#陷阱云梯炮塔与诱饵)。原版经 `D50A20 → D51270` 扫描射程及敌方阵营。客机静默门按镜像登记私名拦截，从管理器回查并校验格占用可识别演员名不一致的情形。Win64 回归同时验证拦截镜像、向原版队列转交普通炮塔，以及主机 HP 读桥的引用平衡。大厅 v4 已确认主机原版射击及客机读回，镜像无门的实机阳性对照待补。

云梯管理器入口 `F5BC70`，两种登记数组位于 `+0x50/+0x60`。原版 `F5BFD0` 按类型和两个端点查找，接受反向端点。登记项 `+0x34/+0x40` 分别存两个 `FIntVector`，`+0x4C/+0x4D` 存地图高度，`+0x58/+0x5C` 存两端的 warp ID。`F5A410 → F70C50 → F875B0` 双向登记 type 3、cost 200 的连边，`F57080 → F939D0` 逐端撤销。端点、高度、本地 ID 与两类登记替换已有实机对照，旧连边的实际撤销待原版路径读回。

云梯的原版序列用 `F6BFC0` 注销由 `F5BFD0` 定位的单项，`F6C1C0` 则全局清空同类登记。创建 `F5A410` 使用原版技能表的 `BATTLE_LADDER` / `AbilityLadder` 或 `BATTLE_LADDER_2` / `AbilityLadder2`，末参来自施法上下文 `+0x68`，含义待实机确认。`F38830 → F40E80` 刷新路径缓存。客机重建使用本地 warp ID，成功依据是登记、可攀爬连边与 actor 同时读回。

碧可蕾塔的 `LS_Ability_Decoy` 先清除旧分身，再以 `EventSpawnUnit` 生成 `UNIT_MASTER_CH_P100`。候选读回 `GetUnitNameListAllIncludeDecoyAndTurret`（`EE6670`）。诱饵换位还需要该单位的原版归属与位置读回。上述路径均可复用场地快照和输入门控。
5. 已部署实验补丁由 `optional_host.py` 校验整个原版、两处原始字节及隔离路径，在 `EDCFA9` 尾跳进 `58D140`（原 INT3 填充）。二选模式 `0x20` 和无强制状态的 `0x0D` 设置 `DL=0x0F` 后尾跳 `DF5790`。愤怒或魅惑时的 `0x0D` 及其余模式沿用 `DEA9F0`。读取强制状态后恢复控制器参数和 Win64 栈。补丁后的确认以原生消息为准，忽略原 AI 数值返回。Teleport 主客实测通过；八向路径未接入跳板。禁止把二选消息人工写入当作确认替代。

静态候选 `D9ED00`、`D9EA80` 附近把一份上下文 `+0x7C/+0x80` 拷到输出结构 `+0x14/+0x18`。有调用来自 `EE150F`，尚未证明与技能二选写入属于同一实例，也未定位稳定 Lua 读回。读回目前以原版确认加正式结算后实际位置为准。

客机 Haste 在 `--optional-targets` 下已复现两次主机确认无回执。静态派发路径为 `DF5855 → DD7EF0`，出口依次可在 `DD7F34`（选格标记）、`DD7F9C`（地图状态）、`DD7FBA`（效果区域为空）和 `DD8051`（目标不合法）区分。实际命中哪条分支仍待实机跟踪。客机 Overheal 和 Teleport 已经通过友军原版确认，当前队伍映射保留。

## 属性增减益

- 原版战斗单位的属性增减益组件位于 `unit+0x1F8`。`ABFDA0(manager, &index, effectFName)` 写入稀疏索引，`-1` 表示缺失。有效条目由 `[manager]+index*0x30` 定位，`+0x0C` 为剩余回合。新条目保存效果行和该效果的共享对象。静态构造路径未发现施术者字段，联机来源可从主机确认的施法记录取得。
- `DB1370(manager, &effectFName, delta)` 调整已有条目时长。`DCA500(manager, &targetHandle, &effectFName)` 删除指定条目并重算属性。应用或删除后重新查找条目，避免沿用旧索引或指针。自然到期走 `DCF720`，会检查条目 `+0x08` 的状态再扣回合。
- 原版数据中 Raging Beast 同时作用于 STR 和 INT，消耗 2 TP。Haste 作用于 SPEED，消耗 1 TP。两招表定时长均为 3 回合。首次应用、续期、自然到期和客机强制读回仍需隔离实机验证。
- Raging Beast 基础效果为 `STR_UP_II_M`、`INT_UP_II_M`，武器强化换成 `STR_UP_III_S`、`INT_UP_III_S`。Haste 的基础和强化效果为 `SPD_UP_II_S`、`SPD_UP_III_S`，另有延长 1 回合的武器能力。这些取自原版 Ability、BuffEffectAtk 和 BuffEffect 表。联机以主机实际生效的 ID 和回合为准。
- Moment of Truth 原版攻击参数标记为恢复 TP，附加 `STR_UP_II_S` 和 `INT_UP_II_S`，基础表价 2 TP，本阵容的习得能力使导出消耗为 1 TP。Deadly Blaze 为可未命中的 4 TP 单格伤害技，原版负面行是 `DB_DEF_DOWN_III_L_5T` 与 `DB_MDF_DOWN_III_L_5T`。隔离回环同时回报原版 HP、TP 和逐效果时长。
- 原版表中 Focus 为自施，应用 `LUK_UP_III_0` 和 `DEX_UP_III_0` 各 1 回合。On the Attack 同为自施，应用 `STR_UP_II_M` 与 `DB_DEF_DOWN_II_S` 各 3 回合。两招均消耗 1 TP。
- 原版可达格的静态入口。移动路径构造在 `F95F33` 调用 `DBC410(battleUnit+0x160, 0)`，读回以百分之一格为单位的移动预算，并考虑禁止移动的状态。原版确认在 `DD7B14` 使用 `F5E780(map, &xyz, 2, false)` 检查已生成的可移动格，随后还需核对占用。地图枚举 `F5AEF0` 只读当前地图标志。按指定单位生成的 `F95DA0` 使用活动战斗管理器的障碍列表及共享寻路状态，尚无实机证据确认可在远端等待中调用。Bird of Prey 与 Sprint 共用 `MOV_UP_II`，房间需按主机原版移动范围验证，覆盖跳跃、障碍和地形。
- 原版路径结果的提取顺序见 `F37AA0` 与 `F4EDxx`。用 `F95DA0(&unitHandle, &blockedXYZ)` 取借用的原版结果对象，经 `F8D0A0(result, &nodes, 0, INT_MAX, false)` 和 `F93010(&nodes, &outXYZ)` 得到每格三个有符号 32 位坐标。原版用 `8A5A60` 销毁临时节点数组，用 `1280000` 释放输出坐标缓冲。该链可计算指定单位的路径，仍会使用共享寻路工作区。实机验证需在主机战斗线程、当前单位及空闲寻路状态下进行。
- 原版 Lua `GetBattleCursorMapCoordinate()` 在 `EE1CDA` 将导出的格键 Z 置 0。实际高度与格键 Z 分开。隔离主机 `--move-read` 读取平面大厅的原版移动标志，分层地图的格键需要从原版枚举结果获取。跳跃上限的原生入口是 `DBB950`，下降上限是 `DBBB50`，两者使用 `battleUnit+0x160`。
- 移动模式 `0x0A` 通知地图观察者，并由 `F62047 → F7B3D0` 生成标志。已在该模式时，再调用 `ChangeBattleUnitMoveMode()` 可能直接返回。`UpdateMoveCellInfo()` 本身重置缓存。大厅刚离开选格时 `8:12` 的可移动标志从 true 变为 false，确认事件之后读取同格会得到 false。见 [实测记录](testing.md)。

## 梅迪娜的毒状态

- 同一读取接口可覆盖原版麻痹（enum 1）、毒（2）、睡眠（3）、黑暗（4）、愤怒（6）、无法移动（8）和再生（30）。这几类共用 `DCCE10` 初始化和时长读取布局，原版表均不允许同槽堆叠。饰品再生是独立 enum 45。饰品自动复活允许两层，计数与时长分别处理。原版 `DBD6B0(unit+0x180, &outSharedPair, enum)` 获取有效来源的强引用，来源失效时返回空。使用后须按原版引用计数规则释放。跨端传阵容单位 ID，保留来源已失效的情况。

- 原版 `AUTO_POSION`（下毒）使用 `POISON_P019`，基础 5 回合，普通毒为 3 回合。下毒需要一枚解毒药丸 `ITEM_BATTLE_HEAL_POISON`。速效药 `DOPING` 需要一枚 `ITEM_BATTLE_BUFF_SPEED`，与本尼迪克的 `URGENT` 共用 `CHANGE_CT` 及 `QUICK_LINK`。天使之药 `HEAL_MIST` 需要十枚 `ITEM_BATTLE_HEAL_HP_REGULAR`。目录从原版攻击参数 `iConsumeItem`、`ConsumeItemId` 读取消耗。普通毒和梅迪娜毒共用 enum 2、持续伤害规则和状态槽。通常新效果的时长严格大于当前剩余时长，原版才重新初始化该槽。
- 精确变体取自状态条目 `+0x18` 对象的 `+0x30` 状态行，行 `+0x08` 为当前 FName。原槽条目 `+0x10` 的初始 FName 和 `+0x28` 的攻击 FName 都可能与当前变体不同。现有 `DBD590` 时长查询和 `DD4790` 移除按 enum 操作。`DD10D0` 可用该变体解析出的状态行，时长偏移以行 `+0x30` 的基础值为准。以上为静态证据，跨变体覆盖和复施待实机。
- 状态行名由 `137A580(&fname, name, 0)` 只查现有 FName，再用 `C9F9B0(&fname, 1)` 查表。隔离桥在每端比较当前行的两个 FName 分量与本地已知状态行，日志使用原版行名。另有原版反查 `1386C30(&fname, &fstring)`。原版 `EDED77` 使用新 16 字节 FString，读完在 `EDEDB6` 调用 `1280000(Data)` 释放 UTF-16 缓冲。
- 原版 `DE750C` 调用 `DBD6B0`，`DE7519` 对照候选者共享对的单位指针。`DE7525–DE7544` 在控制块非空时先递减 `+0x08` 强计数，归零后调用虚表 `+0x00` 并递减 `+0x0C` 弱计数，弱计数归零再调用虚表 `+0x08(control, 1)`。隔离来源接口复用这段引用计数流程。普通毒与黑暗的活施术者路径已在大厅双端读回。
- `DB8160(manager, &fname, enum)` 读取槽 `+0x28`。标准状态施加在 `DAFEA7–DAFF0F` 通过 `D44ED0` 查 `GOP_Battle_AbilityTable`，`+0x54` 是 `iParam1`，反射描述位于 `3D40AE8`。非零门槛满足时保存 `BATTLE_ABILITY_*` 技能名。当前投毒、两种黑暗箭、梅迪娜毒、三种睡眠招式及阴绿之雾的对应字段都是 0，经过共通路径新建状态槽时传空 FName。
- `DD1CC4–DD1D29` 在候选回合不少于旧值且技能名非空时可单独更新该字段。原版 `D704B0` 按该值查被动表现、音效和 LuaEvent。失效来源使用可读的 16 字节空共享对传给 `DD10D0`。精确同步通过隔离 EXE 检查，大厅已验证投毒与黑暗之箭在两端均读到空技能名。不同非零技能名、状态行切换和空共享来源待实机。

## 隔离战斗库存

- `D2AAC0` 重建战斗阵营数组。构造函数 `D45940` 把阵营枚举写入 `team+0x00`，并为每个阵营建立独立库存，持有的共享对在 `team+0x08/+0x10`。重建通过 `AE9B30` 释放旧阵营，随后 `D2CA30 → D27E50 → D2C960` 释放库存。原版构造、销毁和重灌均以 `C5E900(map, 0)` 清空地图。
- `D55310(&ownedTeamPair, DL=side)` 取指定阵营的强引用。隔离探针使用阵营自带的 map，检查其身份与 `*D2E160()+0x7D8` 下的持久容器不同，随后释放临时引用。菜单枚举用 `FCBDF0(map, 0, &outArray)`，输出每条 12 字节，FName 位于 `+0`、数量位于 `+8`，缓冲由 `1280000` 释放。原版改量入口 `D0CE00(map, &itemFName, signedDelta)` 支持新增、归零移除和 0 至 99 的限幅。
- 原版技能消耗在 `D954E4–D956A7` 经 `D55540(&ownedInventorySharedPair, DL=side)` 取得库存。阵营 0 会选持久 map，且 `D9550F–D9556E` 会额外触碰持久统计。Lua `ConsumeItem` 也写全局统计，`AddConsumerItem` 固定写持久库存。独立探针只验证阵营副本。正式接入须为 PvP 原版消费限定库存与统计路径，验证一次扣除并让客机读回后恢复输入。依据 Steam EXE SHA-256 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`，目前为静态证据。
- 大厅双端实测中，两进程均独立读到 TEAM_A/TEAM_B 初始数量 `0/0`，写入并读回 `1/10`，重复写 TEAM_A 仍为 1，恢复后均读到 `0/0`。双方继续交接到 rev 27。原版消费入口的结论仍来自静态分析。见 [库存实测](experiments/effects-resources.md#道具消耗目录与回报容量)。
- 消费实验在进入房间时以 `@I+` 绑定当前阵营集合和两个库存。原版查询和扣费共用经校验的阵营 map。集合重建后返回空库存，继续拦截道具持久统计和结束回写。返回标题才通过 `@I-` 恢复原版路由。Windows x64 补丁模拟覆盖启停、引用计数、持久库存别名拒绝和集合重建，真实施法扣费待大厅双端核对。
- 技能说明的 `%_ITEM_NUM_%` 在 `110A56F` 直接用持久库存调用 `F38380`。按键确认另走 `FC9D10 → FC61F0`，在 `FC6322` 也直接计数，随后与技能要求的数量比较。原版物品菜单和技能灰显判断则分别经 `FDE993`、`FDBCFE` 调用阵营库存读取 `D55540`。这解释了大厅客机技能说明持有 5、物品列表持有 10 且无法确认的现象。
- 库存桥启用时，两处直接计数都经 `D55540` 的隔离路由，再由原版 `F38380` 计数。说明读取格式化器的第五参数，确认读取 `R13`，两者都用施术者对象判定阵营。关闭库存桥或缺少施术者时保留原版读数，已失效的隔离库存计为 0。Windows x64 桩验证阵营选择、9/10 瓶门槛、引用归还与原版回退。隔离大厅验证客机以 10 瓶通过按键确认，主机从客机逻辑席位扣至 0，客机在本地 TEAM_A 读回 0。见 [库存实测](experiments/effects-resources.md#道具消耗目录与回报容量)。
- 库存与精确状态同时启用时，隔离 EXE 将库存例程放入只读可执行的 `.tsinv` 节。共享计数入口 `637F56` 优先处理 `@I` 库存命令，其余查询交给原有状态分派 `58D500`，客机保留原有状态写入入口。使用上述原版 EXE 哈希校验，双端组合补丁经静态检查可逐字节撤销。
- 天使之药为 4 TP 的全场友军回血，原版目标形态为 `EXISTS_UNIT`，消耗 10 瓶回复药。速效药与本尼迪克「即刻行动」共用 `CHANGE_CT` 和 `BATTLE_CORRECTPARAM_ABILITY_QUICK_LINK`，但使用抛物线选格并消耗 1 瓶速度药。下毒为必中的单格异常状态，`POISON_P019` 需要精确状态回报，从而区分普通毒。

## 后续状态槽的原版表核对

- `STITCH_SHADOW`、`FOOT_SWEEP`、`IVY_BEAM` 共用 `IMMOVABLE`（enum 8，精确查询选择码 `H`），基础均为 2 回合且不堆叠。三招的 `iParam1` 均为 0，状态槽的来源技能为空 FName。修艾特的武器能力为该招延长 1 回合。Ivy Beam 复用 `DEPENDS_ON_GROUND` 的原版确认，原版限制为 `GROUP_GRASS`，攻击形态为阻断直线，不创建地形。房间根据主机读回的禁移状态限制走格，仍可用技能或待机。读写原生入口沿用 `DBD590`、`DD4790` 和 `DD10D0`，写桥改用紧凑选择表。参见 [禁移状态验证](experiments/effects-resources.md#禁移状态)。
- 科迪莉娅 `REGEN` 使用 `REGENE`，3 回合且不堆叠，周期回复由 `BATTLE_CORRECTPARAM_ABILITY_HP_REGENE` 决定。大厅双端已验证主机在受术者回合开始结算回血，客机同步 HP 并读回活化 3→2 回合。到期清除由 Lua 桩覆盖。见 [愈合实测](experiments/effects-resources.md#愈合与周期回血)。
- `STARDUST` 使用 `PARALYSIS`（enum 1，选择码 `A`），`ICY` 使用 `SILENCE`（enum 5，选择码 `E`）。两招基础均 2 回合，来源技能为空 FName。Lua 用原版 `IsStatusEffectTriggered` 对照动作前后 `CHARGE_TIME`，并把差值与镜像状态数相加。Speech 复用同一沉默、睡眠槽，另同步 `DB_SPD_DOWN_II_2T`。状态桥与属性桥合用时，属性桥移至 `58DB00`，与隔离地形试验互斥。
- `AUTO_ATTACK_BOW`（Sights Set）通过原版能力类 `AUTO_ATTACK_BY_BOW` 安装 `AMBUSH_BY_BOW`（enum 14，选择码 `N`）。原版 `D69060` 施加状态并置能力旗标。回合结束 `ED8A00 → CB08E0 → D50A20` 排队，现有主机 Lua 回合结束入口耗尽队列，后续从交接快照同步 HP。事件 `0x09` 更新位置缓存，`0x0D` 的移动中断属于另一能力类。原版下次回合开始 `D51BB7` 清射击旗标。
- `STARDUST`、`SPARK`、`LIGHTNING` 施加 `PARALYSIS`，2 回合。玩家的 `ANGRY_SKY` 蓄力后攻击全体敌军，可施加 1 回合 `PARALYSIS_1T`（行码 `W`）。隐藏的 `ANGRY_SKY_EXEC` 是另一个随机单体传播指令。麻痹会取消蓄力。`SPARK`、`LIGHTNING` 的 `iParam1=4`，可用来验证原版非零技能名。
- `ICY` 施加 2 回合 `SILENCE`，`SPEECH` 同一次动作分别判定 `SLEEP` 和 `SILENCE`。两种状态均可取消蓄力。
- `PROVOCATION`、`NOSE_BREAK`、`SLANDER`、`COME_ON` 共用 2 回合 `ANGRY`，`LEAVE_IT` 使用 1 回合变体。同槽规则共用。Provoke 与王之盾的双端日志已记录强制行动与单独到期。
- 王之盾的自施能力类 21 经 `D71270 → D6D640` 创建，执行入口 `D90210 → DB12B0` 将自身作为来源、空技能 FName 和零增量传给 `DD10D0`。`INVINCIBLE_TURN_1` 为 enum 12。反射表条目位于 `3E1B4C0`，`DCCE67` 从状态行 `+0x30` 读取初始回合，`A90800` 读槽 `+0x40`，`DCF6D0` 递减。精确状态桥复用标准回合读写。enum 10 是物理反击，被误读成王之盾时会导致带反击被动的艾拉德尔在首轮交接卡住。敌方 `ANGRY_1T` 仍使用 enum 6 的回合读数和独立的原版状态行。
- 强制 AI 与远端手动回放共用 Lua 绑定 `DecideAITarget`。原版模式 `0x0D` 经 `DEA9F0 → DEABE8` 检查格标记 `0x08`，写入保留格并发送确认消息。隔离主机补丁将相同模式转到 `DF5790 → DD7EF0`，再检查玩家 UI 和可用目标，可能无消息返回。移动模式 `0x0A` 保持 stock。关闭旧确认补丁的大厅对照里，两招都产生了伤害，双方同步了 HP。新版跳板读取控制器 `+0x100` 的当前单位，再用 `DB80C0` 读取单位 `+0x180` 的状态容器。新版双端实测中，王之盾的挑衅触发原版 AI 确认，两次攻击确认均返回 0。随后同场客机手动普攻通过玩家确认并完成结算。

- 愤怒（enum 6）和魅惑（`TEMPTATION`，enum 31）使用原版 AI。零售 `GetAIType` 绑定经 `EE05A0 → DE04D0 → DB80C0` 识别，愤怒路径 `DE4ED0` 锁定状态施术者。主机在等待交接期间用精确状态槽选择原版 `OnActiveUnitAI`，愤怒优先。原生决策 `C72C0A` 对魅惑和默认类型走同一分支，目标比较器 `CB60C0/CB6260` 对两个原版阵营反转敌我。逻辑席位继续用于输入权限和胜负。双端原版行为由大厅代表场景验证。
- 安娜 `STEALTH`（enum 7，选择码 `G`）自施 2 回合，芙蕾德丽卡 `ABSORB_FIRE`（enum 22，选择码 `V`）给友军施加 3 回合。两招的来源技能均为空 FName，复用精确状态读写。隐身行的行为标记为 `NOT_ATTACKED`，火吸收行是 `ABSORB_FIRE`。主机原版负责命中与属性吸收，房间接收 HP 和状态结果。
- `STEALTH`（enum 7）与 `ABSORB_FIRE`（enum 22）可沿用精确状态时长和来源入口。火吸收还需确认受击后 HP 和状态变化。次数型盾（enum 11、13、48）的 `DBD590` 通过同一虚表读出剩余次数，`DD10D0` 可用原版回调设置差值，基础次数在状态行 `+0x34`，基础回合在 `+0x30`。先用 Dragon Shield 核对受击消耗和等待一回合保持次数，再验证冰盾双槽和反击。
- `COVER`（enum 36）以 99 为不自然递减的时长，原版安装时还在施术者施加 `COVER_MASTER`（enum 44）。安装回调 `DCC6E0` 在 `DCC79F` 读取当前攻击上下文，并从攻击对象取初始化参数。客机应先验证有完整上下文的原版安装和成对清除。Guardian（enum 35）使用原版状态行 `CHANGE_AROUND_UNIT_PARAM` 和技能 FName `BATTLE_ABILITY_GUARDIAN`。其安装与移除回调 `DC3110`、`DCD780` 管理光环。
- Stop Time 使用 `STOP`（enum 41），全场友敌排除施术者，持续两回合并取消蓄力。翠西的 `DOUBLE_TURN` 与本尼迪克的 `MULTI_ACTION` 共用 enum 19，时长分别为 2 和 1。原版在进入指令循环时取样，额外系列重置行动与移动，保留本轮 TP。仍需精确同步行身份与系列切换。

## 原版行动条

- 静态追踪 `ResetAtBar` 的 Lua 绑定 `EED140`。它经 `10C4230` 和 `10D5C80` 刷新原版行动条并清理缓存。主机原版 UI 上已观察到投网导致的目标位次变化。
- 可验证的只读采样点为 `FD4B7F`。原版行动条更新函数 `FD4B50` 从这里取得 `10C39D0` 刚返回的队列，`RAX` 指向容器，`[RAX]` 是元素缓冲区，`[RAX+8]` 是数量，步长 `0x10`。`10EAB40` 和 `10C2BE0` 按这个布局遍历。`10C39D0` 自身维护缓存。常规模式和带目标预测的模式 3 选择不同来源，采样前需要确认对应的 UI 阶段。条目到阵容单位的映射和施法实机读数仍待验证。
- `GetDamageInfo` 和 `GetMissDamageInfo` 都读取 `FB3580 → FB3390` 的战斗结果集合，元素步长 `0x68`。两绑定按标志区分命中和未命中，伤害量单独导出。投网诊断记录两张表是否含所选单位。
- `AddChargeTimeToUnit`（`ED4260`）会修改战斗单位的 CT。原版普通分支 `DDA220` 将增量加到单位的 `+0x428`，向下钳制到零，并清理 `+0x434`。有 `+0x448` 关联对象时走 `D94B80`，使用关联对象的 `+0x10`。此处证据为静态，投网是否在此更新待捕获。
- `OnEndActiveUnitTurn` 先按 `GetCurrentActionBehaviour()` 调 `UpdateChargeTime`，再处理自动攻击和胜负，最后请求 `CheckNextActiveUnit(0.2)`。静态追踪中，`UpdateChargeTime`（`EF2220`）通过单位 `+0x420` 内嵌对象的虚表更新，`CheckNextActiveUnit`（`ED9670`）会推进原版调度器的阶段。5v5 卡死修正让客机只调用这两个调度入口。客机还跳过 `OnActiveUnit` 里的 `CheckAndGoInterruptActionByActiveUnitTurnStart`，原版在该函数里扫描陷阱并处理炮塔等自动攻击。Lua 桩验证了调用边界，原生调度内部的状态副作用仍需双端复验。
- 普通与关联 CT 槽均为 `float32`。静态追踪显示 `DDA220` 在返回时仍读普通槽 `+0x428`，即使本次增量实际作用在关联槽。零增量写入仍会触及普通分支的 `+0x434`，所以不能用 `AddChargeTimeToUnit(0)` 替代纯读。在已扫描的 Lua 绑定名称中未找到 getter。独立纯读的静态候选可复用原版名称解析 `EDEAE0`，沿 actor 的 `+0x6B8` 取战斗单位，再按 `unit+0x448` 是否存在选择槽位。关联对象的语义和读取时机仍待实机确认。
- `SetupInitialChargeTimeOnMap`（`F1B770`）从初始化表取值并经 `DED6B0` 写入普通 CT，用于开局。`DEFC90` 还会写入普通分支的标记 `+0x43C` 与调度序号 `+0x440`，并清除 `+0x434`。关联分支 `DA1260` 写关联对象自己的标记和序号。实际选人如何比较这些字段仍未确认。
- 隔离预览读桥沿 `EXE+0x4E0F1D0 → +0x428 → +0x38 → +0x08` 解引用至常规队列缓存。`+0x08` 为待刷新标记，`+0x10` 是 `TArray`。仅在游戏线程读取干净缓存的前六项。首轮双端大厅读取到 30 项，前六项的虚表 `+0x68` 均指向 `DE4FA0`。它通过 `DDAD80` 检查条目 `-0x410` 的引用状态并读取 `-0x418` 的对象。静态定位的另外三个目标 `D9FD40`、`D9FD20`、`D9F320` 分别从 `+0x18`、`+0x40`、`+0x58` 取对象。各路径从对象 `+0x68` 读 FName。Lua 逐位对照阵容，要求首槽与权威活动者相符。未知布局或活动者不一致时回到只显示当前行动者。
- 隔离 CT 行动条使用 `EDEAE0` 解析战斗单位。交接携带三个普通 `float32` 的原始位。当前 CT 在 `+0x428`，回合扣除成本后的结余在 `+0x434`，当前 CT 相等时 `D41CC0` 比较结余。推进时优先消费 `+0x438` 的延迟量。原版增量入口 `DDA220` 和初始化写入 `DED6B0` 都会清除结余，隔离桥因此精确读写三个字段。有 `+0x448` 关联对象或 `+0x43C` 优先标记时退出。
- `ED427D` 把 `DDA220` 的缓存更新参数清零。客机校正并读回后将 `timeline+0x08` 置 1，由 `ResetAtBar` 经 `D2E920` 重建队列。`StartAIUnitTurn(name)` 只初始化 AI，选人由原版调度器负责。实验仅在客机原版活动者已与主机一致时刷新。客机目前只为本席的可操作回合追赶活动者，旁观时也可用主机只读队列。
- 双端都将本席设为 Team A。普通单位当前 CT 和结余相同时，预测比较器 `D41CC0` 在 `D41D98` 优先较小的原版排序阵营，再比较 FName。同分下本地 Team A 优先解释了 v4 双端 rev 12 的队列差异。`+0x440` 仅在双方均有优先行动标记时参与比较。
- v5 隔离客机将普通预测记录 `DE1B70` 的阵营字段写入点 `DE1BBA`（原始字节 `88 46 10 48 8B C6`）改为交换排序值 0 和 1。其他阵营值按原样写入。常规预测由 `D3FA00` 复制工作字段，再经 `D43DD0 → D41EC0 → D41CC0` 使用该记录。实时选人使用 `D2E6B0`、`D41AC0` 和 live getter `DE1B10`。大厅跨阵营同分复现通过。使用同一预测引擎的技能选招预览仍需单独验收。
- 主线与状态时长桥组合时，行动条路由放在 `58D180`。`GetStatusEffectCount` 先分派行动条查询，其余交给 `58D500` 的状态路由。冰墙组合改用 `58D600`，避开客机墙段读写入口。验证按逆序撤销补丁并核对原版 EXE 哈希。

## 演出与随机性

可用于后续调查的 Lua 注册入口包括 `SpawnEffect F1D860`、`PlaySE2D F129C0`、`ChangeIdleAnimation EFD270`、`SetActorAnimation F16350`、`SetActorAnimationAttack F16450`、`SetActorAnimationEx F165E0`、`SetActorFlipbookRotation EED710`、`StartAction EF02A0`、`ChangeStageCameraToActor EA5B70`、`PlaySequence F13380`、`PlayInterruptAction F124E0`。当前等待端使用有上下文的镜头、特效、声音与权威状态，尚未把所有入口和参数验证为纯显示。UTF-16 事件注册 `EventApplyDamage 117F86D`（所属函数约 `117F830`）、`EventLaunchProjectile 1183A7D`（`1183A40`）、`EventSpawnProjectile 118637D`（`1186340`）能用于定位资源事件，不等于可直接在客机调用。

命中、暴击、反击/追击、条件状态、地图和调度均有独立状态。扫描发现 `rand/srand`、`BCryptGenRandom`、`std::_Random_device` 导入，但没有证据表明一个种子能覆盖全部战斗随机。候选计算路径和状态偏移保存在 `combat_rng*.py`、`combat_seed_refs.py`、`combat_check_callers.py`。未确认的地址不要命名为“所有 RNG”或“只演出”。

### 客机即时技能演出

独立角色动作、受击和序列时点的复现步骤及双端日志结果见[动画研究](experiments/animation.md)。

2026-12-03 的客机大厅日志和本机留存的房主海港日志属于不同房间。大厅客机在 rev 22 回放冲锋斩，现存快照带 `ChargeStrike_End` 和命中音效，随后客机读回受击者及施术者的 HP。合并数值无法辨认两次变化各自属于原始攻击、反击还是其他反应。rev 27 的时间停止也走完回放函数，但该记录的特效和音效字段均为空，三名单位随后读回两回合停止状态。rev 33 的延迟伤害施加同样没有演出资源。日志中的 `replay complete` 表示回放函数返回，不能确认屏幕上确有角色动作或特效。

首测回放在读回快照前修改施术者朝向，并等待两次 0.25 秒。批量补收历史回放会延后同步。房主海港日志中的火焰魔法还出现了施放格与实际受击单位所在格不一致的实例。

现版在主机接受结算后发出技能、施术者、施放格、实际变化的单位及其结算位置，包括新施加的状态行和场地变化标记。客机读回快照后按修订消费事件，使用本地原版表资源调用 `SpawnEffect` 和 `PlaySE2D`。首次对齐跳过历史演出，之后只处理近两个修订内的事件。缺资源、目标退场或格位已经变化时跳过对应提示。结算快照只能确认最终变化，逐次受击、反击和倒地顺序需要主机提供阶段事件。

原版 `BeginPlaySequenceForBattle` 会处理反击、追击、雷电传播伤害和行动结束后的数值。静态反汇编确认 `SetActorAnimation` 与曾出现在客机崩溃栈中的 `SetActorAnimationEx` 共享 `CCEA20`，因此普通同名动画入口也需要确认上下文。蓄力使用的 `ChangeIdleAnimation` 只证明对应待机姿势有可复用入口。角色攻击动作、投射物、反击和追击应逐入口验证。隔离探针需对比演出前后的 HP、TP、CT、状态、格位及场地对象，并确认快照重送、快速交接和断线恢复都不会重复播放。

## 失败路线与崩溃证据

| 路线 | 证据和工程结论 |
| --- | --- |
| 直接克隆酒馆地图或改短/长包名 | 新包不在原 AssetRegistry。标题探针连原版短名也仅见 `OpenLevel returned`，不足以归因于新包。原版/alias/标题冷加载崩溃读取 null，重复栈首 `D32C30 → EA36B3 → 2A14750 → 31105BE`。正式路径先建 NewGame 上下文，再打开原版已注册关卡。 |
| 在酒馆已注册关让六个 PvP 单位走原部署预览 | 曾见关卡 Lua 与六个创建调用结束，原版准备阶段读 null。准备预览和正式阵容上下文可能冲突，具体空对象字段未确定。标题主线跳过剧情部署。详见 [加载测试台](../mods/tavern_pvp/lab/README.md)。 |
| 客机调用完整战斗序列作为“仅播动画” | 序列包含实际施法、用 TP、伤害和反应，客机缺失或处于不同上下文会崩溃/漂移。早期客机报告读取 `0x8`，栈首 `CF821B → F166D9 → E91AE4`。静态确认 `CF821B` 是读 `[rax+8]`，返回点 `F166D9` 位于 `SetActorAnimationEx`，紧接对 `CCEA20` 的调用。缺失的是哪项角色/动画上下文、错误形参和实际触发招式仍未证明。当前不跑第二份权威计算，演出优化应以后逐入口验证。 |
| 其他早期标题原生崩溃 | 本地 XML 保留两类。读 null 栈首 `2A1F0D4 → CEFFDA → FEA46C → FE81E2 → 10B83CB → F042ED`。写访问异常栈首 `11FA964 → EA0DC9 → 12037A5 → 1215F68`。没有足够日志将它们分别归因于某个技能、插件、输入或错误用法，避免填补因果。 |
| 客机交接时的鼠标回调 | 草地崩溃栈首 `10AC3C5 → 10032FC → 1000302`，读取地址 `0x68`。该回调绕过移动锁。隔离版在 `10AC3C0` 检查活动单位为空后跳往原版清理 `10AC494`，保持原来的栈帧和 unwind 记录。适用 EXE SHA-256 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`。 |
| 同种子双端执行全部动作 | 尚无可覆盖所有随机点、队列及状态的完整映射。更改种子也不校准分歧的事件顺序。这是保留研究路线，当前权威链以单端执行为准。 |
| 只发 `UNIT_WORK_END` 或复用普通移动保留格来做二段 | 失去真实校验/写入，读的是不同偏移。现有隔离跳板是可工作的替代。 |
| 客机只调用 `SwapUnitPosition` | 旧回环客机读回仍是旧格，后续移动曾从旧格开始，最终快照才对齐。焦点可能加剧，但无法单凭日志归因；该函数使用预定格。当前快照重放和输入门控分别解决占位、过早操作。 |
| 每个快照都重施 Bulwark，或复制任意地图字节覆盖地形 | 前者刷新三回合效果，用户观察到不消失。后者未验证，还涉及动态对象与碰撞。当前 Bulwark 用施放编号去重和专项清除；冰面只单向施加。 |
| 房间读 `CheckNextActiveUnit` 返回就立即拿下一人 | 实验读到空，游戏稍后进入下一活动回调。保留回调采样与终局例外。 |

原始 crash XML 可在 `build/pvp_lab/<模式>/profile/Steam_PvPLab*/Crashes/` 找到。该目录可能被清理，以上已保留去除绝对基址的关键堆栈。不要发布带设备、用户、存档或绝对路径的原转储。

## 光环与成对状态的原版上下文

- 原版 `GOP_Battle_Ability` 与状态表和 `DAFEA2 → DD10D0` 的入参对照显示，`COVER`（enum 36，基础时长 99）的槽来源为 `BATTLE_ABILITY_COVER_P001` 或 `BATTLE_ABILITY_COVER`，两招 `iParam1=2`。`DCC6E0` 在施术者安装 `COVER_MASTER`（enum 44，基础时长 2），并在 `DCC8D9`、`DCCA03` 两条路径使用空攻击 FName。`CHANGE_AROUND_UNIT_PARAM`（enum 35，基础时长 3）保存 `BATTLE_ABILITY_GUARDIAN`（`iParam1=1`），安装与移除由 `DC3110`、`DCD780` 管理光环。`STOP`（enum 41，基础时长 2）的 `BATTLE_ABILITY_TIME_BREAK` 的 `iParam1=0`，故槽来源为空攻击 FName。它作用于施术者以外的友敌并取消蓄力。
- 客机掩护继续从标准精确状态同步接口进入。原版 `DCC6E0` 经 `DE3B60` 获取战斗控制器，并在 `DCC79F–DCC7BF` 从 `+0x110/+0x118` 取得当前攻击对象，在检查空指针前调用其虚表。静态候选为复用 `DDB397` 的原版对象工厂 `D9BBD0`，传入结果共享引用、来源单位共享引用、类别 1 和技能 FName。应确认 `DED4D0` 返回有效的已学技能索引，并核对攻击对象虚表 `+0x118/+0x120` 的参数读回。同步调用 `DD10D0` 前可临时安置该对象，返回后恢复控制器原引用，按 `DDB3CB–DDB3EA` 归还临时强、弱引用。完整的 `DDB260` 还会切换 UI 模式并发送消息。隔离首局证实可创建配对，但写桥的布尔标记覆盖了 8 字节 FName 栈槽的最高字节，使 Number 被读成 `0x01000000`。修正候选将标记移至原版状态调用前尚未使用的 `[rsp+0x30]`，并验证只在要求空技能来源时才允许显式清零 FName。大厅复测成功读回两种技能来源。

- 掩护计时槽的来源由 `DCC75E–DCC796` 取得受保护者引用，并在 `DCC961/DCC968` 安装至施术者的管理器。客机适配保存并恢复控制器攻击对象，只在原版技能索引及攻击数据名称匹配时才施加 `COVER`。计时修正在原版活槽确认来源后更新时长，配对清除走原版状态移除。隔离二进制回归覆盖状态写入分支、原版回退和库存桥的组合。
