# TSMod PvP 工程入口

接手前先读 [CURRENT_STATUS.md](CURRENT_STATUS.md)，再按任务查阅 [技术文档索引](docs/README.md)。以实际源码、构建目录和可复现测试为准。历史 README、旧 ZIP 和旧能力表保留为研究背景，版本冲突时用当前源码重新生成目录并核对。

- 当前主线是 `mods/title_pvp/`。联网修改通常涉及 `src/steam_match.lua`、`sync_match.py`、`steam_game.py` 和对应的测试。编译会合入 `mods/tavern_pvp/src/battlebase_append.lua`。它是共享源文件，修改前检查离线酒馆和标题模式。
- 主机原版引擎负责玩法判定、执行与结果。新增技能先确认原版入口、命令参数、调度及副作用，再决定房间需要哪些回报。客机正在等待或同步未读回时维持只读观察。演出优化排在结算和回合正确性之后。
- 主机权威模式由原版引擎裁定移动和技能是否合法。房间只负责指令格式、席位和回合权限、执行租约、结算回报完整性及当前同步协议能否表达结果。已有玩法预检逐项迁移到主机原版入口，新增功能不得把房间地图表或模拟规则当作原版准入条件。
- 已读回主机快照的客户端在同一修订中经原版确认的指令，如果在 PvP 转发、重放或接收回报时被误拒绝，视为同步缺陷。用两端日志定位快照、预览与实际执行的阶段、选格上下文或回报缺口，修复对应同步环节，并回归验证原版确认的指令能到达主机。移动触发陷阱后的后续行动以主机原版回报为准。
- 行动者与行动顺序由主机原版引擎决定。客机按交接快照同步普通 CT、同分结余和延迟，前六位与同一份主机快照一致时才显示原版行动条。蓄力与优先行动保留原版特殊时钟。队列失配时重读一次，仍失配则隐藏原版条，暂停菜单显示最近收到的主机顺序。验证行动条改动时，分别核对 CT 字段和队列位次，覆盖同分、特殊时钟与失配回退。记录双方快照版本与前六位，区分自动回归和双端实机证据。见 [行动条与 CT](docs/experiments/turn-movement.md#客机原版行动条与普通-ct)。
- 使用隔离运行时和独立存档复现。原版大 PAK 在实验目录中使用硬链接，直接写入会修改正式文件。原生确认补丁只对同版本的隔离主机 EXE 应用。保留正式游戏、已有存档和其他本地改动。
- 从仓库根执行构建和测试。每次用新的构建目录，保留已经验证的版本。功能变更验证正常入口，协议变更同步检查 Python、Lua、Steam 双端和已生成目录。说明使用了真实引擎、Lua 桩、房间模拟还是静态检查。
- 新增原版基础接口先做隔离双端验证，复用已验证接口的技能按机制合批。用 `docs/skill-evidence.json` 记录每批实测和逐招证据，再运行覆盖生成器。启动参数、暂存保留及清理规则见 [构建与测试](docs/testing.md)。
- `build/`、游戏 EXE、存档、DLL、用户配置和生成 PAK 不进入版本控制。能复用的逆向脚本和不含个人数据的测试阵容应放在版本库可收录的位置。RVA 附相应 EXE 哈希、参数和证据等级。
- 当前主线是开发基线。版本变化记录在 [更新日志](docs/CHANGELOG.md)；后续任务以 GitHub Issues 为排期单源，[待办](docs/TODO.md) 只保留 issue 索引。

## 协作与 Issue

协作任务记录在 GitHub Issues（`hsyoungtic/TSMod-PvP`）。issue 只做排期和状态，技术真相仍在 `docs/`，不要把证据复制进 issue。

- 开工前先查开放 issue，认领（assign 自己并评论「认领」），列出本次要改的共享热点文件（`battlebase_append.lua`、`steam_match.lua`、`sync_match.py`），避免两端同时修改。
- 关键节点在 issue 评论，固定格式：`构建目录 / 验证方式（真实引擎、Lua 桩、房间模拟、静态检查）/ 结果 / 证据等级`。长篇证据写入 `docs/testing.md` 或 `docs/skill-evidence.json`，issue 只贴链接。
- 关闭 issue 需满足两条：issue 的 Done when 全部达成；依赖实机的结果已由用户确认。关闭评论写明构建目录、日志路径和证据等级，并先更新对应文档（测试记录、`coverage.md`、`skill-evidence.json`、`CHANGELOG.md`）。
- issue 的创建、评论和关闭按上述流程执行；git 提交与推送需用户明确授权，未授权时只更新本地并在 issue 说明待同步。
- 小改动直接提交 `main`；实验性改动用短分支，完成后快进合并并删除。有 PR 时描述写 `Closes #<n>`。接手他人未完成的 issue 时先读 issue 评论里的构建目录和未决问题，不重复已否定的路线。
- 提交信息使用 `<type>: <中文描述>`。type 取 `feat`、`fix`、`docs`、`test`、`refactor`、`chore`、`build`、`perf`。示例：`feat: 接入吉邦娜寒地冰锥`、`fix: 修正交接时光标残留`、`docs: 收敛 CURRENT_STATUS 与测试记录`。一次提交只做一件事；协议与生成目录的同步改动放在同一提交。

## 本机操作者身份（每次会话先做）

本仓库由两人协作，账号固定：

| 操作者 | GitHub 登录 | 邮箱 |
| --- | --- | --- |
| A | `Hsyoungtick` | `3446267353@qq.com` |
| B | `hsyoungtic` | 由 B 在本机设置，禁止使用 A 的邮箱 |

每台机器在 `.git/info/operator` 写入本人 GitHub 登录名（单行，例如 `Hsyoungtick`）。该文件不入库、不随仓库分发。

开始改代码、提交、推送或操作 issue 前，必须核对：

1. 读取 `.git/info/operator`；不存在时先询问用户本机是谁，再创建，不得默认成任何一方。
2. `gh api user --jq .login` 必须等于该文件内容。
3. `git config user.name` 必须等于该文件内容（忽略大小写）。
4. `git config user.email` 必须是本人邮箱；A 固定为 `3446267353@qq.com`，B 用本人邮箱。
5. 任一不符：立即停止，报告差异并等待用户确认，不得自行改成对方身份。

硬性禁止：用 `--author` 冒充他人；复制另一台机器的 `.gitconfig`；代对方发 issue/PR 评论；改写不属于本人的提交。推送前用 `git log origin/main..HEAD --format='%h %an <%ae> | %cn <%ce>'` 自检，author 和 committer 必须都是本人；发现异常停止并报告。

## 分支与同步

只维护 `main` 一个长期分支，默认直接在 `main` 开发和推送。实验性或高风险改动可用短分支，完成后快进合并并删除。

- 会话开始时先 `git ls-remote origin main` 与本地 `git rev-parse origin/main` 比对；不一致就 `git fetch origin --prune` 并 rebase 到 `origin/main`。
- 开工前和推送前先 `git fetch origin --prune`。远端 `main` 有新提交时先 `git pull --rebase origin main`，在对应 issue 汇报合并范围与冲突处理，再继续。
- 完成后运行相关回归并 `git push origin main`。禁止 force push，不要直接覆盖对方提交。
- 自动同步只做快进或 rebase；冲突无法安全解决时停在 issue 说明并等用户决定，不自行改写共享历史。
