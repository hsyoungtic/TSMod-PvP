# 当前状态

实战引擎 1.0 已完成本地双端全技能包构建与回归。版本说明收录启动命令、自定义阵容和已知限制。 [1.0 版本说明](docs/pvp-engine-1.0.md)

标题 PvP 的开发入口为 [mods/title_pvp](mods/title_pvp)。主机执行原版结算，客机使用原版界面输入并读回主机权威状态。

- [构建与双端启动](docs/testing.md) · [架构与协议](docs/architecture.md) · [原版接口与分析](docs/native-research.md)
- [技能覆盖](docs/coverage.md) · [实验记录](docs/experiments/README.md) · [更新日志](docs/CHANGELOG.md) · [待办](docs/TODO.md)

<!-- skill-coverage:begin -->
技能目录共 203 条，计划覆盖 202 条。已覆盖 202 条，其中 62 条有实机证据、139 条通过自动回归、0 条仅完成代码、1 条原版被动已同步。计划内剩余 0 条。
<!-- skill-coverage:end -->

- 固定大厅 3v2 双端实机打至 rev 98，两端分别出现胜负结果。[完整对局](docs/experiments/harness-baselines.md#3v2-大厅完整实机)
- 客机原版行动条默认启用。普通 CT、跨阵营同分顺序、加速读回和后续交接已有本地双端证据。[行动条与 CT](docs/experiments/turn-movement.md#客机原版行动条与普通-ct)
- Steam 协议 23 的标题 PvP 默认启用客机出手动作，映射覆盖 36 个单位的 193 条即时指令。主客机使用同一构建。大厅已验证移动后普攻、火魔法的原版动作调用及后续交接。回旋斩挥击与受击已有画面确认，投网飞行画面待补。[动画研究](docs/experiments/animation.md) · [#13](https://github.com/hsyoungtic/TSMod-PvP/issues/13)
- 常规兼容包默认启用冰墙。双端已验证墙段读回、击破、原址重新可走与到期移除。非致死 HP 更新有单窗口证据，客机主动施放与双端非致死读回待补。[场地验证](docs/experiments/field-terrain.md#场地单位接口验证)
- 本地双端可用 `-FieldBridges` 启用陷阱、云梯、诱饵与炮塔。双端实机覆盖陷阱触发与击退、云梯通行与替换、诱饵换位、炮塔自动射击与击毁。[四类场地接口](docs/experiments/field-terrain.md#陷阱云梯炮塔与诱饵)
- 本地 `-AllSkills` 与 Steam 跨机入口均启用异常状态、增减益、地形、场地对象、库存、溢出治疗及行动条。本地两局混测完成。跨机已验证全技能桥、Steam 建房和好友加入回调处理，好友列表显示、邀请投递与完整对局待双账号验收。 [跨机启动](docs/testing.md#steam-跨机全技能) · [本地混测](docs/experiments/field-terrain.md#混合技能包)
- 四种蓄力技能共享原版登记、释放与中断回报。客机在登记后播放原版蓄力姿势。大厅双端已验证重击的自然释放和麻痹中断。陨落的太阳在大厅和草地验证了主、客席，草地客机还读回了火格。 [蓄力接口与验证](docs/charge-skills-plan.md)
