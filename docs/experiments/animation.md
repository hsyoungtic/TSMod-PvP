# 动画研究

完整即时技能演出需要记录施术者的起手、挥击或施法、投射物和落点，以及按结果触发的命中、受击与倒地。主机运行原版序列并继续负责战斗结算。客机在读回快照后重放经过验证的表现事件。结算快照中的最终数值用于确认结果，命中、反击和追击各自的先后顺序需要额外采样。

## 默认出手动作

构建从 `GOP_Battle_AttackParam` 和 `AnimationAssetTable` 生成攻击参数到动作资源的映射。主机报告原版实际选用的参数，客机在状态读回后以自动恢复待机模式播放。回放依照结算修订去重，场上位置与出手格吻合才播放。逐项映射覆盖 36 个单位的 193/199 条即时指令，按单位和指令统计，含普攻和已配置道具。需要从序列补动作的 6 条为 `FALCONRY`、`ASSAULT`、`GRAND_CROSS`、`HI_JUMP`、`SHORYUKEN`、`EARTH_CRACK`。蓄力释放、复制者的动作资源和施术者换格后的演出另行验证。

大厅隔离回环 `build/title_pvp_cast_motion_probe/run-20261204-053320-{host,guest}.log` 中，客机路德鲁夫移动后施放普攻，主机回报其实际三阶武器攻击参数。客机在 rev 7 播放 `ATK_BOW`，主机芙蕾德丽卡从 450 降至 259 HP。主机随即施放火魔法，客机在 rev 11 播放 `ABL_FIRE_MAGIC`，路德鲁夫从 480 降至 279 HP。两次原版动作调用均返回成功，后续交接正常。该轮以日志验证原版调用，画面实测证据仍以回旋斩探针为准。

## 隔离构建

```powershell
py -X utf8 mods/title_pvp/build.py build/title_pvp_animation_trace --animation-research
py -X utf8 mods/title_pvp/build.py build/title_pvp_animation_attack --animation-attack-probe BATTLE_ABILITY_AROUND_BREAK
pwsh -File .\start_pvp.ps1 -Pak build/title_pvp_animation_attack/TitlePvP_P.pak `
  -Match docs/test-fixtures/demo-host-actions.json -AllSkills
```

`--animation-research` 生成 `animation_catalog.json`，保存原版命令对应的攻击参数、FlipbookId、序列变体、投射物和命中特效。主机日志标记序列入口、返回、原版命中/未命中集合及房间确认。客机日志记录读回修订和表现事件。使用 `--animation-attack-probe` 时，客机只对指定技能尝试一次原版动作，要求施术者仍处于当前回合、已读回修订最多领先动作一个修订，且客机原生演员所在格与快照一致。

大厅首轮由主机瑟雷诺亚对客机罗兰施放回旋斩。检查客机是否显示瑟雷诺亚的回旋斩动作、能否恢复待机、现有音效与命中特效是否重复，以及罗兰下一回合能否行动。比对双方 HP、TP、格位、状态、行动条和交接。客机日志 `attack_clip_start`、`attack_clip_returned` 证明调用路径经过，动作是否实际渲染以画面为准。

施术者动作通过后，可追加 `--animation-hit-probe`。它只在前后快照显示存活目标原地扣血时尝试一次受击姿势。用 `--animation-hit-delay-ms 1067` 复查回旋斩的原版挥击到受击时间差。客机分别读回施术者的 `AnimationGopId` 和目标的 `AnimationType`。延迟动作由客机观察循环检查，已改变格位、HP 或超出适用修订的目标会跳过。

## 原版接口与证据

| 阶段 | 证据与当前研究状态 |
| --- | --- |
| 起手和挥击／施法 | `AttackParam.FlipbookId` 对应 `AnimationAssetTable` 和原版 `NeweraAnimationData`。`SetActorAnimationAttack(actorName, flipbookId, playType, frame)` 显式查资源，区别于旧崩溃堆栈里的当前攻击对象取值路径。隔离探针使用 `EFlipbookPlayTypeAutoResetIdle`。部分原版动画资产自带声效和特效。复制技能还需检查玩家角色是否支持该资源引用的帧组。 |
| 投射物和落点 | `ProjectileAssetId` 经 `ActorAssetTable` 指向原版蓝图。投网的 MovieScene 包含起手、装弹、发射、落点特效和到达后跳转。源资产时间不等同于含跳转的实机播放时间。已定位独立 Lua 注册 `LaunchProjectile`（包装器 RVA `EEA910`）。`SpawnEffectMapGridCoord(effectId, x, y, height, rotation, scale)`（`F1DE20`）已有离线调用。投射物到达回调、布尔与偏移参数，以及客机空格特效待隔离验证。 |
| 命中与受击 | 主机捕获原版命中和未命中集合。原版 `LS_SubE_Hit` 等子序列绑定 `EventApplyDamage`，因此只提取独立表现阶段。原版精灵表存在受击帧组，客机受击播放接口和时序待验。 |
| 倒地 | 客机读回 0 HP 时销毁权威演员，原版死亡流程还会更新计数。要保留倒地画面，必须让占位释放和短时显示独立，并核对演出完成后的演员清理。部分角色有 `Facedown` 帧组，但 `Death` 资源并不通用。 |

静态结论对应原版 Win64 EXE SHA-256 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`。当前证据为原版资源解析、构建检查和 Lua 桩。完整动作链与新接口的安全性以双端实机结果为准。

## 技能名、明暗和主粒子

`--animation-research` 额外导出原版 MovieScene 的浮点、字符串和字节属性轨。`property_tracks` 保存实际绑定路径、分段关键帧和已序列化的离散默认值。时标来自各自序列。浮点结果只保存关键帧值，原版切线、缓动和子序列跳转仍需单独处理。

| 阶段 | 原版证据 |
| --- | --- |
| 技能名 | `LS_SubE_Staging_Start` 在 tick 0 触发 `EventOpenUIAbilityName`。该事件体依赖原版活动攻击上下文。Lua `SetCharacterAbilityName("", 1, skillGopId, 0, "", true)` 从技能表写本地化名称，随后 `OpenMenu(17, actorName, duration)` 进入原版事件使用的同一 UI helper。探针使用一秒作为测试时长。 |
| 全屏明暗 | 共用 `Staging_Start` 和 `Staging_End` 分别将 `PostProcessVolume.Settings.WeightedBlendables.Array[6].Weight` 的关键帧写为 0 和 1，并调用 `InterpSkyLight.BeginInterp` 和 `EndInterp`。同一段还有单位可见性事件。客机接口需要独立控制后处理和天空光，并验证提前交接、取消或断开时恢复。 |
| 火魔法粒子 | 原版序列 29 的 `effectNameStr` 在 tick 52 800 为 `Magic_Fire001`，同帧触发 `EventEffect`，原版 `targetType=1` 表示 `DEFENDER`。`EffectAssetTable` 指向 `P_EFF_Fire_Magic000`。原版局部闪光另走点光源的 `Intensity` 与 `AttenuationRadius`。 |

原版 EXE 的 `EventOpenUIAbilityName` 实现为 RVA `FAE680`。它与 Lua `OpenMenu` 共用 UI helper `10D0C40`。天空光实现为 RVA `FA8560` 和 `FAA920`，分别接收当前场景中的 `AInterpSkyLight` 对象，负责渐变的开始和结束。Lua 的 `EnablePostProcess` 和 `DisablePostProcess` 控制整个后处理体积，适用范围更广。

火魔法以 24 000 tick/s 运行。主轨约 0.52 秒切换施术动作，2.20 秒触发主粒子，2.47 秒进入命中子序列。命中子序列的 `EventApplyDamage` 约在主轨 2.72 秒触发。客机探针只调用现有 `SpawnEffect`，在房间已经确认的命中格仍有存活目标时从脚位播放原版资源。该探针用于验证资源可单独播放，原版间隔、偏移和局部闪光仍待接入。

```powershell
py -X utf8 mods/title_pvp/build.py build/title_pvp_staging_probe --skill-probe `
  --animation-name-probe BATTLE_ABILITY_FIRE_MAGIC `
  --animation-effect-probe BATTLE_ATTACKPARAM_ABILITY_FIRE_MAGIC 29
```

`--animation-effect-probe` 核对攻击参数的主序列、同帧粒子和防守者属性，以及 `EffectAssetTable` 的对应行。`--animation-name-probe` 核对原版技能名和攻击参数，仅在客机仍跟随施术者的回合、演员位置对齐时尝试打开横幅。

粒子探针 `title_pvp_staging_effect_probe/run-20261204-055641-{host,guest}.log` 中，主机回报火魔法序列 29。客机在 rev 11 对 9:11 的防守者调用 `SpawnEffect`，日志为 `ok=true returned=nil`。防守者 HP 从 480 降至 279，客机在 rev 17 对齐下一行动者及行动条。日志证实独立调用和后续交接，画面可见性仍待观察。

组合探针 `title_pvp_staging_probe/run-20261204-055944-{host,guest}.log` 在 rev 11 读取 `IsOpen(17)` 为真，并再次记录火魔法粒子的独立调用。主机结果仍为防守者 HP 480 → 279，施术者 TP 2 → 0，客机在 rev 17 对齐 CT 和队列。技能名横幅与粒子的实际画面仍待观察。构建检查覆盖 396 个主序列、404 个序列资产和 3 198 条浮点、字符串及字节属性轨。

## 大厅首轮观察

`title_pvp_animation_attack_ar_b1` 中，回旋斩结算为 rev 10。客机在 rev 11 读回罗兰 HP 473 → 343，播放命中特效与音效，随后在 rev 12 与主机对齐行动条并发动普攻回击。首版探针只接收同一修订，因而跳过了角色动作。修版覆盖结算与相邻交接快照合并到达的情况，继续以实际播放为验收条件。

`title_pvp_animation_attack_ar_b2` 的双端大厅复测中，客机在 rev 11 读回 rev 10 的回旋斩，调用 `SetActorAnimationAttack` 播放 `ABL_AROUND_BREAK`，用户确认看到了挥击。罗兰 HP 从 473 降至 343，rev 12 的客机行动条与主机一致，罗兰随后成功普攻。实机证据覆盖这条独立角色动作和后续交接。起手、命中和受击的分段时序仍待验证。

回旋斩原版主轨与命中子轨的时基均为 24 000 tick/s。主轨在 tick 12 000 切换施术者动作。命中子轨从主轨 tick 36 400 开始，在主轨 tick 37 600 触发受击与命中提示，在 tick 42 400 调用原版扣血事件。完整表现链可以据此将挥击和受击分开，战斗数值继续来自主机结算快照。

`title_pvp_animation_hit_ar_b1` 的双端日志确认客机回读到 `ABL_AROUND_BREAK`，存活目标的 `Damage=11` 调用返回成功。客机在 rev 12 与主机对齐行动条，继续待机和攻击。用户未观察到明显受击。第二版将该探针与挥击分开并记录实际类型。

`title_pvp_animation_hit_ar_b2` 中，客机在回旋斩挥击后 1 097 ms 读回罗兰的受击类型 11。用户确认看到了受击。罗兰 HP 473 → 343，客机行动条在 rev 12 对齐，罗兰随后成功普攻。首轮证据覆盖这条挥击到受击的链路，抛射与倒地仍有独立验收项。

研究目录的 `sequences` 按原版 `SequenceBattleCameraManager.levelSequences` 的索引顺序导出。当前原版 PAK 的 396 个软引用均有效，主机日志的 index 190 对应 `LS_Ability_AroundBreak`。后续可以按运行时所选的实际序列提取阶段，避免按技能名猜资源路径。

## 抛射回放与双端证据

默认构建按原版攻击参数中的 `ProjectileAssetId` 和实际序列中的单次 `EventLaunchProjectile` 选择共用回放，包含普通弓、可复制技能与远投道具。就近用药按原版所选序列保留即时提示。缺少明确单次发射与资源组合的技能继续走统一即时表现，例如搜索箭、由其他原版表现资源驱动的箭雨，以及仍走回合交接的蓄力释放。完整多段、蓄力释放及原版弹道时序列入 [#13](https://github.com/hsyoungtic/TSMod-PvP/issues/13)。

- `title_pvp_animation_projectile_net_b1` 中，两次投网均由主机序列 147 确认命中，目标 HP 保持 498，延斯消耗 1 TP。第二次客机回读推进前 CT，并继续按主机队列交接。用户未看到网。
- `title_pvp_animation_projectile_net_readback` 将飞行时间延长至 1.25 秒。有效世界起点为 `912,912,180`，目标为 `912,1200,180`。演员位置接口仍返回零向量，用户再次确认网不可见，冰魔法和后续行动继续完成。
- `title_pvp_animation_projectile_control` 对同一路径叠加原版过场石块。客机断点记录网和石块各自返回非空演员，并进入原版飞行入口 `C64ED0`。用户只看到石块。两者的 Lua 演员位置读回均为零，因此该读回不能证明投射物是否实际生成。网使用 `BattleArrowParametricMovement` 和粒子资源，过场石块使用 `SimpleArrowMovement` 和静态网格。过场入口传入九个浮点值，而战斗组件候选初始化入口 `C69B60` 检查十一项。原版战斗参数与可见性仍需验证。

隔离诊断可用 `--animation-projectile-probe` 打开坐标采样，再用 `--animation-projectile-control` 加入一次石块对照。主线仅使用实际技能资源，飞行时长和高度仍采用估算。
