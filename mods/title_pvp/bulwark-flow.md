# Bulwark 调用链

## 正常施法

1. `BATTLE_ABILITY_DEFFENCE_MEASURE` 指向 `BATTLE_ATTACKPARAM_ABILITY_DEFFENCE_MEASURE`。攻击参数指定 `LS_ABILITY_DEFFENCE_MEASURE` 与 `BATTLE_BUFFEFFECTATK_B_DEFFENCE_MEASURE`。后者包含二级物防和魔防增益，两条记录的 `iDurationTurn` 都为 3。
2. `BeginPlaySequenceForBattle` 调用 `PlaySequenceForBattle`，等待原版序列返回，再执行后续动作归整及 `ChangeParamAfterAction`。实机读取到 Bulwark 的序列号 61。序列资源引用 `LS_SubE_Hit_NoDamageReact`，其中包含名为 `EventApplyDamage` 的事件。该事件名来自序列资源。正常施法最终进入哪个原生写入点仍需现场跟踪。
3. `GetStatusEffectCount` 与 `IsStatusEffectTriggered` 访问状态组件的 `+0x180` 子对象。Bulwark 的防御增益走另一支，诊断日志中的状态数量无法用于判断 Bulwark 是否存在。

## 同步与清除

- 原版 Lua 绑定 `AddBuffDebuffToUnit` 对应当前 Windows EXE 的 RVA `0xED40B0`。它按攻击参数分流，`0xDB13F0` 处理增益与减益。另一个分支 `0xDB1C60` 使用 `+0x180` 子对象处理状态。
- 等待端以施法编号去重，只对新施法调用 `AddBuffDebuffToUnit`。行动端记录原版已执行的施法编号，收到同一记录后沿用已执行的结果。房间递减剩余回合时，两端只写日志。
- 到期时，实验版使用 `BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL` 的正面增益清除记录。这条直达绑定只处理攻击参数里的增益或状态记录。当前找到的是正面增益清除入口，适用于这次 Bulwark 联合实验。多种正面增益共存时还需要按具体效果清除。
- 房间按受术者的三个完整回合递减。原版内部实际的递减和到期点，以及本地引擎额外推进回合是否会提前耗尽增益，仍需实机观察。
