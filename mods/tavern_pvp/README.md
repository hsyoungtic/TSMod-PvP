# 双旗竞技场

Windows Steam 版《三角战略》v1.1.0。把合并后的 `TSMod_P.pak` 放在游戏的 `TRIANGLE_STRATEGY/Content/Paks` 下。包内同时包含基础 TSMod 和原先的酒馆合作模式。

1. 在驻扎所与酒馆店主交谈，在模拟战列表中选「双旗竞技场（双人对战）」。
2. 战斗准备界面保留一个预览部署位。开始战斗后，预览角色由比赛专用阵容替代。
3. 两人各指挥一名剑兵、一名枪兵和一名弓兵。双方等级均为 5，武器等级均为 1。
4. 出现 `PvP: Player N - take control` 时，由该玩家确认并操作。行动顺序由游戏的速度和行动条决定。
5. 对方全队倒下时获胜，同时全灭为平局。模式禁用背包道具、战技秘策及战斗自动存档，比赛不设战役奖励。

竞技场的关卡包及脚本独立于原版练习关，采用新的镜像部署，复用原版大厅的模型与地形网格。两人同屏交接同一套输入。也可以用支持共享输入的串流工具连接同一主机。

## 构建

先按[合作模块说明](../tavern_coop/README.md)构建完整的 TSMod 合作包并保留 `stage` 与 `src`。从仓库根目录运行以下命令，指定一个尚未创建的输出目录。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
py mods/tavern_pvp/build.py build/tavern_coop build/tavern_pvp
py tools/verify_stage.py build/tavern_pvp
```

地图包由构建工具从本机游戏数据派生。输出包需要替换旧的 `TSMod_P.pak`。

[PvP 加载测试台](lab/README.md)可在独立游戏副本里比较关卡加载和 Lua 启动。
