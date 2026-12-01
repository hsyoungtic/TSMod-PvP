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
技能目录共 203 条，已开放 161 条，其中 30 条有实机证据、131 条通过自动回归、0 条已有代码，另有 42 条关闭。
<!-- skill-coverage:end -->

- 已打通：固定大厅双端开局与 Ready、主机原版结算、普攻与技能、位移和交换、火冰地形反应与融雪清雪、毒/黑暗/睡眠/活化等状态、Bulwark/Raging Beast/Haste 等增益、库存道具、过量疗法、蓄力实验路径。
- 尚未闭环：固定大厅端到端实机胜负、主机回合边界新版实机、蓄力与延迟释放实机、第二朝向与 Springboard/陷阱、CT 集气值同步、跨 Steam 真机对战、客机完整演出。
- 行动顺序始终由主机原版引擎决定。客机行动条镜像实验已撤掉，后续只考虑同步单位集气值，需先实现并验证安全的 CT 读取。

## 当前验证锚点

- `build/title_pvp_main_baseline`：对应本地主线源码，通过构建、暂存校验、技能契约、主机结算、固定地图文件桥、可选技能和 Lua 观战回归。
- `build/title_pvp_pending_observe`：最新已部署隔离包，等待/观察流程已自动化，双窗口启动过，实机功能待复核。
- `build/title_pvp_handoff_audit`：由当前源重新打包并通过检查，未部署。
- 实机锚点：`title_pvp_optional_online` 的 Teleport 双端落点与后续交接，`title_pvp_fixed_map` 的 Swap Unit 主机原版结算。

历史构建与逐批实测见 [构建与测试](docs/testing.md) 和 [技能证据](docs/skill-evidence.json)。

## 下一轮实测

排期单源为 GitHub Issues（[#1–#8](https://github.com/hsyoungtic/TSMod-PvP/issues)）。近期三条：

- [#1 双端基线实机通关](https://github.com/hsyoungtic/TSMod-PvP/issues/1)
- [#2 主机回合边界实机](https://github.com/hsyoungtic/TSMod-PvP/issues/2)
- [#3 通用增益与异常状态接口](https://github.com/hsyoungtic/TSMod-PvP/issues/3)

技术优先级、验收标准和进展都在 issue 内，本文件不再重复。最终工作区和证据见 [工作区清单](docs/worktree.md) 与 [测试记录](docs/testing.md)。
