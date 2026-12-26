# ok-nte-rotation-benchmark

使用 [history](references/history.md) 离线比较历次全站验轴，导出分段计时、诊断建议和未覆盖分支。

实机测轴需先手动导入 [trackless_realm](https://github.com/os233/ok-nte-trackless-realm) 插件。离线复盘无需安装。在 [ok-nte](https://github.com/BnanZ0/ok-nte) 轨外之境进行单半场 A/B 测轴与全站双半场验收，并离线汇总 MCP 日志、对比基线。完整的授权、安装、预检、执行与还原流程见 [SKILL.md](SKILL.md)。

实机测轴使用 [ok-use](https://github.com/ok-oldking/ok-use) 观察窗口，通过 [ok-use-ok-mcp-orchestration](https://github.com/os233/ok-use-ok-mcp-orchestration) 协调输入与 MCP 任务。

## 推荐流程

第 12 站单路可用 `start --mode lane --check-only` 检查启动权限，按[单路测轴](references/workflow.md#单路测轴)预检和提交。单路、单半场和全站均通过新版 MCP 编排技能记录激活消息及前台切换。`resume` 附带焦点结果，`focus ID` 支持离线复盘。仅对本轮新启的独占服务显式执行 `close`，自动匹配启动权限并恢复受保护配置。见[焦点监测与收尾](references/workflow.md#焦点监测与收尾)。

按[操作指南](references/workflow.md)使用 [workflow.py](scripts/workflow.py)。`submit` 默认只预检，确认后才追加 `--execute` 单次提交；用 `resume` 按原 ID 续查，用 `review` 离线验收与多轮比较，用 `history` 做历次全站对比和导出。每轮只选新入口或下方旧命令之一。

- `start --check-only` 只读核对启动权限，无需创建服务或截图。确认权限匹配后执行一次 `start`，启动后复查实际 MCP 权限再预热。已有在线服务不会被改写，需核对原设置。
- `start` 和不带 `--execute` 的 `submit` 调用 `warmup`：核对 `capture_ready=true`、`cached=false`、`submitted=false`，`start` 与 `submit` 还核对返回 PID 与本次检查的实例一致；不提交任务、不改队、不进战斗。服务已在线时可独立执行 `workflow.py --project . --cli <mcp_cli.py> warmup`，同样需要 `--cli`。
- `submit` 预检调用 MCP `preflight --check-mcp --target-exe HTGame.exe` 与 `assert-idle --check-mcp`。只有 `input_permissions.ready=true` 才能继续。它还会读取本地配置确认单半场 `AutoCombatTask` 已关闭或全站固定队伍已关闭，无法看到服务进程内全部设置。`--execute` 会再次确认空闲与 PID 未变，并需编排 CLI 支持 `--expected-pid`、`--expected-latest`。若权限、进程或截图检查失败，先查窗口与 `guide`，不提交、不重投。
- `review` 与 `history` 离线读取日志，不需要 `--cli`；超时或停滞时任务可能仍在运行，只能用 `resume` 续查同一 ID。

## 测轴入口

| 入口 | 脚本 | 用途与结果 |
| --- | --- | --- |
| 单半场 | [scripts/run_upper_benchmark.py](scripts/run_upper_benchmark.py) | 只打上行线，适合迭代上行轴；严格确认转入下行线后默认退回站台，成功返回 `upper_cleared` |
| 全站双半场 | [scripts/run_full_station_benchmark.py](scripts/run_full_station_benchmark.py) | 连打上下行，验收全站通关；清站返回 `station_cleared`，日志包含转场时的 `BENCH_UPPER_*` 与清站时的 `BENCH_LOWER_*` |

**单半场测轴前必须确认 GUI 常驻触发器 `AutoCombatTask` 已关闭。** 若原先启用，先临时关闭，验收结束且脱离战斗后再恢复。否则 MCP 独占任务退出后，触发器可能接管未结束的上行或下行战斗。

Q 技能演出可能暂停 HUD 倒计时，战斗墙钟仍在计时。低 DPS 或频繁开 Q 的队伍可将单半场 `OK_NTE_BENCH_COMBAT_TIMEOUT` 设为 360–600 秒。CLI 推荐 `--timeout 900`，为启动、准备和转场留足余量。

两者均作为 MCP `run-task` 入口运行，需在宿主根目录执行，且每轮只选一个：

```powershell
& $ProjectPython $McpCli --project $ProjectRoot run-task "$SkillRoot\scripts\run_upper_benchmark.py" --wait --timeout 900
& $ProjectPython $McpCli --project $ProjectRoot run-task "$SkillRoot\scripts\run_full_station_benchmark.py" --wait --timeout 1200
```

全站 CLI `--timeout` 至少覆盖 `COMBAT_TIMEOUT * 2 + 120` 秒并另留启动余量，推荐 `1200`。超时不会停止任务，先按同一 run ID 查询，禁止重投；任务未确认终态前禁止 ok-use 输入和抢焦点。

## 环境变量

变量由 **MCP 服务进程** 读取，必须在启动服务前设置在其环境中；只给已连接 CLI 改变量不生效。默认值因入口而异：

| 变量 | 默认（单半场 / 全站） | 范围与说明 |
| --- | --- | --- |
| `OK_NTE_BENCH_STATION` | `12` | 限时环线站号 `1–12` |
| `OK_NTE_BENCH_UPPER_TEAM` | `1` / `3` | 轨外游戏预设 `1–6` |
| `OK_NTE_BENCH_LOWER_TEAM` | 留空 / `2` | 非空或全站时取 `1–6`，且必须与 `OK_NTE_BENCH_UPPER_TEAM` 不同；单半场若上行预设调走下行全部角色导致下行空队，可设置它以补齐下行阵容，不打下行 |
| `OK_NTE_BENCH_COMBAT_TIMEOUT` | `360` / `360` | 每半场战斗墙钟 `1–600` 整秒，不含准备与转场等待 |
| `OK_NTE_BENCH_POLL_INTERVAL` | `2.0` | HUD 采样间隔 `0.3–60` 秒 |
| `OK_NTE_BENCH_ALLOW_LEAVE_STATION` | `0` | 仅允许 `0` 或 `1`；开跑前若已在站内，默认停止。退出可能丢失进度，只有用户明确授权该次退出后才能在服务启动前设为 `1`，完成后恢复 `0` |
| `OK_NTE_BENCH_EXIT_AFTER_UPPER` | `1` / 不适用 | 单半场严格确认进入下行线后，`1` 自动退回站台，`0` 停在下行线。返回的 `exited_to_platform` 表示是否已退回 |

双队全站须关闭固定队伍（`is_fixed: false`），并在角色中心逐角色绑定各自外置 `impl_id`，防止下行线被固定队覆盖实现。环境变量、预设与实现核对细节见 [SKILL.md](SKILL.md)。

## 日志汇总与基线对比

[scripts/summarize_benchmark.py](scripts/summarize_benchmark.py) 离线读取 MCP 运行目录下的 `status.json` 与 `run.log`，仅需 Python 3.12 标准库：

```powershell
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --baseline $base
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --log-root "$ProjectRoot\logs\mcp" --json
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --include-excerpts
```

- `run`：MCP 运行 ID 或直接传入运行产物目录。
- `--project`：在 `<项目目录>/logs/mcp/<run>` 下定位运行；`--log-root`：直接在指定根目录下定位 `<run>`。两者互斥；不传时默认使用当前目录下的 `logs/mcp/<run>`。
- `--baseline`：传入基线运行 ID 或目录，按“本轮减基线”输出 HUD 耗时、脚本墙钟、声音动作数与动作计数等差值；全站且两轮都有完整双半场数据时，另列出分半场差值。通关状态、模式、站点、HUD 采样或日志不满足比较资格时不计算差值，并列出原因。
- `--json`：输出机器可读 JSON。
- `--include-excerpts`：额外输出每类最多 3 条 `ERROR`/`WARNING` 摘录，仅做基础脱敏，分享前需人工复查；默认只汇总告警类别与数量。

A/B 每轮只改一个变量，路由超时与爆发手法分版本验证。后台窗口用 `mouse_down(key="right")` 长按闪避时，mock 只能验证调用顺序和释放。高伤手法能否稳定触发，须在相同窗口状态下实机复测，对比 HUD 耗时。

[妮夏队伍 5 与 6 的实测记录](references/nitsa-benchmark.md)包含两队独立基线、候选复跑和回滚依据。

指标定义、采样误差与 A/B 条件说明见 [references/metrics.md](references/metrics.md)。

## 概念提示

| 概念 | 含义 |
| --- | --- |
| 大世界编队 1–6 | 手机编队页的预设，可用 `ok-nte-open-team` 操作 |
| 轨外预设 1–6 | 各半场选用的游戏阵容，对应 `OK_NTE_BENCH_UPPER_TEAM` / `OK_NTE_BENCH_LOWER_TEAM` |
| 固定队伍槽位 | 宿主按队内位置绑定的实现，可能覆盖识别；双队全站须关闭 |
| 工坊 `team.json` 0–3 | 外置包内从零开始的角色 `index`，与游戏预设编号不是同一概念 |

进站前确认角色特征库非空且覆盖目标角色，并逐槽核对头像、顺序与实现；未知角色或空槽先修复再测。

## 声音触发证据

| 证据 | 能证明什么 |
| --- | --- |
| 1 全局声音开关开启 | 配置意图 |
| 2 `BENCH_SOUND=listening` | 监听线程在运行 |
| 3 捕获信号或匹配事件 | 音频进入识别流程 |
| 4 `BENCH_SOUND_ACTIONS > 0` | 已执行声音动作；极限闪避仍需画面验证 |

命令行 MCP 可能未启动 GUI 使用的声音服务。脚本尊重全局声音开关，开启时会初始化运行时并等待监听线程，失败则在进站前停止。复跑应保持声音设置与窗口状态一致。

## 独立单测

在仓库根目录执行：

```powershell
python -m unittest discover -s skills/ok-nte-rotation-benchmark/tests -v
```

单测使用 mock 宿主模块与临时日志，不连接游戏或 MCP；通过仅表示入口逻辑与离线汇总逻辑正确，不代表实机轴已验证。

写轴前查[队伍经验库](../ok-nte-rotation-library/SKILL.md)。验轴后参照[指标口径](references/metrics.md)报告连段、重击与闪避证据。
