# 工作区与 Git 交接

本地 `main` 已收录标题 PvP、酒馆原型与共享挂钩、启动脚本、隔离测试工具和技术文档。从本地 Git 迁移后，按 [构建与测试](testing.md) 准备游戏依赖并重建。测试包、隔离运行目录及个人数据保存在本地。

迁移当前开发中的改动前，运行 `git status --short` 核对未提交和未跟踪内容。Ghidra、x64dbg 和项目分析脚本的位置见[蓄力接口计划](charge-skills-plan.md)。

## 迁移前记录

迁移前 `main` 的 HEAD 是 `6d710f9`（Save editor version label 1.0.1，2026-11-25），`origin` 指向上游 TSMod。仓库根位于游戏安装树下的 `TSMod`。这是迁移时检查结果，后续先运行 `git status --short` 以最新状态为准。

| 迁移前项目 | Git 状态 | 内容 |
| --- | --- | --- |
| `.gitignore` | 已跟踪、未提交修改 | 放行 `mods/tavern_coop`、`mods/tavern_pvp`、`mods/title_pvp` 三个 PvP 工作目录。 |
| `mods/tavern_coop/` | 未跟踪 | 早期酒馆共玩原型，Lua 挂钩和描述。 |
| `mods/tavern_pvp/` | 未跟踪 | 酒馆 PvP 原型、标题共享 BattleBase 挂钩、隔离测试台、脚本和已有实测记要。 |
| `mods/title_pvp/` | 未跟踪 | 当前整条标题 PvP 源、程序、旧能力审计、规则与测试。没有 PvP 提交可从 HEAD 恢复。 |

本次只新增 `AGENTS.md`、`CURRENT_STATUS.md`、`docs/` 的技术资料和研究/阵容副本，并把这些交接文件加入 `.gitignore` 的显式允许范围。没有修改项目生产代码，也没有 stage、提交、推送或替换正式游戏。现有三棵 PvP 源目录的未跟踪状态保留。

- **迁移时的源码状态**。三棵 PvP 源目录当时尚未进入 Git，需要随工作区一并移交。
- **保持本地**的包括 `build/`、隔离 game/runtime/profile、EXE 和 DLL、编译和验证日志、Lua 反编译、密钥索引生成物、个人存档、CrashContext 等。已有根级 `lub_key.bin` 是上游 tracked 依赖，按上游使用。不要为了备份把整棵安装树加入 Git。
- **构建基准**为现有 `build/title_pvp_pending_observe`，本次另建 `build/title_pvp_handoff_audit` 并放入无个人数据的测试 fixtures。阶段性包、旧 ZIP、x64dbg 和 Ghidra 在本地，跨机器可以从源和已安装游戏重建。
- **进程状态**最后核对时未发现游戏窗口进程，旧 `title_pvp_pending_observe` 本地 Python 桥仍存在。迁移不启动或停止游戏/桥。重开回环前检查并避免旧桥占用，勿把仍有文件视为有活跃对局。

核对可收录状态的命令：

```powershell
git status --short
git diff -- .gitignore
git ls-files --others --exclude-standard mods docs AGENTS.md CURRENT_STATUS.md
```
