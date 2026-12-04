# 英雄镜像

主线原有镜像入口用 `SpawnUnit` 和不同的地图单位名生成同英雄。这个实验把其中一名瑟雷诺亚换成正常的队伍成员，作为另一名瑟雷诺亚的对照。镜像仍使用原版角色主 ID，并从 `GOP_Battle_UnitParam` 额外追加的一行读取最高职业和最终武器。构建读取原版晋升链生成覆盖字段，原有 230 行经过逐行校验。

构建使用 `python mods/title_pvp/build.py build/title_pvp_hero_mirror_combat --hero-mirror-probe --skill-probe`，存档为输出目录中的 `demo-hero-mirror.json`。双端探针使用 `run_steam_probe.py`，桥参数为 `--bridge-flag=--turn-preview --bridge-flag=--native-turn-bar`。双方进入标题菜单的「自定义对战」后，探针会自动 Ready。武器奥义用主机计划 `1-1 BATTLE_ABILITY_SEL_FLAG 1-2` 和客机计划 `2-1 BATTLE_ABILITY_SEL_FLAG 2-2`。

第一场 1v1 的两端均显示原版单位 `UNIT_MASTER_CH_P001` 与镜像 `PVP2_A` 占不同格，原版阵营从各自视角正确反转。双方初始为 521 HP、3 TP，均能读取最高职业技能 `BATTLE_ABILITY_COVER_P001`。只写镜像的 HP 和 TP 后，对照单位读数不变，镜像数值随后恢复。实机日志为 `build/_historical_evidence/title_pvp_hero_mirror/run-20261204-204055-{host,guest}.log`。

第二场 2v2 在主机原版确认两次 `BATTLE_ABILITY_SEL_FLAG`，主机对照单位在修订 28 施放，客机镜像在修订 33 经主机重放施放。两次回报均为施术者 TP 4→0、己方剑兵 TP 3→4、另一队 TP 保持原值。客机分别在修订 29、34 播放双方动作，主机继续交接至修订 36。日志为 `build/_historical_evidence/title_pvp_hero_mirror_combat/run-20261204-204304-{host,guest,bridge}.log`。两场均为本地双端实机，范围限瑟雷诺亚；其他英雄、职业被动触发和异常状态槽独立性尚待验证。

正式主线现已采用同一方案：构建为每个英雄追加 `BATTLE_UNITPARAM_PVP_MIRROR_<template>` 行，写入最高职业和最终武器；双方使用同一英雄时，两份都按独立地图单位名和该参数生成。此前主线用基础参数生成的镜像实例停在未晋升属性（如瑟雷诺亚 391/521 HP），导致属性同步一直未对齐、双方无法操作。
