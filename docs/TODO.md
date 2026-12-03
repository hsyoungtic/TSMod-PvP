# PvP 待办

排期以 GitHub Issues 为单源：[开放 issue](https://github.com/hsyoungtic/TSMod-PvP/issues)。本文件只保留索引，不再记录验收细节；验收标准、进展和证据链接都在 issue 内。issue 关闭后在这里勾选并注明构建目录。

## P0 双端基线

- [ ] [#1 双端基线实机通关](https://github.com/hsyoungtic/TSMod-PvP/issues/1) — Ready→提交观察→交换→动后攻击→胜负→返回标题
- [ ] [#2 主机回合边界实机](https://github.com/hsyoungtic/TSMod-PvP/issues/2) — 连续插入、跳过、行动前阵亡

## P1 机制补齐

- [ ] [#3 通用增益与异常状态接口](https://github.com/hsyoungtic/TSMod-PvP/issues/3) — 标识、时长、来源、层数、去重
- [ ] [#4 蓄力/延迟释放专项](https://github.com/hsyoungtic/TSMod-PvP/issues/4) — Heavy Smash、PENETRATE_ARROW_II
- [ ] [#5 第二朝向与 Springboard/陷阱地图对象](https://github.com/hsyoungtic/TSMod-PvP/issues/5)
- [ ] [#6 特殊移动与路径反应实机证据](https://github.com/hsyoungtic/TSMod-PvP/issues/6)

## P2 扩展与联调

- [ ] [#7 关闭技能分批接入](https://github.com/hsyoungtic/TSMod-PvP/issues/7)
- [ ] [#8 跨 Steam 双机真实对战与客机演出](https://github.com/hsyoungtic/TSMod-PvP/issues/8)
- [ ] [#13 客机战斗投射物可见性与原版时序](https://github.com/hsyoungtic/TSMod-PvP/issues/13)

每批完成后更新 [技能证据](skill-evidence.json) 并重新生成覆盖表。关闭 issue 的流程见 [AGENTS.md](../AGENTS.md) 的「协作与 Issue」，构建、阵容、参数与日志归档规则见 [构建与测试](testing.md)。
