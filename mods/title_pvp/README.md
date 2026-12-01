# 标题菜单 PvP

测试包面向 Windows Steam 版。用主菜单「自定义对战 / 制作人员」进入，不需要剧情或酒馆存档。

## 启动隔离版和布阵器

从 TSMod 根目录运行以下命令。启动器创建测试副本及独立用户目录。游戏如果正在运行，请先照常退出。

```powershell
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak build/title_pvp_battle_link/TitlePvP_P.pak
py build/title_pvp_battle_link/planner.py
```

1. 在布阵器选地图、玩家、单位和朝向，再点己方颜色的部署格。选中队员后可移动或退款。换地图会保留阵容并清空原有部署格。
2. 双方出战人数相同，每方 1–3 人，初始 5,000 金币。当前英雄和小兵均为 500 金币，默认 50 级，英雄尝试升至最高职业和三级武器，互斥武器节点选择每组第一项，小兵仍沿用原模板。
3. 点「导出对局」。测试版启动后，导出对话框会自动定位到测试副本的可执行文件目录。手动选择时使用 `build/pvp_lab/title-pvp/runtime/TRIANGLE_STRATEGY/Binaries/Win64`。
4. 游戏中选「自定义对战 / 制作人员」→ Play PvP。若部署文件和 Steam 房间同时可用，再选择 Load deployment planner。部署文件已包含地图、阵容和落点。

四张场地是城堡大厅、海港、竞技城街区和沃荷德矿山。部署格由原版地图的地形和高度数据筛选。单位目录有瑟雷诺亚、罗兰、芙蕾德丽卡等 12 名英雄和 6 种小兵。对战目录的默认值保存在 [rules.json](rules.json)。可对单个单位配置 `level`、`weapon_rank`、`price`，以及原版 `master`、`param` 数据表条目，再重新构建。导出附带 `TSMod_TitlePvP.match.json`，其地图和阵容可交给独立的 `match_rules.py` 验证。

## 独立同步战斗原型

该原型使用布阵器的比赛 JSON、地图格和阵容数据。浏览器负责输入与显示，Python 主机负责回合顺序、超时、攻击伤害、技能 TP 与胜负。本地测试使用简化战斗数值，尚未接入游戏内的原版结算。

```powershell
py build/title_pvp_online_release/sync_match.py build/title_pvp_online_release/demo-match.json --private --port 8766
```

在两个独立标签页打开终端打印的本机地址，用终端打印的两个席位邀请码加入并各点「准备」。每席位可刷新原标签页并恢复。等待方保持只读，主机在双方浏览器均无轮询时仍执行倒计时。默认只接受本机连接。联网时可使用 Tailscale Serve 代理本地端口，或用 `--listen`、`--cert`、`--key` 运行 HTTPS 监听。

## 互联网远程共玩

当前通过 Parsec 在互联网上远程共用一份游戏画面和输入。主机运行游戏与 Mod，客机使用 Parsec。战斗、伤害和结算都在主机上的原版引擎执行。

1. 主机在 Windows 的 Parsec 中开启 Hosting，并邀请对方连接。可从布阵器的「远程共玩」打开官方安装与权限说明。使用好友邀请，授权键盘或手柄。想让客机点击布阵格时，再授予鼠标权限。
2. 双方先完成布阵，主机导出并启动比赛。战斗开始后，根据 “PvP: Player 1/2 - take control” 提示交接输入。双方遵守提示，当前游戏接收共享输入。
3. 客机断开时，主机可在暂停菜单等待重连，或撤退并返回标题。测试建议先从两个城市或不同网络连接，分别执行一次移动和攻击，再测试退出和返还标题。

[Parsec 主机与输入权限说明](https://support.parsec.app/hc/en-us/articles/32381747079572-Hosting-and-Permissions)

双客户端回环版本支持待机指令。移动、攻击、技能、倒计时显示和结果同步尚未接入。

## 房间码回环测试

在 TSMod 根目录启动两份隔离游戏，并用新版布阵器导出配置。以下命令使用默认测试目录。

```powershell
$pack = 'build/title_pvp_battle_link'
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak "$pack/TitlePvP_P.pak"
py mods/tavern_pvp/lab/lab.py launch title-pvp --peer --test-pak "$pack/TitlePvP_P.pak"
$hostRuntime = 'build/pvp_lab/title-pvp/runtime/TRIANGLE_STRATEGY/Binaries/Win64'
py "$pack/room.py" host $hostRuntime "$hostRuntime/TSMod_TitlePvP.match.json"
```

对局期间保持两个房间终端运行。在另一终端使用显示的房间码。

```powershell
$peerRuntime = 'build/pvp_lab/title-pvp-peer/runtime/TRIANGLE_STRATEGY/Binaries/Win64'
py build/title_pvp_battle_link/room.py join $peerRuntime '这里填入房间码'
```

两边在标题均选 Set up a match → Load match → Load room setup → Start match。核对地图、两端阵容和朝向。房间服务只绑定 127.0.0.1。行动方会看到 Network turn 弹窗。点击 Stand by 后，中继核对两边的当前行动单位和回合编号，再让两份游戏调用原版回合结算。等待方的敌我关系始终按本机席位显示。两端行动顺序不同会中止，等待过久会返回标题。每个房间码用于一场对局，重开时重新创建房间。

## 构建及查看日志

```powershell
$env:PYTHONIOENCODING = 'utf-8'
py mods/title_pvp/build.py build/title_pvp_battle_link
py mods/tavern_pvp/lab/lab.py status title-pvp
```

构建目录必须尚不存在。标题原版 Lua 可以放在 `decompiled/Newera_Handling/Title/Title.lua`，也可复用本机的 `build/Title.lua`。此包覆盖标题、四个场地的 Lua 以及 BattleBase。合入其他发行包时需合并重复覆盖项。启动路径、教程标记和撤退流程见 [战斗界面分析](battle-flow.md)。
