# 构建与验证

1.0 的固定构建目录、全技能启动命令和验收范围见[实战引擎 1.0](pvp-engine-1.0.md)。

在仓库根运行。需要 Windows x64、Python 3.11+、PowerShell 7、Lua 5.1 工具和 repak。原版 PAK 路径可通过 `TS_PAKS_DIR` 或 `tools/local_paths.json` 设置。安装依赖与原版 Lua 提取步骤见[环境和原版资源](experiments/harness-baselines.md#环境和原版资源)。

## 构建

```powershell
$build = 'build/title_pvp_next'
py mods/title_pvp/build.py $build
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
py -B -X utf8 mods/title_pvp/tests/verify_skill_contract.py $build
```

每次使用新的输出目录。构建先验证两份 `GOP_Text_Common`，再核对 PAK 路径和 SHA-256，成功后清理 `stage`。手动检查暂存时用 `--keep-stage` 构建，再运行 `py tools/verify_stage.py $build`。`--effects-probe` 用于离线诊断。

同步地图来自战斗关卡引用的原版 WhiteBox。构建遇到网格引用不符、格子无法解析、坐标重复或桥接范围外的坐标时会报错。主机权威房间与 Lua 使用全格表，布阵和旧模拟各自沿用现有地形筛选。运行 `py mods/title_pvp/tests/verify_map_export.py $build` 可对照原版逐格核对房间导出的高度与 Lua 的取样坐标，并验证盐湖此前遗漏格的回报可以读入。

## Steam 跨机全技能

构建目录内的 `SteamHost.cmd`、`SteamGuest.cmd` 和 `SteamLobby.cmd` 可以双击启动。最后一个会询问房间号。本地 1V1 用 `本地测试.cmd`：双击后启动主机、客机两个隔离窗口和文件桥，并打开选档页，不需要 Steam 房间。把构建目录放在 TSMod 安装目录内，脚本会使用同目录的 PAK，并自动查找 PowerShell 7。

三个 Steam 入口默认启用失焦保活。焦点辅助随房间桥启动和退出，并只匹配本机所选席位的隔离 EXE。跨机复测时可切换到另一个程序，比较切出期间两端的对局修订和回合交接。

使用 GitHub 发布 ZIP 时，将解压得到的 `TSMod-PvP` 目录放在 Steam 打开的《三角战略》安装目录内。ZIP 自带运行时脚本，双方应使用同一份 ZIP。运行需要 64 位 Python 3.11+、PowerShell 7 和 `keystone-engine`，本机验证版本为 `0.9.2`。首次启动若遇到原版 PAK 符号链接权限错误，开启 Windows 开发者模式或以管理员身份运行。

两台电脑登录不同的 Steam 好友账号，并选择同一份新构建。先在客机运行 `start_pvp.ps1 -SteamGuest -Pak <PAK>`，待终端显示等待邀请，再在主机运行 `start_pvp.ps1 -SteamHost -Pak <PAK>`。房主在浏览器确认存档，随后桥创建 Steam 房间。如果浏览器未自动打开，复制终端打印的 `PvP host page` 地址。主机可追加 `-Match <对局 JSON>` 直接使用一份存档，或用 `-MatchDirectory <目录>` 增加列表项。

建房后，在主机页面选择好友并点击「邀请好友」，客机在 Steam 聊天中接受。页面状态反馈 Steam 是否接受发送请求。也可以复制房间号给客机，用 `start_pvp.ps1 -SteamLobby <房间 ID> -Pak <PAK>` 直连。客机看到 `Game profile ready` 后进入「自定义对战」，加载主机所选存档并与主机各点 Ready。双账号邀请送达和加入待实机验证。

自动回归命令为 `py -X utf8 mods/title_pvp/tests/verify_steam_all_skills.py $build` 和 `py mods/title_pvp/tests/verify_field_bridge_section.py`。前者验证打包桥的邀请接受回调、同构建检查和 Ready，后者验证原版隔离 EXE 的主客桥及 Windows 映射。Steam 客户端已实测初始化回调与建房。跨机验收需要记录好友邀请的实际投递、加载、Ready、双方各一次技能结算与行动者交接，并比对两端的 `TSMod_TitlePvP.log`。

盐湖移动回归用客机琥珀从 `21:18` 移到 `17:18` 后待机，再用翠西从 `19:19` 移到 `16:19` 并向 `14:16` 使用钩索。两格均不在旧房间地图表，房间模拟已接受主机到达回报。月之跃回归用主机蜜萝落地后尝试重复施放，再选择待机，核对方向选择器仍在蜜萝格。房间及 Lua 桩已覆盖指令次数、落点交接、光标重新定位和活动单位变化，双端画面待复测。

## 双端本地回环

先启动 Steam，关闭正式游戏和上一轮隔离窗口，确认上一轮文件桥已退出。显式指定同一构建的 PAK 和本次阵容。

```powershell
pwsh -File .\start_pvp.ps1 -Pak "$build/TitlePvP_P.pak" -Match "$build/demo-teleport.json"
```

省略 `-Match` 时，房主在浏览器滚动列表中选择地图和存档。可按名称、地图或角色搜索，在右侧查看双方阵容后确认。列表包含构建自带存档，支持通过 `-MatchDirectory <目录>` 加入自定义对局 JSON。每项保留地图、阵容、部署格和朝向，同一地图可以有多项。追加 `-ChooseMatch` 会把显式指定的存档作为列表首项。客机进入「自定义对战」时直接读取主机确认的存档。先进入游戏菜单时可以选「重新检查」。两端加载后各点 Ready。

浏览器布阵器可以逐个出战位选择职业和等级。对局 JSON 的单位条目也可以填写这两个可选字段。

```json
{"unit": "p001", "cell": "9:15", "facing": "north", "job_rank": "base", "level": 12}
```

等级范围为 1–50。英雄职业档位为 `base`、`middle`、`high`，普通兵种使用 `base`。同一英雄两边可独立配置。省略字段时沿用构建默认值。在线开局由主机原版回报初始 HP，客机在收到首份行动快照后对齐。测试支持的范围包括 81 种大厅人数搭配、同英雄不同职业等级的 Lua 部署和房间模拟、Steam 加入流程的自动回归。自定义职业等级的真实游戏表现待双端实机验证。

文件桥在当前终端运行，`Ctrl+C` 结束桥和焦点辅助。`-NoBridge` 仅启动两个游戏窗口。省略 `-Pak` 时优先使用最新的默认启用原版行动条的兼容包，其次查 `title_pvp_ready_handoff`，最后取最新的可用标题 PvP 包。

`py -X utf8 mods/title_pvp/tests/verify_title_match_picker.py $build` 验证页面请求、选档锁定、无效存档、邀请操作门控和 Steam 配置传输。主客标题加载、相同关卡及不等人数阵容使用 Lua 桩和房间模拟验证。

常规兼容包默认启用原版行动条和冰墙。按需使用 `-NoNativeTurnBar` 或 `-NoIceWalls`。使用新构建运行 `start_pvp.ps1 -AllSkills` 可在同一场本地双端启用状态、增减益、地形、全部场地对象、梅迪娜库存和溢出治疗。可用 `-FieldBridges -StatusBridge -BuffRead` 单独启用场地与两套效果桥，或用 `-SkillBridge -StatusBridge` 启用地形与两套效果桥。专项阵容见[实验索引](experiments/README.md)。跨机器 Steam 的独立启动及通信探针见[早期双端启动与 Steam 对照](experiments/harness-baselines.md#早期双端启动与-steam-对照)。

使用 `run_steam_probe.py --manual-enter` 时，探针启动同一份 `focus_keepalive.ps1`，随后由操作者从两端标题进入「自定义对战」，脚本自动 Ready。计划参数示例为 `--guest-cast '2-1 basic turret'`，探针会自动为计划文件中的每行加上 `cast`。

两段选格可在目标后追加第二落点，例如 `--host-cast '1-1 BATTLE_ABILITY_HORSE_TACKLE 1-2 10:13'`。大厅的弹射与旋风阵容为 `demo-special-hall.json`，草地图的烈火燎原阵容为 `demo-special-fire.json`，均在 `docs/test-fixtures/`。

祈雨仪式由常规构建的 `-AllSkills` 开启。复跑隔离探针时使用 `--grass-arena --skill-probe` 构建和 `demo-rain.json` 阵容。双端传入 `--terrain-bridge`，桥接传入 `--effects-test --terrain-bridge --rain-sync`。主机计划为 `1-1 BATTLE_ABILITY_FIRE_MAGIC 2-2`，客机计划为 `2-1 BATTLE_ABILITY_PRAY_RAINY 2-1`。探针等火格出现后请求祈雨。双端实机验证了客机扣 1 TP、熄灭 6:6、天气变为暴雨且 91 个积水格一致。天气到期恢复晴天，双端仍保留 91 个积水格。房间模拟覆盖原子提交和异常回报拒绝，Lua 桩覆盖天气和积水读回后才开放输入。

空间回溯、世界回溯与暴风仪式使用常规构建和 `start_pvp.ps1 -AllSkills`。回溯需全员存活且当前无待释放的蓄力。复跑自动操作时，构建只需附加 `--skill-probe`。使用 `demo-rewind.json`，双端启用异常状态、增减益和原版行动条。主机计划依次为 `1-1 move 9:11`、`1-1 BATTLE_ABILITY_TIME_REWIND 2-1`、`1-1 BATTLE_ABILITY_DEJAVU 1-1`，客机计划依次为 `2-1 move 10:10`、`2-1 BATTLE_ABILITY_CYCLONE_RITUAL 1-1`。双端日志已验证目标回到历史格以及全场技能恢复其他单位的 TP。

用 `demo-rewind-effects.json` 补测伤害和中毒回溯。客机安娜投毒后主机使用 `1-1 BATTLE_ABILITY_TIME_REWIND poisoned-1-2`，探针等待剑兵中毒才施放。双端日志已确认 HP 恢复至 522、客机中毒回读为 0。用 `demo-rewind-buff.json` 反向核对客机发起的技能，`buffed-1-2` 会等到主机剑兵有增益才送出请求。

世界回溯的边界测试使用大厅隔离包，临时放开房间的阵亡和蓄力准入。安娜击败剑兵后，原版世界回溯结算完成，剑兵仍为 0 HP。陨落的太阳待释放时回溯，原版蓄力标志和房间登记均保留。已释放后回到蓄力中的历史时点，伤害和 TP 得以回溯，蓄力标志与登记仍为空。三场均有客机回放读回。待释放一场采样到回溯回放，后续释放仍待补验。测试参数、构建哈希及日志见[技能证据](skill-evidence.json)。

暴风自动操作用 `--bridge-flag=--wind-sync`。大厅隔离双端中，客机施放后主机扣 1 TP，客机原版读回风力 2。主机原版状态到期后，客机读回室内风力 3。同局客机发起空间回溯，剑兵的力量与魔攻增益均从 2 回合读回为 0。常规构建的组合回归覆盖风力、单位状态、增减益和场地快照同批提交，以及客机风力读回失败时的输入门控。

蓄力中断测试可用 `--guest-cast '2-1 BATTLE_ABILITY_STARDUST charged-1-1'`。探针进入射程后等待目标登记蓄力，再由客机下令。用 `--until-guest 'charge mirrored C 1-1'` 以客机读回中断作为结束条件。

双重道具使用 `-AllSkills` 和 `demo-double-item.json`。大厅隔离探针在主机梅迪娜达到 3 TP 后连续选择两次力量香料。客机读回库存 2→1→0，主机 TP 3→0→0。房间回归覆盖双方发起、TP 不足、限制跳过第二件和取消后保留首件。当前战斗库存支持回复药、力量香料、速度香料。自动探针绕过手动命令菜单。

其人之道使用 `demo-mimic.json`。主机修艾特先施放黑暗之箭，客机碧可蕾塔复制后对修艾特使用，双端读回 90 点伤害和三回合黑暗。使用翠西替换修艾特、改用百发百中，隔离双端复验记录到翠西 HP 487→396、碧可蕾塔 TP 5→4。首次探针只在客机提交后打印成功，严格复验以同一动作的主机结算和客机 HP 读回为准。对应日志在 `build/title_pvp_mimic_sequence/run-20261202-225531-*.log`。

重击在新版隔离大厅中由特拉维斯原版登记，随后由客机碧可蕾塔复制。主机在 rev 65 同步碧可蕾塔的蓄力登记，rev 76 回报自然释放。双方均读回特拉维斯 HP 535→425。复制重击遭异常中断已过房间回归。双端日志见 `build/title_pvp_mimic_oriented/run-20261202-230548-*.log`。

房间测试遍历 158 条原版复制许可。对现有阵容之外的 138 条注入主机历史验证候选，再用其中一条验证登记回报和客机快照。测试还覆盖复制失败、成功登记后只施放一次、原持有人装备减免不随技能复制，以及重击登记后分别释放和中断。测试命令为 `python mods/title_pvp/tests/verify_host_actions.py <构建目录>`。

## 动画研究

使用独立构建选项 `--animation-research` 采样原版序列。指定 `--animation-attack-probe <技能 ID>` 可在隔离客机尝试一次对应的施术者动作。实验步骤、日志字段及逐阶段验收见[动画研究](experiments/animation.md)。

## 日志与验收

- 两端 `TSMod_TitlePvP.log` 位于 `build/pvp_lab` 下对应 `title-pvp`、`title-pvp-peer` 的 `runtime/TRIANGLE_STRATEGY/Binaries/Win64`。房间拒绝先查桥终端，再对照原版确认、结算、客机读回与交接。可运行 `py mods/tavern_pvp/lab/lab.py status title-pvp`，客机附加 `--peer`。
- 新原版接口先用最小阵容做隔离双端验证。复用已验证接口的技能先跑专项自动回归，再按机制和兼容参数合批。单独核对移动和攻击预测的选择、取消、空格跳过和换人。
- 实测先归档日志，再在[技能证据](skill-evidence.json)登记构建哈希、阵容、参数、日志及逐招证据。被已验证主线替代的批次可记 `superseded_by`。旧包或隔离档清理前，核对批次引用并保留独有日志、存档和哈希。原版大 PAK 在隔离目录中使用硬链接，切勿直接写入。
- 本机已清理的历史构建可在 `build/_historical_evidence/<原构建目录>/` 查找日志和阵容，原 PAK 的 SHA-256 见同一归档目录下的 `SHA256SUMS.txt`。
