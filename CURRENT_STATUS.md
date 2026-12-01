# 当前状态 · 2026-12-01

## 接手入口

项目在上游 TSMod 上实现《三角战略》的标题菜单 PvP。当前开发入口是 `mods/title_pvp`：主机原版结算，客机使用原版 UI 选择、接收权威快照并只读观察。排期与验收以 GitHub Issues 为准。

1. 查 [架构与协议](docs/architecture.md)，理解房间、桥接和原版调度。
2. 查 [原生接口、RVA 和排除路线](docs/native-research.md)，从已定位入口继续。
3. 查 [机制矩阵](docs/coverage.md) 和 [逐单位技能 CSV](docs/skill-coverage.csv)，按证据等级确定范围。
4. 按 [构建与测试](docs/testing.md) 复现。同一命令行下同时保留两个旧桥接进程会竞争 IPC 文件。
5. 查 [工作区清单](docs/worktree.md)，了解本地主线收录范围及需从安装游戏重建的内容。
6. 查 [更新日志](docs/CHANGELOG.md)，了解基线版本变化。

## 当前状态

<!-- skill-coverage:begin -->
技能目录共 203 条，已开放 183 条，其中 42 条有实机证据、141 条通过自动回归、0 条已有代码，另有 20 条关闭。
<!-- skill-coverage:end -->

- 已打通：固定大厅双端开局与 Ready、主机原版结算、普攻与技能、位移和交换、火冰地形反应与融雪清雪、毒/黑暗/睡眠/活化等状态、Bulwark/Raging Beast/Haste 等增益、库存道具、过量疗法、蓄力实验路径。
- 尚未闭环：固定大厅端到端实机胜负、主机回合边界新版实机、蓄力与延迟释放实机、第二朝向与 Springboard/陷阱、CT 集气值同步、跨 Steam 真机对战、客机完整演出。
- 行动顺序由主机原版引擎决定。v5 双端实测确认客机行动时可见原版行动条，跨阵营同分的六个位置与主机一致。`title_pvp_native_bar_main_v2` 默认启用行动条。状态加增益组合已通过双端回环实测，客机六次原版队列刷新均匹配主机，加速读回及后续交接正常。跨机器 Steam 实测仍待完成。见 [行动条验证](docs/testing.md#客机原版行动条与普通-ct)。

## 当前验证锚点

- `build/title_pvp_main_publish`：完整交接采用主机原版 TP。乾坤一掷双席回归确认扣 4 TP，之后经过四次自身回合从 1 回到 5。见 [回合 TP 重复回复](docs/testing.md#回合-tp-重复回复)。

- `build/title_pvp_elemental_dispel`：Blazing Chains 与 Glacial Moon 接入地形和增益组合。双席房间模型及 Lua 桩通过，覆盖半径 2 和逐项驱散。见 [火链与冰月](docs/testing.md#blazing-chains-与-glacial-moon)。

- `build/title_pvp_battle_funds_v3`：隔离双端确认客机乾坤一掷扣 7,500，伤害、魅惑、到期与交接一致，剩余 2,500 时无法再次施放。本次实测关闭原版行动条，主线默认开启。见 [双席余额验证](docs/testing.md#双席战斗余额)。

- `build/title_pvp_status_main`：主线包通过 73 条结算与 97 条准入契约。隔离双端确认时间停止之言、庇护和两种有难同当，护卫实机确认分担与交接，成对自然清除另有自动回归。见 [护卫验证](docs/testing.md#有难同当的配对状态)。
- `build/title_pvp_forced_dispatch_v2`：165 条常规技能契约通过，共 21,600 次状态转移。王之盾在大厅双端通过首轮交接、免伤与到期验证。Provoke 与 Heart Stealer 的强制普攻已有双端原版确认对照。见 [王之盾](docs/testing.md#王之盾)。
- 场地对象已通过房间、文件桥及 Lua 读回回归。冰墙的原版创建、格占用、HP 50→25 与移除已有单窗口证据，双端多段墙与完整机关同步仍待实测。见 [场地单位基础接口](docs/architecture.md#场地单位基础接口)。
- 位置同步实机锚点为 `title_pvp_optional_online` 的 Teleport 双端落点与后续交接，以及 `title_pvp_fixed_map` 的 Swap Unit 主机原版结算。

历史构建与逐批实测见 [构建与测试](docs/testing.md) 和 [技能证据](docs/skill-evidence.json)。

## 下一轮实测

排期单源为 GitHub Issues（[#1–#8](https://github.com/hsyoungtic/TSMod-PvP/issues)）。近期三条：

- [#1 双端基线实机通关](https://github.com/hsyoungtic/TSMod-PvP/issues/1)
- [#2 主机回合边界实机](https://github.com/hsyoungtic/TSMod-PvP/issues/2)
- [#3 通用增益与异常状态接口](https://github.com/hsyoungtic/TSMod-PvP/issues/3)

技术优先级、验收标准和进展都在 issue 内，本文件不再重复。最终工作区和证据见 [工作区清单](docs/worktree.md) 与 [测试记录](docs/testing.md)。
