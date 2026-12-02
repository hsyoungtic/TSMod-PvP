# 场地对象与地形

[实验索引](README.md) · [现行构建与验证](../testing.md)

## 场地单位接口验证

从 `build/title_pvp_ice_wall_main` 起，`start_pvp.ps1` 在常规本地双端中默认启用冰墙，可用 `-NoIceWalls` 关闭。旧构建继续通过 `-IceWalls` 显式启用。指定 `-StatusBridge`、`-BuffRead` 或 `-SkillBridge` 时，启动器选择对应的专项桥。Steam 跨机入口尚未接入冰墙。

`build/title_pvp_ice_wall_main` 通过启动参数回归、主机与客机的地形/行动条/墙段补丁静态校验、场地对象及双端文件桥回归，以及 73 条结算和 107 条准入契约。本次未启动游戏。此前大厅双端实测已确认三段墙读回、双席击破及旧墙格重新可走，详见 [技能证据](../skill-evidence.json)。非致死 HP 更新已有单窗口证据，双端非致死读回和客机主动施放待实测。

由仓库根构建常规包，再运行 `py -B -X utf8 mods/title_pvp/tests/verify_field_objects.py build/title_pvp_field_objects_checked`。回归覆盖主机权限、无效回报拒绝、墙格阻挡、创建、更新、移除、文件 IPC 与 Lua 客机读回。新版 `--effects-probe` 离线包记录原版地图机关的模板、位置、HP 变化和原版陷阱检查及激活返回值，跳过选向用的 `GHOST_TRAP`。正式陷阱管理器与踩格结算仍待双端实机验证。

大厅单窗口原版探针使用 `build/title_pvp_field_objects_probe_checked`，日志与阵容归档在 `run-hall-20261201-101945`。克伦蒂在 `9:12` 对横排施放冰墙，原版序列 55 扣 2 TP，`8:12`、`9:12`、`10:12` 同时结冰并各生成 50 HP 的地图机关。剑兵攻击 `10:12`，该段 HP 50→0，随即进入下一单位回合。原版 `GetUnitGopId` 对这些机关返回空值，机关枚举名为 `UNIT_MASTER_OBJ_ICE_ROCK` 或其数字后缀。二次施放时可复用该枚举名，联网对象身份需要区分不同批次。延斯使用序列 169 在 `11:9` 和 `11:10` 放置弹簧陷阱，两次均确认朝向并扣 1 TP。剑兵踩格后原版 `CheckTrapOnMap` 和 `CheckAndActivationTrapOnMap` 均返回 1，随后进入路德鲁夫回合。此次记录属于单窗口原版证据。

冰墙镜像探针包为 `build/title_pvp_wall_mirror_probe`。隔离大厅开启 `TSMod_TitlePvP.effects-probe` 后，在同一 Win64 目录写入 `TSMod_TitlePvP.effects-replay` 一行 `wallcycle 10:12`。进入首个玩家回合时自动执行创建、将 HP 50 调整至 25、移除。每一步等待原版地图机关枚举、格占用和 actor 读回一致；日志各有一条 `PvP effects wall mirror`。只有实机通过后才将此适配器用于客机实时同步。

单窗口大厅实测归档在 `build/title_pvp_wall_mirror_probe/run-hall-20261201-103702`。首个玩家回合由克伦蒂触发探针。创建读回通过，`TSMOD_WALL_PROBE` 在 `10:12` 登记为原版地图机关并占用该格，HP 为 50。HP 50→25 的读回超时，当时 actor 仍有效且占用该格，日志未输出实际 HP。移除读回通过，actor、机关枚举及占用记录均已清除。原版同局继续交接给吉拉。客机实时同步仍待独立确认机关 HP 写入与双端读回。

复测包 `build/title_pvp_wall_hp_probe` 沿用同一阵容和 `wallcycle 10:12`。创建读回通过后调用一次 `AddHP(name, -25)`，记录调用、实际 HP、朝向和占格。只有原版机关读回仍为 50 HP 且朝向一致时，才再调用一次 `ApplyDamage(name, 25)`，最后独立验证清理。Lua 桩已覆盖扣血成功、无变化、HP 变为其他值以及创建失败。

单窗口复测归档在 `build/title_pvp_wall_hp_probe/run-hall-20261201-105051`。冰墙创建后读回 50 HP、朝向 0、占用 `10:12`。`AddHP(-25)` 和 `ApplyDamage(25)` 均返回 `nil`，调用后原版读回仍为 50 HP、朝向 0，格占用也未变化。随后移除通过，原版正常交接给吉拉。下一轮验证机关属性的原版 HP 写入。

用同一 PAK 和阵容启动 `py -B -X utf8 mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak build/title_pvp_wall_hp_probe/TitlePvP_P.pak --wall-hp-probe`，可验证机关属性的写入路径。该隔离启动选项只将诊断墙 `TSMOD_WALL_PROBE` 的 `AddHP(-25)` 调用转到机关属性写入，要求属性虚表匹配且当前 HP 为 50。日志仍以 `AddHP` 标识这次 Lua 调用，实际 HP、朝向和占格由原版读回。补丁的 stock 哈希、反向还原和 Win64 桩已验证，覆盖普通调用分流、未知属性类型拒绝、50→25 单次写入和共享引用平衡。

原版机关 HP 写入的单窗口实测归档在 `build/title_pvp_wall_hp_probe/run-native-hall-20261201-105536`。`10:12` 创建时读回 50 HP，经过机关解析和 `DDA4C0` 写入后读回 25 HP，朝向 0 和占格一致。移除后 actor 无效、格占用为空且机关索引已清除。隔离补丁 EXE 的 SHA-256 为 `d1d5b8d7256c430ff10d6a1a477128ac6a786122e002da92d3bda711b83f8e5d`。该证据覆盖一段墙的单次非致死写入和移除。多墙、任意有效 HP 及联网交接仍需验证。

同轮用户报告部分单位缺少移动预测高亮。离线标题对战在进入原版移动模式前清除并刷新活动单位的可达格，覆盖双方换阵营及重新进入选格。修正版为 `build/title_pvp_field_objects_move_refresh`，Lua 桩验证两席位刷新调用顺序、场地机关不触发刷新。同一大厅复测中，克伦蒂移动至 `9:12` 后对 `9:11` 施放冰墙，原版在 `8:11` 和 `10:11` 生成各 50 HP 的墙段。用户确认冰墙格不可落脚。此前缺少移动高亮的具体单位及其画面恢复情况尚待确认。日志归档在 `build/title_pvp_field_objects_move_refresh/run-hall-20261201-102527`。

## 陷阱、云梯、炮塔与诱饵

5v5 大厅回归 `build/title_pvp_mimic_registration/run-20261202-233617-5v5-{host,guest}.log` 中，客席延斯在 rev 218 建塔于 9:10，rev 221 炮塔转向，延斯从 536 HP 降至 450 HP。原版建塔在 RVA `FB0CD3` 附近以 A 队调用 `DEE2C0`，该入口仅处理内部分类 4。首轮调用对应 Lua 接口仍复现友伤，随后直接通过炮塔管理器验证实机对象也拒绝了该分类分支。原版构造 `DFA000` 另有普通 A/B 队表示，自动选敌的原版路径也读取普通队伍。现按管理器找到炮塔战斗对象，分别复用 `DEE2C0` 或 `DEE2E0` 并读回。主机读取施法者队伍，客机按本地席位映射。Win64 与 Lua 回归覆盖两种表示和两席映射。

同局客机稍后在 rev 231 选择「乘胜追击」时崩溃，异常读址为 `0xA5`。支持的 Steam 版本哈希见 `optional_host.STOCK_SHA256`。转储栈定位至 RVA `10A9548`，预览收到空预测结果后仍读取其字段。客机场地兼容桥对该结果使用零 HP、TP 变化及零附加标志，保留原版预览后续调用和引用清理。PE 安装与回滚及 Win64 空值分支已验证。5v5 复测中客机 rev 121 多次扫过炮塔格 9:11，rev 123 成功施放，rev 126 继续交接。原崩溃涉及的阵亡格条件待复验。

大厅 1v1 实机探针 `build/title_pvp_turret_team_fix/run-20261203-000038-{host,guest}.log` 中，客席延斯在 9:11 建塔。延斯位于 9:10，对方剑兵位于 9:12。炮塔首发转向剑兵，双方读回剑兵 522→424 HP，延斯保持 536 HP。客机对炮塔的可攻击选区仍待实机复验。

### 混合技能包

本地 `-AllSkills` 同时载入地形与场地、状态、增减益、库存、溢出治疗及原版行动条。组合布局将增减益和客机墙段 HP 补丁移入 `.pvpfg`，库存沿用 `.tsinv` 的读写，状态及行动条通过同一原版回调依次分派。主客机分别通过 Windows 映射、分派标志和补丁逆序还原检查。

两局大厅双端均使用主线失焦保活。首局 `build/title_pvp_combined_fields_live/run-20261202-043045-{host,guest}.log` 验证加速、冰封结冰、炮塔创建与行动条，冰封当次未附加沉默。第二局 `build/title_pvp_all_skills_live/run-20261202-043542-{host,guest}.log` 完成七次脚本施法。冰封同时回报结冰和两回合沉默，吉拉的溢出治疗读回 855/450 HP，梅迪娜的回复药在两端从 10 减到 0，炮塔建立并触发自动射击。最后客机莱昂纳尔的 Speech 与存续炮塔进入同一快照，客机在 rev 72 读回三名目标的睡眠、沉默和降速。覆盖范围为本地文件回环的混合抽测。

| 类型 | 当前验证 | 联机接口缺口 |
| --- | --- | --- |
| 陷阱 | `build/title_pvp_field_managers_v5/traps-host.log` 和 `traps-guest.log` 验证布置、八向中的方向 7、触发、扣血、击退、注销和交接。 | 八向均有隔离单端确认。跨机仍待验证。 |
| 云梯 | v6 双端验证延斯布置两种云梯、原版移动 `15:2→15:3`、替换同类旧梯，客机读回保留的二号梯及新一号梯。隔离镜像探针验证原版双向攀爬边和旧边撤销。 | 客机发起搭设和反向爬升待补实机。 |
| 炮塔 | v3 双端验证部署、各扣 4 TP、511 HP 及替换。v4 验证原版自动射击、伤害及炮管转向读回。v6 验证双端受击、HP 更新及销毁。 | Win64 回归已验证静默门的正反分流，实机阳性对照待补。 |
| 诱饵 | `build/title_pvp_decoy_network_v2` 验证主机创建、替换、换位。`build/title_pvp_field_focus_v2` 验证客机创建、替换和 AI 移动。v6 验证客机发起换位，双端读回换位后的两格。 | 诱饵被击杀后清除的双端实机验证。 |

双端探针 `run_steam_probe.py` 与 `start_pvp.ps1` 共用 `focus_keepalive.ps1`，仅按本轮两个隔离 EXE 的绝对路径补发激活消息。`build/title_pvp_field_focus_v2` 中，两端日志在前台为桌面时继续推进，期间主机结算客机施法并完成交接。使用 `--manual-enter` 时，由操作者进入两端「自定义对战」并选择 Ready。

v6 的日志在 `build/title_pvp_field_managers_v6/run-20261202-035911-{host,guest}.log`。诱饵换位扣 2 TP，客机 rev 29 读回施术者在 `18:22`、诱饵在 `17:23`。客机 rev 43 同时读回两种云梯，rev 62 读回一号梯替换。

炮塔双端日志在 `build/title_pvp_field_turret_v3/run-20261202-040810-{host,guest}.log`，客机 rev 22 和 49 分别读回 `17:1` 的 U1 和 `17:2` 的 U2。场地回报携带底座离散方向与炮管角度。炮管以百分之一度传输，偏移 18000。

大厅测试 `build/title_pvp_field_turret_v4/run-20261202-041411-{host,guest}.log` 中，延斯将炮塔搭在 `9:11`。客机剑兵位于 `9:10`，主机在原版交接中回报剑兵 HP 522→424 与炮管 −90°，客机在 rev 29 读回两者。客机脚本曾在炮塔建立前普攻 `9:11`，原版判定格内无目标。后续探针的 `basic turret` 指令会等对方炮塔出现在快照中再攻击。

大厅复测 `build/title_pvp_field_turret_v6/run-20261202-042021-{host,guest}.log` 使用主线失焦保活。脚本等待炮塔出现且单位有剩余行动次数，再从 `9:10` 分三回合普攻 `9:11`。主机原版结算至 275 HP、39 HP、移除，客机分别在 rev 26、34、42 读回，主机继续交接至 rev 44。v5 曾在同回合重复提交普攻，房间按剩余行动次数退回。v6 的三次请求均由主机原版确认。

`build/title_pvp_field_managers_v4` 的移动在主机预约阶段返回 `UNIT_WORK_COMMAND`，预约格停在角色原地。原版光标锁会挡住 `MoveBattleCursor`。v5 在刷新移动范围并进入移动模式后解锁光标，按原版 AI 的等待顺序读回选格，再确认预约并执行路径。探针为同一段移动最多提交两次。v5 捕兽夹使主机剑兵 HP 522→444，留在 `9:10`。弹簧陷阱使客机剑兵 HP 522→465，从 `9:12` 弹至 `6:12`。客机分别在 rev 46 和 62 读回陷阱移除，主机完成两个回合的交接。

诱饵复测使用 `--effects-probe --skill-probe`、`docs/test-fixtures/demo-field-interfaces-hall.json`、内容为 `trace` 的单端探针标记，以及 `TSMod_TitlePvP.effects-replay` 中的 `decoycycle 8:15`。单端标题自动导航先用右键关闭启动时的更新日志。

炮塔的独立生成实验 `build/title_pvp_field_turret_replica_v1` 中，Lua 调用 `SpawnUnit` 后查询 actor 格位，原版普通战斗单位解析分支在 `CEE389` 解引用空指针。已把这条候选从常规探针撤下。复测应先读取独立炮塔管理器与地图占用，正式镜像需通过机关创建路径改为原版识别的对象。

## 草地火冰、寒地冰锥、投网与冰棺

草地火冰重叠使用 `demo-terrain-reactions.json` 和 `--grass-arena` 构建。隔离主机以 `--optional-host --terrain-bridge` 启动，隔离客机以 `--peer --terrain-bridge` 启动。文件回环指定 `--native-attack --host-actions --optional-targets --effects-test --terrain-bridge --lab-timers`。分别将冰攻覆盖仍燃烧的格和火攻覆盖仍冻结的格，检查主机回报 `@F:` 熄火与 `@R:` 地形变更。后者用 `I` 清除冰面、`W` 生成积水、`D` 清除积水、`N` 清除积雪。原版没有生成积水时应只回报清除。客机逐格读回后才能输入。

积雪清理使用街道阵容 `demo-gelid-barrage.json`。让吉邦娜站在积雪或已冻结格，选择与敌军同一轴的方向施放「寒地冰锥」。核对所选格之外的同轴冰格、主机 `@R:N` 清雪回报和客机 `snow clear mirror` 读回，随后核对观战期间高亮消失且可以继续交接。

投网和冰棺使用 [大厅阵容](../test-fixtures/demo-net-launcher-icy-tomb.json) 和相同的地形桥启动参数。延斯对主机剑兵投网时记录双方施术前后的 TP、主机原版行动条上剑兵的位置，以及实际交接。冰棺先用范围冰魔法冻住主机单位脚下与相邻空格，再由客机克伦蒂施放。检查主机 HP 回报与 `@R:I`、客机的逐格融冰读回，以及相邻空格的冰是否保留。

## 街区融雪

街区融雪复测使用 `demo-area-fire-street.json`。隔离主机以 `--optional-host --terrain-bridge` 启动，隔离客机以 `--peer --terrain-bridge` 启动。文件回环同时指定 `--native-attack --host-actions --optional-targets --effects-test --terrain-bridge --lab-timers`。重放客机芙蕾德丽卡在 `17:24` 选 `14:23` 的炎击魔法。核对主机 `native result` 的额外融雪格集合、客机逐格 `snow melt mirror ... applied=true`、TP 只扣一次及后续移动或交接。效果是否自然消退需要另测。

## 关闭技能第四批：火点与冰面

`build/title_pvp_terrain`（`--skill-probe`）复用既有地形桥接入芙蕾德丽卡 `Blazing Chains` 与克伦蒂 `Glacial Moon`。`original_combat.py` 把 `FLAME_CHAIN` 归入 `fire_point`、把半径二的 `ICE_SPECIAL` 归入 `ice_area`，并把强化解除（`DB_UN_BUFF`）作为零回合增益回报放行。客机按原作回报的地形格和增益时长同步。

| 检查 | 结果与类型 |
| --- | --- |
| verify_skill_contract | 通过。73 条结算契约、107 条准入契约，共 1600/642 次状态访问与 17,396/5,136 次转移断言。 |
| verify_engine_ice | 通过。新增冰川月用例确认半径二冰面只取原作回报格、目标增益被零回合回报清空；既有火点/冰面/移动增益无回归。 |
| verify_host_actions、verify_spectator_lua、verify_remote_weapon_lua、verify_field_objects | 通过。 |
| 真实引擎探针 | `build/title_pvp_terrain` 隔离主机，2 招均 `native/ok`：`FLAME_CHAIN` TP 3→1、目标 HP 487→312；`ICE_SPECIAL` TP 3→0、三名敌人受伤（312→63、553→359、522→351）。 |

探针不读取地形，燃烧格与原作一致由房间地形回报与契约覆盖。日志见 `build/title_pvp_terrain/run-skill-probe.log`，证据见 [技能证据](../skill-evidence.json) 的 `2026-12-01-terrain-skills-c`。

## 冰棺、寒地冰锥与范围冰魔法的实机记录

- **`title_pvp_snow_readback` 大厅回环。** 客机延斯从 `11:11` 选主机剑兵 `11:15`，主机序列 147 扣 TP `3 → 2`，客机收到回报后继续交接。主机依序选中奈维、克伦蒂、延斯、剑兵。日志未采集施法前的行动条，需补命中和前后顺序证据。随后剑兵站到冰格 `10:13`，客机克伦蒂选它施放 Icy Tomb。主机序列 82 扣 TP `5 → 2`，剑兵 HP `522 → 314`，回报 `@R:I10:13`。客机读回该格融冰和伤害，快照保留相邻空冰格 `10:14`，随后继续交接。

- **`title_pvp_snow_clear` 街道回环。** 吉邦娜在 `16:1` 选 `18:1`，主机序列 199 扣 TP `3 → 0`，结冰回报含 `17:1;18:1;19:1;20:1`，清雪回报为 `@R:N17:1;N18:1;N19:1;N20:1`。客机两类回报均逐格读回 `applied=true`。主机下一单位回报 `2-2`，客机延斯进入命令阶段，之后继续交接。该次施法各单位 HP 未变化。

- **`title_pvp_area_ice`。** 主机奈维 rev 4 在 `9:15` 施法，原版序列 30 回报 `8:15;9:14;9:15;9:16;10:15`。客机克伦蒂 rev 13 在 `9:10` 施法，主机回报 `8:10;9:9;9:10;9:11;10:10`。两次 TP 均 `3 → 1`，客机十条 `ice mirror` 均为 `applied=true`。克伦蒂随后移到 `8:8`，rev 18 交接给客机剑兵。

## Blazing Chains 与 Glacial Moon

`build/title_pvp_elemental_dispel` 使用 `-BuffRead` 启用属性和施法时的地形回报，可加 `-StatusBridge` 记录独立状态。合并版的本地文件桥还支持 `-SkillBridge`，用于同时启用增益同步和完整地形反应，自然熄火与融雪同步依赖这一地形桥。该组合与异常状态桥分开运行。Steam 对战入口尚未开放增益桥。

- 房间模型覆盖双席发起、主机回报伤害和 TP、Blazing Chains 的单格火与移动下降，以及 Glacial Moon 的半径 2 冻格和多个正面效果清除。Glacial Moon 的原版攻击表仅开启移除全部正面增益。用例同时保留目标既有减益、独立中毒和友军、未命中及圈外敌军的增益。缺失或越界回报保持当前租约和战场状态。
- Lua 桩覆盖半径 2 的轴向与斜向格，客机逐 ID 清除归零的增益并读回，同时保留减益。未启动原版游戏。
- `verify_engine_ice.py` 修改原版攻击表重建技能目录，确认半径改为 1 或范围改为单点时，地形和驱散准入均失败。同时移除全部减益的配置也会被拒绝。
- `verify_skill_contract.py` 通过 73 条结算与 107 条准入契约。房间和 Lua 专项以及 `verify_stage.py` 均通过。

### 冰月驱散对照

安装包的中英文技能说明都只列冰伤与冻地。攻击表里的 `BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL` 引用 `BATTLE_BUFFEFFECTATK_DB_UN_BUFF`，其 `bRemoveBuffAll=true`、`bApply=false`。该记录表达的移除标志与实机结算存在差异，具体原生判定条件尚未定位。

`build/title_pvp_glacial_moon_native_compare_v6/run.log` 记录隔离单端原版玩家流程。探针预置站位和两份 3 回合加速，键盘确认后原版回送 `NO_OPTIONAL_EFFECT`，随后原版 `EXEC_ACTION` 执行序列 142。序列返回和行动结束事件后，中心吉拉（10:11，HP 450→288）与邻格瑟雷诺亚（11:11，HP 521→348）的加速都保持 3 回合。行动结束采样后直接把冰月攻击参数传给 `AddBuffDebuffToUnit`，两份加速同样保留。

原版正常施放复现了双端结果。房间和 Lua 桩里注入的增益归零用于验证快照传输和客机镜像，冰月的实机验收应以命中、扣 TP 和冻地为准。
