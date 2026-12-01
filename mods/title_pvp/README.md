# 标题菜单 PvP

测试包面向 Windows Steam 版，用主菜单「自定义对战 / 制作人员」进入，不需要剧情或酒馆存档。

## 快速开始

```powershell
pwsh -File .\start_pvp.ps1
```

不指定 `-Pak` 时优先使用 `build/title_pvp_ready_handoff`，缺少该包时选取 `build/title_pvp_*` 中最新的含 `TitlePvP_P.pak` 的构建，并读取同目录的 `demo-teleport.json`；`-NoBridge` 只启动两个游戏窗口。完整参数见 [构建与测试](../../docs/testing.md#双端本地回环)。

## 网页竞价布阵

```powershell
py mods/title_pvp/draft_server.py
```

服务优先读取同目录 `deployment.json`，其次是最新的 `build/title_pvp_*/deployment.json`，最后退回 `rules.json`。终端打印房间码和两个席位邀请码；两名玩家各开一个浏览器标签页加入，完成单位暗标竞价、物品拍卖、双方布阵后，由房主导出 `TSMod_TitlePvP.match.json`、`.txt` 和记录物品的 `.draft.json`。

`--export-dir <目录>` 可以让房主在网页上直接写入测试副本的 `Binaries/Win64`。竞拍只使用本局预算，战斗协议没有改动；导出文档仍由 `match_rules.validate_match` 校验。

## 构建

```powershell
py mods/title_pvp/build.py build/title_pvp_next
py tools/verify_stage.py build/title_pvp_stage_check
```

每次使用新的输出目录。正常生成 11 个打包文件，输出目录包含 `deployment.json`、Python 启动器和样例阵容。

## 配置与文档

- 地图、预算、人数与起始朝向：[rules.json](rules.json)
- 布阵与导出：`py mods/title_pvp/planner.py`
- 逐单位技能目录与证据：[技能覆盖表](../../docs/skill-coverage.csv)、[技能证据](../../docs/skill-evidence.json)
- 协议与回合交接：[架构与协议](../../docs/architecture.md)
- 隔离双端、Steam 与日志：[构建与测试](../../docs/testing.md)

早期布阵器和浏览器原型的细节保留在 [battle-flow.md](battle-flow.md) 与 [host-actions-flow.md](host-actions-flow.md)。
