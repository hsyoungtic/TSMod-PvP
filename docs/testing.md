# 构建与验证

在仓库根运行。需要 Windows x64、Python 3.11+、PowerShell 7、Lua 5.1 工具和 repak。原版 PAK 路径可通过 `TS_PAKS_DIR` 或 `tools/local_paths.json` 设置。安装依赖与原版 Lua 提取步骤见[环境和原版资源](experiments/harness-baselines.md#环境和原版资源)。

## 构建

```powershell
$build = 'build/title_pvp_next'
py mods/title_pvp/build.py $build
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
py -B -X utf8 mods/title_pvp/tests/verify_skill_contract.py $build
```

每次使用新的输出目录。构建先验证两份 `GOP_Text_Common`，再核对 PAK 路径和 SHA-256，成功后清理 `stage`。手动检查暂存时用 `--keep-stage` 构建，再运行 `py tools/verify_stage.py $build`。`--effects-probe` 用于离线诊断。

## 双端本地回环

先启动 Steam，关闭正式游戏和上一轮隔离窗口，确认上一轮文件桥已退出。显式指定同一构建的 PAK 和本次阵容。

```powershell
pwsh -File .\start_pvp.ps1 -Pak "$build/TitlePvP_P.pak" -Match "$build/demo-teleport.json"
```

两端从「自定义对战」加载后各点 Ready。文件桥在当前终端运行，`Ctrl+C` 结束桥和焦点辅助。`-NoBridge` 仅启动两个游戏窗口。省略 `-Pak` 时优先使用最新的默认启用原版行动条的兼容包，其次查 `title_pvp_ready_handoff`，最后取最新的可用标题 PvP 包。省略 `-Match` 时使用构建目录的 `demo-teleport.json`。

常规兼容包默认启用原版行动条和冰墙。按需使用 `-NoNativeTurnBar` 或 `-NoIceWalls`。使用新构建运行 `start_pvp.ps1 -AllSkills` 可在同一场本地双端启用状态、增减益、地形、全部场地对象、梅迪娜库存和溢出治疗。可用 `-FieldBridges -StatusBridge -BuffRead` 单独启用场地与两套效果桥，或用 `-SkillBridge -StatusBridge` 启用地形与两套效果桥。专项阵容见[实验索引](experiments/README.md)。跨机器 Steam 的独立启动及通信探针见[早期双端启动与 Steam 对照](experiments/harness-baselines.md#早期双端启动与-steam-对照)。

使用 `run_steam_probe.py --manual-enter` 时，探针启动同一份 `focus_keepalive.ps1`，随后由操作者从两端标题进入「自定义对战」，脚本自动 Ready。计划参数示例为 `--guest-cast '2-1 basic turret'`，探针会自动为计划文件中的每行加上 `cast`。

## 日志与验收

- 两端 `TSMod_TitlePvP.log` 位于 `build/pvp_lab` 下对应 `title-pvp`、`title-pvp-peer` 的 `runtime/TRIANGLE_STRATEGY/Binaries/Win64`。房间拒绝先查桥终端，再对照原版确认、结算、客机读回与交接。可运行 `py mods/tavern_pvp/lab/lab.py status title-pvp`，客机附加 `--peer`。
- 新原版接口先用最小阵容做隔离双端验证。复用已验证接口的技能先跑专项自动回归，再按机制和兼容参数合批。单独核对移动和攻击预测的选择、取消、空格跳过和换人。
- 实测先归档日志，再在[技能证据](skill-evidence.json)登记构建哈希、阵容、参数、日志及逐招证据。被已验证主线替代的批次可记 `superseded_by`。旧包或隔离档清理前，核对批次引用并保留独有日志、存档和哈希。原版大 PAK 在隔离目录中使用硬链接，切勿直接写入。
