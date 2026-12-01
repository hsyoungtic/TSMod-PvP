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
技能目录共 203 条，已开放 169 条，其中 34 条有实机证据、135 条通过自动回归、0 条已有代码，另有 34 条关闭。
<!-- skill-coverage:end -->

- 已打通：固定大厅双端开局与 Ready、主机原版结算、普攻与技能、位移和交换、火冰地形反应与融雪清雪、毒/黑暗/睡眠/活化等状态、Bulwark/Raging Beast/Haste 等增益、库存道具、过量疗法、蓄力实验路径。
- 尚未闭环：固定大厅端到端实机胜负、主机回合边界新版实机、蓄力与延迟释放实机、第二朝向与 Springboard/陷阱、CT 集气值同步、跨 Steam 真机对战、客机完整演出。
- 行动顺序始终由主机原版引擎决定。客机行动条镜像实验已撤掉，后续只考虑同步单位集气值，需先实现并验证安全的 CT 读取。

## 当前验证锚点

- `build/title_pvp_forced_dispatch_v2`：165 条常规技能契约通过，共 21,600 次状态转移。王之盾在大厅双端通过首轮交接、免伤与到期验证。Provoke 与 Heart Stealer 的强制普攻已有双端原版确认对照。见 [王之盾](docs/testing.md#王之盾)。
- 冰墙通过大厅双端隔离验证。主机创建三段冰墙，两席剑兵分别击破墙段，两端读回移除、在旧址落脚并继续交接。见 [冰墙](docs/testing.md#冰墙)。
- 钢铁陷阱与弹簧陷阱的登记和激活、两类云梯端点与同型替换、炮塔射击与连续两次替换、诱饵独立生成及换位均有单窗口隔离证据。四类共七招仍关闭，待接入主机权威回报和客机同步。见 [四类场地技能实测](docs/testing.md#钢铁陷阱弹簧陷阱云梯炮塔和诱饵)。
- 位置同步实机锚点为 `title_pvp_optional_online` 的 Teleport 双端落点与后续交接，以及 `title_pvp_fixed_map` 的 Swap Unit 主机原版结算。

历史构建与逐批实测见 [构建与测试](docs/testing.md) 和 [技能证据](docs/skill-evidence.json)。

## 下一轮实测

排期单源为 GitHub Issues（[#1–#8](https://github.com/hsyoungtic/TSMod-PvP/issues)）。近期三条：

- [#1 双端基线实机通关](https://github.com/hsyoungtic/TSMod-PvP/issues/1)
- [#2 主机回合边界实机](https://github.com/hsyoungtic/TSMod-PvP/issues/2)
- [#3 通用增益与异常状态接口](https://github.com/hsyoungtic/TSMod-PvP/issues/3)

技术优先级、验收标准和进展都在 issue 内，本文件不再重复。最终工作区和证据见 [工作区清单](docs/worktree.md) 与 [测试记录](docs/testing.md)。
