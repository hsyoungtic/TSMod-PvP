# PvP 实验档案

这些记录保留当时的构建名、阵容、回报、失败现象和证据范围。运行新一轮请用[现行构建与验证](../testing.md)，确认单招状态请查[技能证据和批次](../skill-evidence.json)。

| 机制 | 记录 |
| --- | --- |
| [动画研究](animation.md) | 即时技能原版序列、独立动作探针、投射物、受击与倒地 |
| [场地对象与地形](field-terrain.md) | 冰墙、陷阱、云梯、炮塔、诱饵、火冰与融雪 |
| [回合、行动条与移动](turn-movement.md) | 原版 CT、空格待机与朝向、高亮、移动跳跃、传送换位、TP 回复 |
| [技能效果、库存与战斗余额](effects-resources.md) | 异常状态、增减益、护卫、额外行动、物品消耗与双方余额 |
| [隔离运行与回归基线](harness-baselines.md) | 历史构建、Steam 参数、3v2 完整对局、状态契约与离线探针 |
| [英雄镜像](hero-mirror.md) | 克隆战斗参数、原版生成与独立 HP/TP 读回 |

早期原版入口实验见[酒馆实验室](../../mods/tavern_pvp/lab/README.md)。具体实现链见[标题战斗 Lua 调用链](../../mods/title_pvp/host-actions-flow.md)与 [Bulwark 数据和原生分流](../../mods/title_pvp/bulwark-flow.md)。Ghidra、x64dbg 与项目分析脚本的位置见[蓄力接口计划](../charge-skills-plan.md)。
