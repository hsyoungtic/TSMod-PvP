# 架构与接口

## 运行路径与模块

| 路径 | 职责 |
| --- | --- |
| `mods/title_pvp/rules.json`、`match_rules.py` | 声明预算 5000、最多每侧三人、对称人数、英雄唯一、部署分区和起始朝向。常规目录含 30 名原版可玩角色和 6 个士兵模板，默认 50 级，配置了 `hall`、`harbour`、`street`、`mine`、`field2`、`ruins`、`border`、`fortress`、`salt`、`street_c` 十个原版关卡。 |
| `original_combat.py`、`build.py` | 从已安装 PAK 读取单位、单位成长、职业、装备、技能、攻击参数、增益和 WB 地图。分出 `moves`（近似浏览器原型）、`native_moves`（允许走原引擎）、`native_blocked`（原因列表）。生成 Python 与 Lua 共用的部署目录。合并标题、进度、各战场关卡、BattleBase 和中英文菜单文案。 |
| `planner.py`、`match_rules.py` | 本地图形布阵与 JSON 导出。用技能点和金币扩展规则应从这里与 `rules.json` 一起变更。 |
| `draft_server.py`、`draft.html` | 本地双端网页竞拍。单位暗标竞价、物品拍卖、双方布阵，房间为唯一权威。导出沿用 `version/map/teams`，另附拍卖与物品记录，不改战斗协议。 |
| `src/config.lua`、`title.lua`、`progress.lua` | 校验本地部署串/联机 profile。标题用原 Credits 挂钩进入自定义 PvP，创建新游戏上下文，进度挂钩打开已注册关卡。避免酒馆存档依赖。 |
| `src/arena.lua`、`match.lua` | 阵容、等级、英雄装备/能力和阵营；禁用教学，跳过原剧情部署，处理撤退/胜负并返回 Startup。英雄可能使用 Master ID 当 actor 名，士兵使用 `PVP1_A` 一类名称，双方共用匹配的 slot ID。 |
| `mods/tavern_pvp/src/battlebase_append.lua` | 共享原版回合、远程友敌关系、暂停和指令面板支撑。通常把注册阵容的回合转为玩家，保留 `UNIT_ABILITY`。离线每回合切换友敌关系，Steam 各端始终以本席为友军。接管自动存档，不使用剧情战斗命令存回正式存档。 |
| `src/steam_match.lua` | 当前联网 Lua。选择、等回执、应用快照、旁观、主机远程施法、原版回合交接和回报。 |
| `sync_match.py` | 房间 `Match`、同一实现上的 HTTP 同步战斗原型。维护席位、动作所有权、快照和超时。其 `cast` 路径可用近似公式。目标开发走 `--native-attack --host-actions`。浏览器使用 8 位十六进制公共房间码或 24 位席位邀请码，与 Steam Lobby ID 独立。 |
| `steam_game.py` | `GameBridge` 在各端用文件连 Lua 与房间。脚本本身可不经 Steam 联网层，以同一房间驱动两个隔离实例。 |
| `match_picker.py`、`match_picker.html` | 房主滚动选档和好友邀请页。临时 HTTP 地址只绑定回环。页面提交候选编号或好友 ID，桥在主线程锁定存档和调用 Steam。 |
| `steam_pvp.py`、`steam_native.py` | Steam Lobby 和 SteamNetworkingMessages 的桥接。房间只在主机进程。无 `--game-dir` 会进入浏览器模式。 |
| `optional_host.py` | 独立的原版 Lua 绑定跳板补丁。仅用于固定哈希的隔离主机 EXE，给 Teleport 提供原版玩家两次确认路径。 |
| `src/effects_probe.lua`、`mods/tavern_pvp/lab/` | 诊断与隔离运行时。探针须 `--effects-probe` 构建、离线 PvP 并在 Win64 置 `TSMod_TitlePvP.effects-probe` 内容 `trace`。 |
| `mods/tavern_coop/`、`mods/tavern_pvp/` | 早期酒馆/部署/原生 NPC 接管实验。除共享 BattleBase 及 lab 外，标题包不依赖单独安装它们。 |

跟踪游戏资源时从 `decompiled/Newera_Handling/Battle/BattleBase.lua` 找 Lua 调度，以实际 PAK 的 DataTable 和原 EXE 校验。编译后 Lua 在生成的 `stage`，上游反编译资源无需随源发布。

## 主机权威

主机选招和客机选招都使用原版指令面板与目标光标。客机选择成功后先退出本地施法上下文，将技能 ID、目标格，以及 Teleport 的第二落点交给房间。主机权威模式下，房间按坐标格式转发普通技能目标和第二落点。获得执行权后，主机验证活动单位，使用 `SetCurrentAttackCommand(name,"UNIT_ATTACK",category,commandId,"")`、`ChangeBattleUnitAttackMode(category,commandId)`、`MoveBattleCursor(x,y)`、`DecideAITarget()` 和原版消息确认。读取 `GetCurrentAttackCommand()` 的类别和攻击参数，防止 Lua 选单与引擎参数错配。房间使用 `native_pending` 保存发动席、施术者、对象、攻击表、剩余时间、初次格和目的格。主机权威模式中，房间转发技能时不重复判断 TP、沉默和场地占用。地形及场地对象的结算仍要求同步桥能表达原版回报。

- 原版即时结算由 `BeginPlaySequenceForBattle(name,index,Category,InfoGopId)` 执行。Lua 执行原版 `OnStartUnitAction`、保留面向、等陷阱和处置伤害/未命中、动作后的连锁与动作结束事件。Swap Unit 先用 `IsAssignUnitSelectAbility`、`GetDefenderInfo()[1].Id` 验证实际目标，再 `SwapUnitPosition` 后运行原版序列及原版收尾。
- 施法前后遍历存活单位。已知只纳入 HP、TP、位置、朝向及少数专项效果；数目变化且无法解释的异常状态使行动中止，避免默默接受遗漏状态。房间以 before/after 的差更新 HP、TP 并做范围/占位检查。原版状态缺失时可以失败。没有把原版伤害公式移植到这条路径。
- `native_reject` 是主机在执行前退回客机招式，恢复剩余时间和输入，未扣房间动作或 TP。`native_abort` 适用于已执行而无法结算等故障，房间结束作平局。
- 主机确认选格后执行原版移动路径和移动结束事件，并回报实际落点与结算结果。移动后可攻击，攻击后也可移动。房间管理动作余量和额外行动。
- 主机原版 `OnEndActiveUnitTurn` 推进 CT。房间等待 `engine_next`，主机在新回调中先执行 `OnPreStartActiveUnitCommandSelect`，再读取当时的 HP、TP、格位和朝向。完整回报的 TP 直接用于双端快照，兼容的仅单位 ID 交接继续由房间按基础值计算回复。原版跳过或行动前阵亡的单位由主机继续推进，主机在交接中完成原版跳过或额外触发，再回报下一名可行动单位。行为值为移动位 1 加行动位 2，首回合调度为 -1。交接期间至多剩一方存活时，主机可回报 `0-0@<rows>`，房间据此结束对局。Heavy Smash 与 `PENETRATE_ARROW_II` 在实验模式登记蓄力，释放后的结果随交接回报。
- 主机原版引擎负责 CT 调度与行动顺序。`engine_next` 和 `native_result` 通过末尾可选 `@AT:` 回报最多五个后续阵容键，允许同一单位重复。房间把当前活动者和后续条目放入 `turn_preview`，客机在暂停菜单查看。`@AT:-`、无法使用的行动预测与缺少预测段的交接均清空旧预测。房间丢弃无法使用的 `@CT:` 和 `@PC:` 集气样本，继续处理有效的主机回报。
- 原版行动条在现有交接的 `@CT:` 中按存活阵容键顺序携带 CT、同分结余和延迟的原始浮点位。房间保存该交接版本和数据，在原版技能结算后清除上一份 CT。兼容客机的文件桥将 CT 附在快照末尾。客机原版活动者与主机一致时，客机按此批量对齐并读回，再刷新原版条并比对前六项。客机行动回合的原版显示和跨阵营同分已通过双端验证。旁观时可通过暂停菜单查看只读顺序。
- 普通技能结算可附带推进前的 `@PC:`，字段排列与 `@CT:` 相同。客机先读回状态和增益。只有本地行动者和来源交接版本均对齐时，才写入推进前的 CT。若客机也收到同回合的待交接快照，则按主机的移动和行动标志推进一次本地时钟，等待主机确认下一行动者。已经收到交接、错过来源版本、读回失败或涉及特殊时钟时，沿用原有交接路径。

### 其人之道

构建从原版主动技能表读取复制许可。原版目标为本场敌方，`bEnableCopy` 和 `bEnableCopyAtEnemySide` 任一为真即可成为复制候选。原版表有 159 条带标志的主动记录。排除抢劫后，158 条均可根据主机记录的施放历史进入原版登记流程。现有 PvP 阵容可正常施放其中 20 条，其余 138 条还需要来源或施放兼容。

房间维护最后的复制历史、待原版判定的候选和已获得的临时命令。主机收到候选后用原版函数判定成败，房间核对来源与技能并提交结果。原版历史写入函数只接受 Team B 来源。主机为远端席位调用时临时对齐施术者和来源的阵营，调用返回后立即恢复。主机登记结果可以包含任意获原版许可的主动技能。临时命令出手时查询对应的 PvP 结算定义，由碧可蕾塔施放并沿用普通指令的准入、执行及回报。复制命令使用原版基础消耗和射程，场地对象与回合效果由实际施术者产生。蓄力回报同时保留施术者和技能定义来源，沿普通回合交接同步释放与中断。客机目前以原版复制入口重试本地菜单登记。后续若增加原生接口，应复用原版成功后的登记逻辑来镜像房间结果，避免客机重复掷点。

## 原版动作与回合交接

| 阶段 | 推进条件 |
| --- | --- |
| 可选指令 | 房间检查当前版本、活动席位、动作余量及技能目录。客机提交后进入观察，文件桥 ACK 带回处理结果。 |
| 原版确认和执行 | 房间持有 `native_pending`，主机确认原版目标并执行。确认失败走 `native_reject`，恢复计时。执行完成且无法同步结果时走 `native_abort` 或等待租约到期，房间判平局。 |
| 结算入房间 | 房间校验 `native_result` 的单位、效果与地形后应用结果。需要换人时由主机推进原版 CT。 |
| 等待原版交接 | 房间等待 `engine_next`。主机处理原版跳过、回合边界及迟发回调。房间校验交接后公布下一次行动或胜负。 |
| 客机应用快照 | 客机等待 ACK 和主机待办清除，在本地引擎读回已启用的同步项。等到本席可行动且读回一致，才恢复指令输入。 |

主机原版结算模式下，行动端用原版 `GhostPlayer` 在本地预览落点，并从预览格打开技能菜单。菜单右键取消会恢复起点。确认技能后，行动端恢复起点并发送一条 `move_cast`，包含移动格、技能、目标格和原版要求的二次选择。移动后待机使用 `move_wait`。

主机确认并执行原版 `field_move` 路径和移动结束事件，再以 `native_result` 回报实际战场状态。移动成功到达且行动者仍可施放时，房间直接登记待执行技能，主机从实际落点重新确认目标。陷阱或移动中断按原版移动回报推进回合。技能重新确认失败时，保留已经结算的移动，恢复当回合剩余操作。独立的 `move` 仍可用于探针。房间可达格用于诊断和浏览器模式。

Steam 房间检查移动指令的格式、回合归属和普通移动次数。房间地图表之外的落点也交主机确认，实际落点随原版结算和回合交接同步。原版技能表标记的 `bIsNotEndAction` 在每个回合共用一次机会，结算成功才记为已使用。组合指令在移动前读取这项次数。双方在打开原版技能菜单前应用同一个 `SetUsedNotEndAction` 标记。

### 单位数值回报

| 时点 | 主机读取 | 房间应用 |
| --- | --- | --- |
| 原版动作 `native_result` | 按阵容键读取动作前后的 `GetUnitStatus().Hp/Tp`，并记录结束格位和朝向。已经执行的反击和追击一起计入。 | 常规 HP、TP 增减量合并至房间值并限制在范围内。HP 归零、用尽 TP 和启用原版桥的超量治疗各有显式处理。 |
| 原版交接 `engine_next` | 原版推进 CT、结算回合触发并确定下一位可行动单位后，读取当前 HP、TP、格位和朝向。 | 完整回报采用主机绝对值。旧的仅单位 ID 兼容路径由房间计算基础 TP 回复。 |
| 客机应用已接受的修订 | 客机比较本机 `GetUnitStatus()` 和房间快照。 | 存活单位按差量调用 `AddHP`、`AddTP`，写入后比对绝对值。退场、格位交换、超量治疗及效果有各自的应用接口。同步成功后开放本席指令。 |

技能接入完成后，再统一单位数值回报的约定，包括来源、采样时点、绝对值或增量、合法范围、归零或缺失的含义，以及客机读回条件。同一动作内的命中、反击和追击还需保留原版顺序，为后续完整动画播放提供依据。

### 场地单位基础接口

房间以 `Match(..., field_objects=True)` 接入独立快照。主机在原版结算和回合交接中回报 `@OBJ:`，字段依次为稳定 ID、类型、原版模板、来源单位、坐标、八向枚举、HP 和余量。每次回报完整快照，`@OBJ:-` 表示空。房间核对 ID、来源、地图格和阻挡格占用后才接受整次回报。墙格从房间移动范围和技能位移落点排除。场地单位独立于战斗阵容及行动条，每份快照最多 32 个。

Lua 主机适配器读取原版冰墙机关，为棋局中的墙段分配稳定 ID。客机适配器通过 `read()`、`create(id, object)`、`update(id, object)` 和 `remove(id, object)` 应用快照，核对原版机关索引、格占用、朝向与 HP 后才恢复输入。主机决定冰墙寿命与移除时机。隔离客机补丁通过原版机关属性更新存活冰墙的 HP。常规本地双端默认启用冰墙，可用 `-NoIceWalls` 关闭。异常状态和增益专项使用各自的桥组合。正式陷阱触发还需采集主机原版移动反应。

## Steam 线上包

`steam_native.py` 为 Windows x64 Steamworks flat ABI，App ID 1850510，默认 DLL 为 `Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll`。接口使用 Matchmaking v009、NetworkingMessages v002、Utils v010、User v021，发送通道 49、标志 `8|32`，上限 50000 字节。为两人创建好友 Lobby，标记 `tsmod-pvp=1`，使用 Steam 64 位十进制 Lobby ID。只有同一 Lobby 中的对端会被接收，首个通过 PING 的合格 Steam 身份绑定客机。跨机器要求两个不同 Steam 账号；相同账号的双端验证走 `steam_game.py`。标题没有 Steam 输入房间码的组件，外部 Python CLI 负责加入。

UTF-8 JSON envelope 包含 `protocol=23`、十进制字符串 `lobby`、请求 ID `request`、`kind`。`setup` 下发阵容、目录 SHA-256、原生模式和全技能构建校验。全技能入口分别验证主客隔离 EXE 和已安装 PAK，客机比对主机的 PAK 与目录 SHA-256 之后以 `runtime_ready` 确认。确认后才处理该客机的 `view` 和 `command`。command 的 action 字段是带 `revision/action/target` 的对象。主机以完整当前 view 或 error 回应。客机 RPC 请求超时 4 秒。

主机在好友房间有空位时通过 Steam Friends v017 发布 `connect` 富状态。客机处理「加入游戏」对应的 `GameRichPresenceJoinRequested_t`，也处理接受邀请后的 `GameLobbyJoinRequested_t`。两种回调和手工输入房间 ID 共用房间标记、主机身份和握手校验。Steam 建房已验证，好友界面和双账号跨机战斗待验证。 [跨机验证](testing.md#steam-跨机全技能)

## Lua/Python 文件协议

- 即时技能回报可在 `@PJ:` 之后和 `@PC:` 之前携带 `@AC:攻击参数`。房间只转发原版目录中有动作资源的条目。快照把攻击参数和出手前格位编码为表现事件的可选前缀。客机在状态读回、施术者存活且格位吻合时播放一次。
- `move_cast` 使用 `移动格@技能@目标格`，可追加 `@二次落点` 或 `@d方向`。原版移动和技能分别回报，房间在接受第一段回报时决定是否登记第二段。
- 启用祈雨同步时，主机在动作与交接回报里附带 `@WX:` 天气枚举，并沿用 `@F:` 和 `@R:` 上报熄火与积水变化。房间对天气和地形结果一并校验。客机读取 `|WX:` 后先应用天气，再用主机快照校正随机生成的积水。天气及全图合法格的积水读回一致后才能接管。

Steam 消息版本与这里的本地 ASCII 格式各自独立。规划新增回报时按满编双方各九人及可同时出现的效果检查容量。

属性增减益接入由原版攻击表和效果表驱动。普通单格、原版条件选人及全体友军效果复用同一条回报路径。构建检查基础效果、已装备的替换效果和时长强化能否用当前协议完整表达。主机在动作结算与交接时回报逐效果时长，客机逐项对齐并在读回后开放输入。已有机制新增技能时，按实际新增的目标模式或副作用补自动回归，共用已验证的双端机制证据。覆盖表仍逐招保留各自的证据范围。

开启新的机制时先确认它会改变哪些主机状态以及客机何时读回。剩余机制包括原版可达格、精确异常状态变体及来源、库存与次数、动态战场对象、天气及全局地形、延迟与额外行动，以及复制和回溯涉及的历史状态。每类机制须验证其代表性的同回合结算、交接和边界情况，后续技能按原版参数复用接口。

以下都在每端隔离 `Binaries/Win64`。房间短令牌是 Steam Lobby 低 48 位或本地随机 48 位的 12 位十六进制值。

- `TSMod_TitlePvP.online`：`steam[-native] <session> <seat> <map> <p1 ids> <p2 ids> <p1 grids> <p2 grids> <p1 facings> <p2 facings>`。配置兼容省略格位/朝向的历史串。标题将校验后的串以前缀 `TSMod.TitlePvP.1` 写到 `TSMod_TitlePvP.request`，关卡一次性读取并清空。`TSMod_TitlePvP.txt` 是本地布阵器文件。
- `TSMod_TitlePvP.steam-command`：ASCII 单行 `<session> <sequence> <revision> <verb> <target-or-none>`。`native_result` 和 `engine_next` 的目标最大 6144 字符，其余目标最大 512 字符。verb 为 `ready/move/undo_move/move_wait/cast/native_begin/native_result/native_abort/native_reject/engine_next/wait/withdraw`。动作序号只增，桥单文件串行，每端独立 ACK。
- `TSMod_TitlePvP.steam-state`：Python 临时文件后原子替换。Lua 最多接受 16384 字节，心跳旧于 12 秒视为失联数据。以管道分段 `header | ready | reach | units | turn_preview | completed | frozen | bulwark | remote | visual`，异常状态桥开启时再附 `| statuses`。实际分隔符两侧无空格。header 严格依次为 `session revision ack failed winner active remain moved undo actionsLeft freeUsed schedule iceTest hostActions engineOrder unixHeartbeat`。随后按顺序附上可选标志 `optional_targets`、`terrain_bridge`、`overheal_bridge`，前置未启用的标志用 0 补齐。winner 0 运行、1/2 胜、3 平，active `0-0` 未开赛，schedule 破折号表示无交接。
- 单位段每个记录 `seat-slot,x:y,hp,maxhp,tp,skill,facing`，分号隔开。技能始发 `skill@x:y`，Teleport 为 `skill@sourceX:sourceY@destX:destY`。技能结算目标 `attackFacing@id:oldHP:newHP:oldTP:newTP:x:y:facing;...`，冰箭另附 `@ice` 或 `@dry`。主机权威交接 `id@key:hp:tp:x:y:facing;...` 自首回合起携带单位回报。房间兼容旧首回合的单独活动 id，终局 id 可用 `0-0`。位置交换由目标和两条单位回报表达。
- 地形段为冰格列表，出现火格时附加 `/火格列表`。隔离融雪试验可再附 `/x:y:revision,...`，用 `-` 补齐前面的空列表。范围火或冰的结算末尾附 `@x:y;x:y;...` 或 `@dry`。启用融雪时，范围火可再附一段 `@x:y;x:y;...`，仅记录这次原版施法后积雪消失且产生积水的格。客机按格和回报版本去重，在读回雪已消失且积水存在后才开放操作。Bulwark 列表为 `id:castRevision:remainingTurns`，视效段记录 revision、actor、facing、effect、sound 及受影响单位的 HP/TP 变化、优先行动提示。Steam wire 和文件 IPC 是独立层。

### 原版回报的公共字段

`native_result` 的动作前后单位记录和 `engine_next` 的交接单位记录各自保留自己的格式。Lua 在二者末尾按同一顺序拼接以下可选段，Python 房间先校验，再应用公共状态。招式特有的目标、落点和地形范围仍由各自的规则验证。

| 后缀 | 内容 |
| --- | --- |
| `@F:` | 自然熄灭或被清除的已记录火格。 |
| `@R:` | 冰面解除、清雪、积水生成及消退的格位变化。 |
| `@S:` | 状态桥回报每个存活单位的毒、黑暗、睡眠和活化。新版 `X;` 格式逐槽传持续回合、状态行、技能名代码与施术者 ID。旧格式按动作推断施术者。 |
| `@V:` | 增益桥开启时，每个存活单位按 `buff_schema.py` 排列的原版效果时长。 |

两个效果桥开启后都要求完整的存活单位记录。原版增益读取失败时，动作走现有中止分支，交接则等待下一次采样或交接超时。

新版隔离状态桥在每端独立解析原版行名。精确记录按顺序编码槽、回合数、状态行、技能名和施术者，`0` 表示空技能名，`00` 表示无可解析的施术者。客机以原版状态行的基础回合数计算写入偏移，并在状态行、余量、施术者与技能名读回一致后恢复输入。旧版大厅已验证普通毒和黑暗到期。精确协议已在大厅验证普通毒和黑暗的来源与到期，并通过房间和 Lua 回归覆盖毒变体、空来源及未知值。原版变体、复施和来源失效待实机。

生成的房间最大 HP 包含已装备武器的永久固定 HP 修正。大厅的原版首回合回报与安娜 490、修艾特 487 的目录上限一致。被动回复沿用主机的回合交接回报。

## 客机接收与输入

房间接受结算后，文件桥持续读取最新快照。客机状态文件丢失时，即使房间版本未变也会补写。客机拒绝早于已见版本的快照。快照缺失或原版读回未完成时，客机锁定输入并等待下一次快照，对照实际读值补齐差异。状态对齐后才进入行动者交接，已对齐的行动者可以直接恢复输入。原版行动条遇到暂时无法读取或写入的普通 CT 时，同一交接版本可重试一次。部分写入须先回滚并读回，才能重试。

回合恢复日志记录起始版本、最新版本和卡在状态读回还是原版调度。持续 30 秒无法恢复时，客机报同步错误。同一次恢复收到更新的快照时沿用起始时间。主机原版动作只执行一次，房间提交后的恢复沿用权威快照。

`submitOrder` 将 guest 指令写入文件后进入观察模式，允许镜头/光标和本地引擎所在格的单位详情，但只读观察时无下一条提交。等 ACK、主机远程动作/回合交接结束，再从引擎读回 HP、TP、格位和四向朝向。位置对换先拿有效空部署格做临时放置，使用 `SetActorMapGridLocation` 完成两格，再读回以免以旧格开始下一步。此修复已自动验证。客机详情在快照版本变化时关闭，之后可重新检查。未收到回执 20 秒会退出该场，旧命令不会被静默重发。此输入门控用于当前主机权威路径。旧的本端原版攻击租约 `send` 仍用同步返回。

死亡时尝试销毁 actor，当前活动单位延后处理。客机可按启用的模式读回火、冰、积水、清雪、专项异常状态、逐 ID 增减益和场地对象。本地 `-AllSkills` 可在同一份快照同时读回这些数据、库存及溢出 HP。普通单位的集气值由兼容客机按交接版本读写，带关联对象或优先标记时使用只读顺序。完整状态表及任意地形变化仍属后续范围。
