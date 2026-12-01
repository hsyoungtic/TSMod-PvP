# Steam Windows 原版 EXE 与 PvP 指令入口

文件是 `TRIANGLE_STRATEGY/Binaries/Win64/TRIANGLE_STRATEGY-Win64-Shipping.exe`。SHA-256 为 `20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889`。

这是 x64 PE。静态分析可直接读取约 61 MB 的 .text、导入表、269 个导出以及 Lua 绑定初始化代码。未发现需要先脱壳才能分析这些路径的迹象。调试记录指向 Shipping PDB，本机安装目录没有该文件。以下地址都是该版本的 RVA，使用其他版本时需要重新定位。

| Lua 绑定 | 原生回调 RVA | 用于排查 |
| --- | --- | --- |
| SYS_DoBattleActionPanel | 0xF041C0 | 原生指令面板与输入入口 |
| ChangeBattleUnitMoveMode | 0xED7780 | 切换至移动模式 |
| ChangeBattleUnitAttackMode | 0xED76D0 | 切换至攻击模式 |
| GetCurrentAttackCommand | 0xEE2540 | 读取当前攻击命令 |
| IsInBattleUnitSelectActionTargetMode | 0xEE9E00 | 读取是否处于目标选择模式 |
| ChangeUnitFriendlyType | 0xED7C80 | 切换单位友敌类型 |
| GetTeamId | 0xEE58E0 | 读取队伍 |
| GetAIType | 0xEE05A0 | 读取 AI 类型 |

地址来自绑定表初始化中相邻的名称和函数指针，并已检查回调处可反汇编。它们是原生入口，尚不足以确认敌方操作权的完整条件。下一步从指令面板、攻击模式和目标选择调用链核对当前单位、阵营和输入状态的读取位置，再用隔离副本的 1 对 1 复现对照。

## 原生回合实测

在隔离副本的原版「基础练习」中，用现成的敌方剑兵 SWD1 做了探针。保留原版地图、部署、移动、目标选择和攻击处理器。探针安排 SWD1 优先行动，首次行动时调用 ChangeUnitFriendlyType，并将现有活动单位类型设为 UNIT_PLAYER。

- SWD1 的队伍由 1 改为 0，原生 GetAIType 同时由 1 变为 0。
- SWD1 进入原生玩家指令面板，键盘可移动一格，并能选择原有盾兵 SLD1。
- 普通攻击成功执行，原生伤害回调记录 SLD1 剩余 HP 56。
- 这证明单进程接管原敌方 NPC 的移动、选目标及攻击流程可行。探针没有测试双方交替换阵营、原生双输入或联网。

移动和攻击模式的原生入口均从同一游戏上下文入口获取状态；在已检查的这些入口中未识别到单独的第二名玩家参数。这项局部检查不能断言整个 EXE 中完全不存在其他多人代码。
