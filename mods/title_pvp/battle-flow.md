# 标题 PvP 战斗界面调用链

本机已解析战斗 Lua、部分原生 Lua 绑定及游戏资源。尚未恢复原生 UI 控件和 C++ 状态机的全部实现。

| 阶段 | 原版入口与职责 | PvP 接入 |
| --- | --- | --- |
| 地图与部署 | ClassBattlePreparation 和 ClassBattleBase 建立单位、队伍与行动条 | arena.lua 按已校验的配置生成固定归属的单位，跳过剧情部署 |
| HUD 与输入 | BattleUI.lua 的 OpenMenuBattleAll、CloseMenuBattleAll 和对话框控制战斗 HUD、指令提示和弹窗 | 复用原版 HUD 和对话框 |
| 行动调度 | BattleBase.lua 的 OnActiveUnit 读取活动单位类型和 AI 类型，分派玩家或 AI 回合 | 共用回合适配器在单位交接时切换友敌关系，固定玩家归属用于胜负 |
| 移动与攻击 | OnActiveUnitPlayer 消费 PeekMessage；OpenBattleCommandMenu 通过 SYS_DoBattleActionPanel 收取指令；原生移动与攻击模式处理光标、目标和序列 | 继续使用原版移动、选目标、技能、伤害和行动条 |
| 暂停 | lambdaWaitCPPFlowManagement 通过 CheckMainMenu 进入 OpenMainMenuMain；原版撤退分支会调用 EndGameBattle(BATTLE_END_WITHDRAWAL, ...)，交给剧情管理 | match.lua 忽略暂停请求，避免窗口失焦或误按菜单键中断对战 |
| 完赛 | CheckBattleEndAndWork 调用胜败逻辑以及 OnPreBattleEnd 和原生战斗结束流程 | match.lua 统一显示胜负、平局或撤退，做战斗清理并明确请求加载 Startup |

标题 PvP 的会话规则与剧情退出分开。挂钩在匹配的标题 PvP 关卡才安装。回合适配器与酒馆原型共用；标题包独立构建，无需安装酒馆包。
