# 主机原版执行实验

原版 `OnActiveUnitAI` 先由 `StartAIUnitTurn`、`SYS_WaitAIDecide` 和 `GetAIAction` 选定指令，然后用 `ChangeBattleUnitAttackMode`、`MoveBattleCursor` 和 `DecideAITarget` 准备攻击。确认的即时攻击进入 `BeginPlaySequenceForBattle`。此序列包含正式施法及引擎内部的命中和反应。动作完成后，原版还会检查陷阱与地形伤害，派发伤害和未命中事件，再派发动作结束事件。

实验模式由客机原版指令面板选择技能和目标格。客机提交的是技能 ID 与坐标。主机读取自己的游戏数据表，重建攻击参数，调用原版目标确认与战斗序列。普攻使用当前阵容的武器条目和 `ATK_CAT_WEAPON`。目标确认后用 `GetCurrentAttackCommand` 校验原版实际解析出的攻击参数。Lua 保留原版动画中的计算，由玩家指令替代 AI 选招。目标确认失败时结束这一局，并在日志里记录失败步骤。

施法前后比较场上存活单位的 HP、TP、格坐标和朝向。房间只接受主机提交的原版结算，并把结果及演出事件发给客机。Ice Arrow 和 Bulwark 仍使用各自的实验同步字段。地图静态资源由双方各自加载。

主机回合结束调用 `OnEndActiveUnitTurn`，它用 `UpdateChargeTime` 处理集气，再由 `CheckNextActiveUnit` 选择下一单位。房间等待主机的下一次行动回调。主机在应用旧快照前，一起回报引擎选中的单位及当时的 HP、TP、格坐标和朝向。上一轮调度实验中，`CheckNextActiveUnit` 返回时回调尚未触发，立即读取会得到空值。Now…! 由主机的原版集气决定结果。Twofold Turn 的追加阶段保持在同一原版回合内，最终交接包含两个阶段的移动和行动标记。

## 仍需接通的原版路径

- Teleport 已有双端二次选位测试路径。二次选朝向仍需实现联网传递，Springboard 还需同步生成的地图对象。
- 蓄力技能先用 `BeginPlaySequenceCTForBattle` 和 `RegistDelayAbility` 进入原版待执行队列。后续从 `OnActiveAbility` 开始，通过 `BeginDelayedAttack` 取得激活的技能，再执行序列和 `DeleteActiveAbility`。这一段的结果发生在常规施法回报之外，需要接入独立的原版事件回报。
- 持续状态和地形仍缺逐效果的同步。现有单位回报已能保留回合末的 HP 等变化，状态记录、地形的消失与扩散，以及其他地图对象仍没有完整快照。
- 移动暂用现有同步方式。客机演出使用镜头、特效和音效。调度由主机引擎决定，完整原版流程还需补上上述路径。

## 蓄力与持续状态的事件边界

Sunfall 的原版参数分别指定 `LS_ABILITY_FIRE001_START` 和 `LS_ABILITY_FIRE_001`，并配置蓄力状态 `BATTLE_STATUSEFFECT_FIRE_001`。开始蓄力、登记完成、实际释放是不同事件。客机需要各阶段对应的演出标记。主机原版 `OnActiveAbility` 完成结算后，再发送这次命中与地形结果。

持续状态至少需要截取施法结束、`OnPreStartActiveUnitCommandSelect` 和 `OnEndActiveUnitTurn` 三处。回合开始会调用 `ActionStatusEffectAtTurnStart` 与 `SlipDamageOnTurnStart`。回合结束可能调用 `AutoAttackImpl`，并发生状态数量下降。比较前后快照可以分辨新增、清除和触发。Lua 公开的状态枚举和 `IsStatusEffectTriggered` 提供状态存在性，尚未给出原版剩余回合或叠层。

`--effects-probe` 的离线探针会记录这些边界、蓄力序列、实际触发的技能 ID，以及公开枚举可读取的单位状态。动画与结算仍由原函数执行。客机未来只消费演出事件和主机状态，先前用于镜头和命中特效的入口仍可复用。

## 插入行动与交接

| 原版边界 | 结算入口与联网归属 |
| --- | --- |
| 施法内的反击、追击 | `BeginPlaySequenceForBattle` 依次排空 `PlayCounterSequence` 和 `PlayPursuitSequence`，每次等待原版序列结束。当前主机在施法及收尾之后采样场上单位，可以用同一笔 `native_result` 回报这些反应造成的 HP、TP 和位置变化。 |
| 插入攻击队列 | `AutoAttackImpl` 每次取队首执行，等待序列、清除队首，再处理伤害及该次插入引发的反击。原版可在移动后、行动结束、回合末或下回合开放指令前进入它。施法收尾中的队列可随 `native_result` 回报。网络移动目前直接同步落点，尚未复用原版移动后的队列入口。 |
| 可操作回合之间的连锁 | `OnEndActiveUnitTurn` 在 `UpdateChargeTime` 之后可能执行队列。主机在下一次玩家回调中运行 `OnPreStartActiveUnitCommandSelect`，处理原版跳过和行动前阵亡，再用 `engine_next` 回报可行动单位及 HP、TP、坐标和朝向。这条路径通过 Lua 桩与文件桥验证，连续插入和 TP 仍需实机检查。 |
| 集气完成后插入释放 | 原版以 `UNIT_ABILITY` 进入 `OnActiveAbility`，通过 `BeginDelayedAttack` 取出登记的招式，结算后删除队列项，再调用 `CheckNextActiveUnit`。PvP 包装现在保留这种回调类型。联网仍需把释放归到当前主机交接，接受连续多次释放，直到真正的玩家单位就绪后才开放指令。 |

诊断日志为队列记录触发阶段和执行前后差异，并单独记录反击、追击确实启动的调用。多个反应可以属于同一笔主机动作，或同一次主机交接。接入后应在当前交接完成前处理相关事件，避免反应占用一次玩家指令或扣除额外行动次数。

主机在 `OnEndActiveUnitTurn` 或 `OnActiveAbility` 返回后可以通过 `engine_next 0-0@<单位快照>` 提交终局。房间只在快照确认至多一方存活时接受该结果，直接结算胜负。

## 二次选位与选朝向

以下地址为 Steam Win64 原版 EXE 的模块 RVA。普通确认输入以 `DL=0x0F` 调用 `0xDF5790`，该函数根据光标模式分支。主机目前使用的 `DecideAITarget` 则跳到 `0xDEA9F0`，只分派 `0x0A`、`0x0D` 和 `0x10`。

| 原版模式 | 确认时的状态变化 | 取消时的状态变化 |
| --- | --- | --- |
| `0x20` 二次选位 | `0xDF5AB5` 读取光标格。验证函数 `0xF5E780` 通过后，才写入攻击上下文的 `+0x7C`、`+0x80`、`+0x84` 并发出 `UNIT_WORK_END`。非法格跳过写入及发消息。 | `0xDEA035` 清空上下文 `+0x88` 的列表，切换至 `0x22` 后发出 `UNIT_WORK_CANCEL`。 |
| `0x1A` 二次选朝向 | `0xDF598A` 通过 `0xDDC6F0` 解析光标朝向，写入同一上下文的 `+0x6C`，发出 `UNIT_WORK_END` 并切换至 `0x1B`。 | `0xDEA02D` 切换至 `0x1C` 后发出 `UNIT_WORK_CANCEL`。 |
| `0x1D` 陷阱选朝向 | Springboard 的原版 Lua 先建立陷阱预览，再调用 `ChangeAttackTargetRotateTrapMode`。确认沿用朝向分支，结束时切换至 `0x1E`。 | 原生分支切换至 `0x1F`，Lua 收到 `UNIT_WORK_CANCEL` 后销毁预览并返回指令选择。 |

联网指令需要保留初次目标与第二次选择。主机收到第二次选择后应在当前原版模式下触发对应确认，收到原版确认后才开始施法。手动发送 `UNIT_WORK_END` 会跳过验证和状态写入。Lua 的 `GetReservedMoveTargetCoordinate` 读取另一对字段（`+0x54`、`+0x58`），目前只用作诊断对照。

`0xDF598A` 从光标对象的 `+0x1C0` 读取四元数，经 `0x13028F0` 转为旋转角，再由 `0xDDC6F0` 按 45° 区间离散化，首个边界是 22.5°。原版方向顺序为 `0,4,2,5,1,6,3,7`，末尾回绕到 `0`。协议应独立携带这个八向枚举。当前的 `MoveBattleCursor(x,y)` 是移动到格的入口，主机还需验证可以设置并读回选方向所用的旋转值。

原版表中 Springboard 与 Immovable Trap 都使用 `CHANGE_DIRECTION`。Springboard 由 P020 学习，玩家脚本会创建 `GHOST_TRAP` 供选方向，在取消和进入正式施法时都销毁预览。Immovable Trap 指向敌方目标，走普通二次选向分支。诊断包为离线阵容加入 P020，并记录进入陷阱选向和收取原版确认或取消时的预览格、预览朝向。预览朝向是对照读数，正式方向仍以原版攻击上下文 `+0x6C` 为准。

离线探针在打开选择模式、读取确认或取消消息时记录初次目标、当前光标及普通移动保留格。该记录保留原函数和消息的一次性读取语义。运行 `py mods/title_pvp/tests/verify_optional_selection_binary.py` 可复核上述 EXE 分支，运行 `py mods/title_pvp/tests/verify_effects_probe.py` 可检查探针行为。

### Teleport 联网测试

客机使用原版面板选择队友，然后选择落点。房间保存 `技能@队友格@落点`，拒绝地图外及已占用的落点。主机按原版顺序提交两次选择。只有收到原版第二次确认才播放并执行技能。确认失败会退回客机的选招阶段，保留行动次数、TP 和原有剩余时间。房间还会检查结算中的存活受术者是否抵达提交的落点。

在仓库根目录构建并用 `lab.py launch title-pvp --test-pak <PAK> --optional-host` 启动主机，再以相同 PAK 使用 `--peer` 启动客机。启动回环的 `steam_game.py` 或 Steam 的 `steam_pvp.py host` 时一起指定 `--native-attack --host-actions --optional-targets`。测试阵容见 `tests/teleport-match.json`。主机启动器只会修改指定版本的隔离副本。Steam 的客机使用同版 PAK 和通信脚本即可。

实验主机的 `DecideAITarget` 转发模式 `0x0D` 和 `0x20` 至原版玩家确认入口，其他模式沿用原生 AI 入口。模式 `0x0D` 必须走玩家路径，因为普通 AI 目标确认直接发出 `UNIT_WORK_END`，不会进入二次选位。测试主机的普通技能仍读取带原生确认消息的路径。

### 空间交换与固定对局

空间交换按原版 `IsAssignUnitSelectAbility` 和 `GetDefenderInfo` 校验目标，调用 `SwapUnitPosition` 后执行原版序列。房间核对两名单位是否分别抵达对方原来的格子。客机没有原版施法设置的预定格。应用互换快照时，客机使用原版格位设置函数经过一格空位依次落位，读回成功后才开放指令。主机在施法前拒绝指令时清除待执行项，把操作权交回客机。

`py mods/title_pvp/tests/verify_fixed_map_battle.py <构建目录>` 通过两个生产文件桥回归大厅的传送、交换、拒绝重选及终局快照，并用 Lua 验证主机施法调用顺序。该自动测试使用模拟的引擎回报。打包目录附有 `demo-teleport.json`，同一阵容可在原版引擎中测试两项技能。

### 客机提交后的观察

客机写出一条指令后立即进入观察模式，可以移动镜头并打开光标所在格的单位详情。等待中的确认键只用于查看或取消选中。下一条指令须等当前指令收到对应序号的回执、主机执行或交接结束，并从客机引擎读回权威快照中的格位、朝向、HP 和 TP。单位详情在快照版本变化时关闭，便于应用最新状态。回执超时会退出当前对局，避免原命令仍可能生效时开放重复提交。
