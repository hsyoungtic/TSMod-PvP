# 蓄力技能接口与验证

## 原版结算与同步

四种原版技能的蓄力速度均为 25。主机调用 `BeginPlaySequenceCTForBattle` 和 `RegistDelayAbility`，由原版决定释放时机、选定范围、命中、TP 与中断。Delayed Damage 是异常状态在后续回合引爆，沿用异常状态同步。

| 技能 | 原版目标 | 开始序列 | 已取得的证据 |
| --- | --- | --- | --- |
| Heavy Smash | 施术者周围 | `LS_ABILITY_HEAVY_SMASH` | 大厅双端分别验证自然释放和麻痹中断。释放后 4 TP 归零，中断时保留 4 TP |
| `PENETRATE_ARROW_II` | 直线 | `LS_ABILITY_SILVER_ARROW_CAST` | 房间模拟登记与延后命中两名目标 |
| 怒天 | 场上全体敌军 | `LS_ABILITY_ANGRY_SKY` | 双席房间模拟晚扣 5 TP、范围伤害与精确一回合麻痹 |
| 陨落的太阳（Sunfall） | 圆形区域 | `LS_ABILITY_FIRE001_START` | 大厅与草地分别实测主、客席。草地客机读回两名目标的 HP 与火格 |

- `native_result @CH:S<单位>` 建立待释放记录。房间保留登记修订号、技能与原版确认的目标格。
- `OnActiveAbility` 中的 `BeginDelayedAttack` 和 `DeleteActiveAbility` 为原版释放证据。只有匹配登记施术者、技能及攻击参数的激活进入 `engine_next @CH:R<单位>:<登记修订号>`。多个结果按原版达到结算边界的顺序附到本次交接。
- 原版清掉蓄力状态或施术者退场时，用 `C<单位>:<登记修订号>` 清理待释放记录。PvP 不重跑技能或模拟中断规则。返还 TP 与否由原版 HP、TP、状态和位置读数决定。房间拒绝过期修订、重复结果和客机代报。
- 陨落的太阳在释放交接时采样登记落点半径 2 内的实际火格。只有原版报告燃烧的格子才进入 `@CB:`，冰、积水和熄火仍走既有地形回报。该技能要求地形桥。
- 客机收到有序事件与战场快照，使用现有单位、异常状态、地形读回。客机行动条仍使用普通 CT 与原版队列读回；未验证蓄力占位在客机原版行动条上的展示。
- 客机读取攻击表的 `iChargeTimeIdleAnim`，在施术者的快照对齐后用 `ChangeIdleAnimation` 切入蓄力姿势。四招的原版动画编号均为 57。该接口在角色处于待机时立即切换，正在播放动作时更新其待机姿势。每次登记只应用一次，原版释放或中断后恢复战斗待机，退场时清除本地记录。主机继续播放原版技能序列。

## 回归与现场记录

- Lua 桩覆盖登记、原版释放回调、终局交接，以及同一即时行动添加麻痹并清除蓄力。房间模拟覆盖中断与释放的差异、同次交接的多个结果、过期与重复事件拒绝、精确状态和火格回报。
- 客机 Lua 桩覆盖姿势登记、同一快照反复渲染、再次蓄力、恢复战斗待机和施术者退场。
- 大厅动画探针位于 `build/title_pvp_charge_visual_probe/run-20261202-195411-{host,guest}.log`。主机施放陨落的太阳时，客机在 rev 6 调用一次蓄力姿势，在 rev 26 原版释放后恢复待机，后续交接正常。
- 大厅双端日志位于 `build/title_pvp_charge_lifecycle/title-pvp{,-peer}-hall.log`。陨落的太阳首次登记保持 2 TP，原版释放后 TP 为 0，艾泽娜 HP 从 462 降至 357。两次释放均未产生火格。
- 草地双端日志位于 `build/title_pvp_charge_grass/run-20261202-194329-{host,guest}.log`。客机施术者在 `10:10` 对 `12:12` 登记，释放使两名目标 HP 分别从 498 降至 319、522 降至 328。主机回报 `@CB:12:10`，客机同次交接读回燃烧。
- 麻痹中断的大厅日志位于 `build/title_pvp_charge_interrupt_retry/run-20261202-194833-{host,guest}.log`。Heavy Smash 在 rev 37 登记。Stardust 附加两回合麻痹，主机同一回报提交 `@CH:C1-1:37`，客机在 rev 44 读回中断。特拉维斯的 HP 与 4 TP 都保持原值。
- 隔离自动探针可在 `--manual-enter` 下由操作者从标题进入自定义战斗，之后自动 Ready。目标 `charged-1-1` 让探针先进入技能射程，再等 `1-1` 登记蓄力后施法。

## 安装目录中的工具

| 工具 | 用法 |
| --- | --- |
| `TSMod/tools/tspak.py`、`dtparse.py`、`lubcrypt.py`，以及 `TSMod/build/unluac.jar` | 从本机原版 PAK 对照技能、攻击参数和状态表。缺少调用链时，提取对应 Lua 并反编译。 |
| `TSMod/docs/research/inspect_lua_bindings.py` 和 `combat_disasm.py` | 查找原版 Lua 注册入口与目标函数边界，保存可重复的只读查询。已在当前 EXE 找到四个登记与释放相关绑定的注册记录，函数语义仍需核对。 |
| 游戏安装根 `ghidra/` | 在 Ghidra 中对照三个队列入口的共享调用、生命周期与目标字段。现场目录是源码树，发现脚本 `Ghidra/RuntimeScripts/support/analyzeHeadless.bat`。本机默认 Java 是 17，该源码配置要求 25，未确认有可直接运行的发行版。静态工作可先走项目的 PE/Capstone 脚本。 |
| 游戏安装根 `x64dbg/release/x64/x64dbg.exe` | 对隔离主机下断点确认调用顺序和读数。记录 EXE 哈希、模块 RVA、技能、席位与修订号，配合双端 Lua 日志复核。 |
| `TSMod/tools/lua51/` 和 `TSMod/tools/repak/repak.exe` | 分别用于 Lua 桩、编译和 PAK 文件验证，输出使用独立构建目录。 |

现场核对原版 EXE 的 SHA-256 为 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`。工具所在的安装目录与正式运行时保留原样，调试与打包均在隔离目录完成。
