# 保留的研究脚本

这些小脚本由迁移前的忽略目录 `build/` 提取。正常流水线不会运行它们。脚本是实验记录，除专门验证测试外，输出需要人工检查边界和推断。

| 文件 | 用途 |
| --- | --- |
| `combat_disasm.py` | 为指定版本 EXE 建立 RVA、PE/Capstone、导入、unwind 的可重复查询。结尾加 `!` 打印全反汇编。 |
| `inspect_lua_bindings.py`、`pvp_native_bindings.txt` | 用 `py docs/research/inspect_lua_bindings.py title newgame pvp` 查询标题、新游戏和 PvP 绑定，也可直接传绑定名。文本保留已核对的 PvP 绑定证据。 |
| `reverse_combat_native.py`、`reverse_battle_visuals.py` | 搜索原版伤害、序列、演出及资源事件的绑定、字符串引用、导入。 |
| `combat_candidates.py`、`combat_trace.py`、`combat_anim_args.py`、`replay_crash_trace.py` | 选定入口、参数和崩溃附近的只读反汇编。脚本从硬编码地址开始，可能误对齐，使用函数边界交叉核查。 |
| `combat_rng_callers.py`、`combat_rng_small.py`、`combat_seed_refs.py`、`combat_check_callers.py` | 随机数、命中和候选调用者研究。立即数/偏移相同的匹配只能当候选。 |
| `skill_matrix.py` | 从常规构建的 `deployment.json` 和 `docs/skill-evidence.json` 生成覆盖 CSV，并同步更新两份文档中的统计。 |
| `audit_upstream_skills.py` | 旧版在线资料审计。固定原项目历史提交，读取角色说明，重写 `mods/title_pvp/upstream-skill-audit.csv`。只在有意更新旧审计时运行。 |

从仓库根跑脚本。若布局不同先指向正确 EXE 并校验哈希。不会复制原版游戏 EXE、DLL、数据表或含个人信息的崩溃转储。
