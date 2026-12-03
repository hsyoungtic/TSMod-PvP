# 《三角战略》标题菜单 PvP · TSMod-PvP

**实战引擎 1.0** 为 Windows x64 上的 Steam 版《三角战略》1.1.0 提供标题菜单双端对战。主机使用原版引擎结算，客机通过原版战斗界面下令并读回主机状态。 [1.0 版本说明](docs/pvp-engine-1.0.md)

- 支持每队 1 至 9 人及双方人数不同的阵容，部署仍受地图格位与布阵预算限制。 [自定义阵容](docs/experiments/harness-baselines.md#自定义人数对局存档)
- 全技能包覆盖 30 名角色和 6 个士兵模板的 202 条计划内技能记录，含按单位统计的普攻。62 条有实机证据，139 条通过自动回归，1 条由原版被动同步。 [技能覆盖与例外](docs/coverage.md)
- 本地双端已有 3v2 从大厅打到终局的实机记录。跨机全技能对局和完整客机演出仍待验收。 [完整对局](docs/experiments/harness-baselines.md#3v2-大厅完整实机)

## 本地双端快速开始

准备 Windows x64、Steam 版游戏、Python 3.11+、PowerShell 7、Lua 5.1 工具及 repak。首次构建需要从本机游戏准备原版资源。 [环境与资源准备](docs/experiments/harness-baselines.md#环境和原版资源)

在仓库根目录构建。已有同版本构建时可跳过这一步。重新构建请使用新的输出目录。

```powershell
$build = 'build/title_pvp_engine_v1_0_0'
python -X utf8 mods/title_pvp/build.py $build
```

开启 Steam，关闭先前的游戏窗口和文件桥，再启动全技能双端。

```powershell
$build = 'build/title_pvp_engine_v1_0_0'
pwsh -File .\start_pvp.ps1 -AllSkills -Pak "$build/TitlePvP_P.pak"
```

房主在自动打开的本地浏览器页滚动选择对局存档，可搜索地图、存档或角色，并预览双方阵容。每份存档包含地图、双方阵容、站位和朝向。确认后两端从「自定义对战」加载同一份存档并各点 Ready。可用 `-MatchDirectory <目录>` 加入自定义 JSON 存档，或用 `-Match <对局 JSON 路径>` 直接指定存档。 [构建、启动参数与日志](docs/testing.md)

## Steam 跨机全技能

两台电脑登录不同 Steam 账号并使用同一份新构建。客机运行第一条命令，主机运行第二条命令。

```powershell
pwsh -File .\start_pvp.ps1 -SteamGuest -Pak "$build/TitlePvP_P.pak"
pwsh -File .\start_pvp.ps1 -SteamHost -Pak "$build/TitlePvP_P.pak"
```

房主在本地浏览器页选档，建房后从同一页选择 Steam 好友并发送邀请。客机在 Steam 聊天中接受，也可以用 `-SteamLobby <房间 ID>` 直连。Steam 建房、邀请请求和加入回调的本地处理已有验证，邀请投递和跨机对局待双账号验证。 [跨机启动与测试](docs/testing.md#steam-跨机全技能)

## 项目文档

- [当前状态](CURRENT_STATUS.md) · [更新日志](docs/CHANGELOG.md) · [技术文档索引](docs/README.md)
- [主机结算与同步协议](docs/architecture.md) · [任务与问题](https://github.com/hsyoungtic/TSMod-PvP/issues)

## 历史资料

早期 TSMod 的剧情招募、删减战斗和存档编辑器资料可查阅以下文档。

- [剧情招募角色](characters/README.md) · [删减战斗](CUT_CONTENT.md)
- [存档编辑器](tools/saveeditor/README.md) · [存档格式](SAVE_FORMAT.md) · [游戏系统](SYSTEMS.md)

## 贡献者与致谢

- **OpenAI Codex** 协助标题菜单 PvP 的引擎与技能接入、回归验证和开发文档整理。
- **Claude（Anthropic）** 协助早期 TSMod 的研究、工具与代码。
- 感谢《三角战略》模组社区和工具作者提供的研究与工具。 [repak](https://github.com/trumank/repak) · [UAssetGUI](https://github.com/atenfyr/UAssetGUI) · [unluac](https://sourceforge.net/projects/unluac/)

## 许可

模组代码和数据修改采用 MIT 许可。本项目是非官方玩家模组，《三角战略》及其游戏资产归 Square Enix 所有。 [LICENSE](LICENSE)
