# 第 12 站上行进站超时与观测缺口

记录日期为 2027-01-02（UTC+8）。任务 `ok-nte-team2-12u-20270102-01`，卡片 `e91db52b`。

## 历史实机失败

原运行 `4af60d8dd77c4611b7b991537931dde1` 使用轨外插件 1.0.21。限时第 12 站上行单路，预设 2，不重置。预期点击后识别队伍、上行线与波次，随后进入战斗并记录 HUD。实际在战斗前报 `RoundAbort: station load`。

证据在项目 `logs/mcp/4af60d8dd77c4611b7b991537931dde1/` 的 `run.log`、`status.json` 和 `focus/`。仅取带时间戳的任务行。

| 时间 | 事实 |
| --- | --- |
| 13:42:34.204–.205 | 三路成绩 51 / 139 / 33，上行 `reset=False`，预设 2 |
| 13:42:37.569 | 套用成功，头像相似度 0.990 / 0.987 / 0.991 / 0.989 |
| 13:42:39.097 | 点击 `trackless_prep_start` (1684, 988) |
| 13:42:39.637 | 开始等待进站 |
| 13:43:39.970 | 等待 60.333 秒后超时，距离点击 60.873 秒 |

插件 `trackless_realm.py` 的 `start_station` 先处理成绩确认和增益介绍，再短路检查队伍、目标行线与波次。原测轴入口只在宿主正常返回后记录已载入。超时日志缺少分项结果，没有可对齐该区间的观测帧。编队页残留、其他提示遮挡、HUD 识别失败均待验证。事后站台画面不能证明等待时的状态。

原 ID 的 `workflow.py focus` 退出 0，6990 次采样中游戏前台采样为 0，另有一次前台事件，证据为 `event_only`。不能据此判定输入是否到达。原 ID 的 `terminal` 退出 2，返回 `failed`、`loaded=[]`、`hud_seconds=null`、`rotation_verified=false`、`after=null`。总耗时 78.398 秒。未取得结算回执，无法核对三路最终成绩。失败摘要的 `no_reset=false` 不能据以断定发生了重置，原任务行记录的是 `reset=False`。

## 本次续办的边界和预检

项目 dev `11d3d583`，测轴 Skill main `696a936` 加现有工作区，ok-script 3.0.34。本轮无新 run_id，提交 0 次。三项只读检查 `guide --skyreach`、`preflight --check-mcp --target-exe HTGame.exe`、`assert-idle --check-mcp` 均退出 0。外部服务 PID 28528，启动时间 1798834285.749822，目标 PID 28632，输入就绪，空闲，latest_id 仍为上述历史 ID。

本轮阻塞在取帧前。Skyreach 的本机界面访问未获准，当前环境没有明确允许项目 MCP 观测游戏画面的通道。`workflow.py` 的 `submit` 在非执行预检时先调用 `warmup`，成功取帧后才返回 `ready`。未调用在线 run、shot 或 execute，也未改用桌面控制器。此次没有发生新的进站超时。

离线 `workflow.local_plan` 断言通过。第 12 站 terminal，single，upper，reset_lanes 为空，预设 2 内存判轴。四槽依次为零、九原、浔、娜娜莉，对应 `external:zjhn11/` 下的 `zero`、`jiuyuan`、`hotori`、`nanally`，版本均为 1.0.0。未证明实战加载。

## 已修复的诊断缺口

在 `scripts/run_benchmark.py` 中，终点站点击返回成功后复用原有判断结果。每轮判断结束时，若结果有变化，输出一条带时间戳的 `STATION_LOAD` JSON。无额外取帧、OCR、输入或重试。宿主正常返回或抛异常均清除本次采样状态。未修改宿主插件、等待时限、成功条件和失败处理。

| 日志字段 | 解读 |
| --- | --- |
| `handle_confirm_dialog`、`handle_buff_popup` | 对应处理器的实际返回值。true 表示占用了本轮判断，不能证明弹窗已关闭。两个 false 也不能排除其他弹窗。 |
| `is_in_team` | 原始队伍检测结果的布尔值。false 时不检查行线、波次。 |
| `read_station_line` | 实际读到的行线，null 表示执行但未识别。与目标行线不同则不检查波次。 |
| `read_wave` | 已完成波次和总波次，或执行后未识别的 null。 |

缺少字段表示该轮未执行相应判断。相同结果会合并，日志间隔不能证明画面停滞。判读时将 `STATION_LOAD` 与 `trackless_prep_start`、`TERMINAL loaded=` 或超时行放在同一时轴上。

## 运行帧证据与复测

核对安装包 `ok/core/mcp_server.py` 的 `screenshot`、`ok/core/mcp_runner.py` 的 `screenshot`、`ok/task/TaskExecutor.py` 的 `next_frame` 和 `get_frame_snapshot`，以及编排 Skill 的 `scripts/mcp_cli.py` 中 `screenshot_summary` 和 shot 映射。任务执行时，接口读取任务发布的最近快照。快照可跨场景缓存清理保留，且每次保存都可能产生新文件名。

离线使用安装源码中的截图方法和假执行器、模拟图片保存。无快照时得到 RuntimeError。其余五次均为 cached=true，文件名各异，模拟 captured_at 为 98、101、101、104、110。限定模拟区间 [100,109] 后仅有 101 和 104 两次独立采集时间。未连接游戏，不能据此确认实机帧更新或内容发生变化。

后续仅在明确允许项目 MCP 运行观测时实测。保存同一 run_id 的观测回执和 `logs/mcp/observations/` 图片，按采集时间转 UTC+8，对齐点击至载入或超时区间。排除空闲帧、点击前旧帧和区间外帧。按 captured_at 去重，缺少时间或帧时标记证据不足，结合画面逐项核对弹窗和三个判断。不要以文件数推定更新，或将信号变化直接认作画面变化。

## 离线验证

使用项目虚拟环境 Python 和 `-B -X utf8`，两套测试分别在对应 Skill 的 tests 目录发现用例。

- `tests/test_unified_benchmark.py` 的 `test_station_load_trace_preserves_short_circuit_and_abort` 修改前退出 1，预期 5 个状态、实际 0 个。修改后退出 0。内存恢复原脚本的变异验证捕获 1，漏网 0，无效 0。
- 将本机插件原 `start_station` 放入隔离任务桩。确认弹窗、增益弹窗、队伍缺失、行线缺失、行线错误、波次缺失六组均保持 station load 中止。上行线且波次为 (0, 2) 的对照组通过。使用假时钟和模拟识别结果，无窗口操作。
- `-m unittest discover -s <测轴 Skill>/tests` 通过 156 项，`-m unittest discover -s <编排 Skill>/tests` 通过 122 项，均退出 0。
- Ruff 按项目 pyproject.toml 检查两个 Python 文件退出 1。用修改前 SHA-256 验证内存还原的基线，诊断逐项相同，脚本 14 项、测试 33 项，无新增。

仍待真实画面及新日志定位原超时原因。只有实机首跑失败、根因有证据、完成针对性修复且两套离线测试通过后，才可按授权重新预检并复验一次。

## 实机根因确认与快速中止修复

2027-01-02 15:59（UTC+8）通过统一入口单次执行 Run #1（`15158de67f9d4b98aa257d41032d6408`），第 12 站上行预设 2，不重置（`reset=False`、`allow_no_reset=True`），四槽 `external:zjhn11/*` 1.0.0。全程仅提交 1 次，未执行 Run #2，未重置成绩或修改任何受保护文件。

### 实机时间线与双通道画面证据

| 时间（UTC+8） | 证据 |
| --- | --- |
| 15:59:37.600–.602 | `TERMINAL version=1.0.21 before={'上行线': 51, '中行线': 139, '下行线': 33}`，目标上行 `reset=False` |
| 15:59:40.940 | `上行线 已套用预设队伍2 (头像相似度 [0.99, 0.987, 0.991, 0.989])` |
| 15:59:42.437 | 点击 `trackless_realm/trackless_prep_start (1684, 988)` |
| 15:59:42.975 | `已点击开始挑战, 等待第12站载入` |
| 15:59:43.020 | `STATION_LOAD {"handle_confirm_dialog": false, "handle_buff_popup": false, "is_in_team": false}`（后续 60 秒状态未变被合并） |
| 16:00:01 | MCP `shot`（`logs/mcp/observations/a5f6f30303a849528e89bf0d6a0eb63b.png`，`cached=true`，`captured_at=1798876801.099787`）与实时窗口截图均停留在占用提示弹窗 |
| 16:00:31 | MCP `shot`（`logs/mcp/observations/dee4428170554315a05ea6fefd8d7cbb.png`，`cached=true`，`captured_at=1798876831.4014192`）采集时间推进 30.3 秒，画面仍为同一弹窗 |
| 16:00:43.027 | `RoundAbort: station load`，总墙钟 77.739 秒，`terminal` 退出 2，`focus` 为 `event_only`（6931 次采样，1 次游戏前台事件，`47ms`），终态 `idle=true` |

弹窗 OCR 原文与实拍坐标（1920x1080 归一化）：

- 标题：`提示`（`0.477, 0.320, 0.522, 0.366`）
- 正文：`检测到已通关阵容的弧盘或空幕发生变动，需进行调整角色或重置该关。`（`0.234, 0.424, 0.761, 0.458`）
- 图标：1 个 `Lv.80` 弧盘/空幕图标，带红色 `占用` 角标（背景虚化准备页仍显示上行线 `通关用时00:51`）
- 按钮：`调整弧盘或空幕`（`0.344, 0.644, 0.446, 0.673`）、`重置并继续挑战`（`0.553, 0.644, 0.654, 0.673`）

**根因结论**：不重置套用预设 2 点「开始挑战」后，游戏因已通关阵容的弧盘/空幕变动且被占用而弹出确认框。宿主插件 `handle_confirm_dialog` 只匹配 `确认记录|挑战成绩`，`handle_buff_popup` 只匹配 `空白区域`，因此既未处理也未中止，空等 60 秒后报 `RoundAbort: station load`。两次失败终态画面均回到幽灵号站台，原因是 `ok_import/nte_mcp_bridge/nte_mcp_bridge.py` 的 `finally: self.ensure_main(time_out=15)` 在任务结束时自动按 Esc 返回主世界。同时本次实机 `shot` 证实 `ok-script` 3.0.34 在等待进站期间持续更新缓存帧。

### 快速中止修复（仅改测轴 Skill）

未修改受保护的 `trackless_realm.py`、`db.json`、`TracklessRealmTask.json`、`AutoCombatTask.json`。在 `scripts/run_benchmark.py` 新增：

- `LOADOUT_CONFLICT_BOX = (0.20, 0.39, 0.80, 0.49)` 与 `LOADOUT_CONFLICT_BUTTONS_BOX = (0.30, 0.62, 0.70, 0.70)`
- 纯判定函数 `is_terminal_loadout_conflict(body_text, buttons_text)`
- `Task._check_terminal_loadout_conflict()`：在 `is_in_team()` 为假时节流检查（首帧跳过，未命中时仅偶数次检查正文区，正文命中才查按钮区）；连续 2 次命中后输出 `STATION_LOAD {"loadout_conflict": true, ...}` 与明确错误日志并抛出 `RoundAbort("station loadout conflict")`，**绝不点击「重置并继续挑战」或「调整弧盘或空幕」**；队伍恢复可见、开始挑战前及 `start_station` 的 `finally` 均清零计数。

### 本轮离线验证与未覆盖项

- 实拍原图 OpenVINO OCR 回归（使用临时 cwd 隔离缓存）：正例 `a5f6f303...png` 返回 `True`，反例 `cf6860c4...png` 返回 `False`。
- `tests/test_unified_benchmark.py` 新增 `test_terminal_loadout_conflict_aborts_fast_without_reset`，覆盖正反例、瞬时单次命中清零与连续两次命中快速中止（零点击重置、计数归零）。
- 两套离线单测全绿：测轴 Skill 157 项通过（退出 0），编排 Skill 122 项通过（退出 0）；`git diff --check` 退出 0。
- ok-nte 项目四个受保护文件 SHA-256 与 `git status -sb` 均未变化。

**未覆盖项**：当前实机卡在弧盘/空幕配装占用冲突，尚未取得第 12 站上行实战进站、HUD 耗时、四槽 `_load_team` 加载验证与结算成绩。须先由用户在游戏内调整冲突的 80 级弧盘/空幕，或明确授权 `--reset-lane upper` 重置上行后再复跑。

## 实机 Run #2 复跑验证（3058aed7cec94325917d97847a45e71a）

2027-01-02 16:21（UTC+8）在当前主会话通过统一入口单次复跑 Run #2（`3058aed7cec94325917d97847a45e71a`），第 12 站上行预设 2，不重置（`reset_lanes=[]`），四槽 `external:zjhn11/*` 1.0.0。全程仅提交 1 次，实机验证了快速中止修复生效。

### 关键时间线与证据

- 预检回执：`plan_id=91d9f0a62afa7d2ff2c90a2a1e6961b4ab1f5ca9cca1a1ba8dfd22c9382dcfed`，`state=ready`，`capture.cached=false`（`logs/mcp/observations/89e882df05da424e92bb785c87cc8190.png`），`pid=28528`，`latest_id=15158de67f9d4b98aa257d41032d6408`。
- `status.json`：`created_at=1798878095.3049798`，`finished_at=1798878113.3498669`，`error="RoundAbort: station loadout conflict"`，总墙钟 **18.045 秒**（对比 Run #1 的 77.739 秒，缩短 **59.694 秒**）。

| 时间（UTC+8） | 证据 |
| --- | --- |
| 16:21:41.382–.383 | `TERMINAL version=1.0.21 before={'上行线': 51, '中行线': 139, '下行线': 33}`，`target=上行线 reset=False allow_no_reset=True preset=2` |
| 16:21:44.711 | `上行线 已套用预设队伍2 (头像相似度 [0.99, 0.987, 0.991, 0.989])` |
| 16:21:46.267 | `left_click trackless_realm/trackless_prep_start (1684, 988)` |
| 16:21:46.804 | `已点击开始挑战, 等待第12站载入` |
| 16:21:46.838 | `STATION_LOAD {"handle_confirm_dialog": false, "handle_buff_popup": false, "is_in_team": false}` |
| 16:21:48.007 | `STATION_LOAD {"loadout_conflict": true, "body": "检测到已通关阵容的弧盘或空幕发生变动，需进行调整角色或重置该关。", "buttons": "调整弧盘或空幕重置并继续挑战"}` |
| 16:21:48.008 | `ERROR Task:终点站未重置开战被拦截：检测到已通关阵容的弧盘或空幕发生变动，请在游戏内调整弧盘或空幕，或在获准后重置该关（未执行重置）`，随后抛出 `RoundAbort: station loadout conflict` |

- **中止耗时**：从 `已点击开始挑战`（16:21:46.804）至检测到冲突（16:21:48.007）为 **1.203 秒**；从点击开始挑战按钮（16:21:46.267）至拦截报错（16:21:48.008）为 **1.741 秒**（Run #1 为 60.873 秒）。
- **零重置点击核实**：`run.log` 中 `trackless_prep_start` 之后无任何点击「重置并继续挑战」或「调整弧盘或空幕」日志，仅在 `start_station -> is_in_team -> _check_terminal_loadout_conflict` 抛出 `RoundAbort: station loadout conflict`。

### 复盘命令、退出码与收尾核验

- `workflow.py run`（预检）：退出 0；`workflow.py run --execute`：退出 0；`workflow.py resume 3058aed7cec94325917d97847a45e71a --timeout 600`：退出 4（`state=failed`、`accepted=false`）。
- `workflow.py terminal`：退出 2（`before={'上行线': 51, '中行线': 139, '下行线': 33}`、`loaded=[]`、`hud_seconds=null`、`rotation_verified=false`、`after=null`；注：失败摘要的 `no_reset=false` 系通用占位，实际 `run.log` 记录为 `reset=False`）。
- `workflow.py focus`：退出 0（`samples=1145`，`activations=1`，`posted=1`，`foreground_evidence="none"`，`game_events=0`，`game_foreground=false`）。
- `mcp_cli.py assert-idle --check-mcp --run-id 3058aed7cec94325917d97847a45e71a`：退出 0（`idle=true`，PID `28528`）。
- 四个受保护文件 SHA-256（`db.json`、`TracklessRealmTask.json`、`AutoCombatTask.json`、`trackless_realm.py`）与 ok-nte 项目的 `git status -sb` 均未变化。

**未覆盖项**：冲突的 80 级弧盘/空幕尚未调整且未授权重置，仍未取得第 12 站上行实战进战、HUD 耗时、四槽 `_load_team` 加载验证与结算成绩（中行 139 / 下行 33 复核）。此外 `run.log` 中出现多条无控制台 `sys.stdout` 引发的 `AttributeError: 'NoneType' object has no attribute 'write'` 日志错误（宿主 MCP 进程既有现象，不影响本次判定）。

## 实机 Run #3 重置上行验证（4f0944e0a54b4851bb3f8d1993c9aa43）

2027-01-02 16:28（UTC+8）按用户授权（`--reset-lane upper`）在当前主会话通过统一入口单次执行 Run #3（`4f0944e0a54b4851bb3f8d1993c9aa43`），第 12 站上行预设 2，四槽 `external:zjhn11/*` 1.0.0。

### 关键时间线与证据

- 预检回执：`plan_id=8318284d4c36ac44bedf566613638d8741d7acb898c1c95bfef7310768e831e6`，`state=ready`，`reset_lanes=["upper"]`，`capture.cached=false`（`logs/mcp/observations/a73ba15cd72246b7858f5a73df2570af.png`），`pid=28528`，`latest_id=3058aed7cec94325917d97847a45e71a`。
- `status.json`：`created_at=1798878515.7672114`，`finished_at=1798878537.1973064`，`error="RoundAbort: station loadout conflict"`，总墙钟 **21.43 秒**。

| 时间（UTC+8） | 证据 |
| --- | --- |
| 16:28:41.676–.677 | `TERMINAL version=1.0.21 before={'上行线': 51, '中行线': 139, '下行线': 33}`，`target=上行线 reset=True allow_no_reset=True preset=2` |
| 16:28:44.348 | `MCP_EFFECT=requested` |
| 16:28:46.173–.175 | `MCP_EFFECT=observed`，`TERMINAL cleared={'上行线': None, '中行线': 139, '下行线': 33}` |
| 16:28:48.694 | `上行线 已套用预设队伍2 (头像相似度 [0.99, 0.987, 0.991, 0.989])` |
| 16:28:50.238 | `left_click trackless_realm/trackless_prep_start (1684, 988)` |
| 16:28:50.778 | `已点击开始挑战, 等待第12站载入` |
| 16:28:50.838 | `STATION_LOAD {"handle_confirm_dialog": false, "handle_buff_popup": false, "is_in_team": false}` |
| 16:28:51.862 | `STATION_LOAD {"loadout_conflict": true, "body": "检测到已通关阵容的弧盘或空幕发生变动，需进行调整角色或重置该关。", "buttons": "调整弧盘或空幕重置并继续挑战"}` |
| 16:28:51.863 | `ERROR Task:终点站未重置开战被拦截：...（未执行重置）`，随后抛出 `RoundAbort: station loadout conflict` |

- **中止耗时**：从 `已点击开始挑战`（16:28:50.778）至命中冲突（16:28:51.862）为 **1.084 秒**；从点击开始挑战按钮（16:28:50.238）至拦截报错（16:28:51.863）为 **1.625 秒**。弹窗后零点击「重置并继续挑战」或「调整弧盘或空幕」。
- **根因进一步收敛**：**仅清空 `上行线` 并未解除冲突**。这证明预设 2（`零、九原、浔、娜娜莉`）改动或复用了被其他已通关路线（**`中行线` 139s 或 `下行线` 33s**）锁定的金色边框 `Lv.80` 弧盘/空幕（见 Run #1 实拍图 `a5f6f30303a849528e89bf0d6a0eb63b.png`，带红色 `占用` 角标）。快速中止保护住了 `中行线` 和 `下行线` 成绩未被弹窗误重置。
- **当前游戏状态提醒**：`上行线` **已被重置为 `None`**，`中行线` 仍为 `139`，`下行线` 仍为 `33`。

### 复盘命令、退出码与收尾核验

- `workflow.py run`（预检）：退出 0；`workflow.py run --execute`：退出 0；`workflow.py resume 4f0944e0a54b4851bb3f8d1993c9aa43 --timeout 600`：退出 4（`state=failed`、`accepted=false`）。
- `workflow.py terminal`：退出 2（`cleared={'上行线': None, '中行线': 139, '下行线': 33}`、`action_evidence={"requested": 1, "observed": 1}`、`audit_next="verify_effects"`、`loaded=[]`、`hud_seconds=null`、`rotation_verified=false`、`after=null`）。
- `workflow.py focus`：退出 0（`samples=1479`，`activations=1`，`posted=1`，`foreground_evidence="none"`，`game_events=0`，`game_foreground=false`）。
- `mcp_cli.py assert-idle --check-mcp --run-id 4f0944e0a54b4851bb3f8d1993c9aa43`：退出 0（`idle=true`，PID `28528`）。
- 四个受保护文件 SHA-256（`db.json`、`TracklessRealmTask.json`、`AutoCombatTask.json`、`trackless_realm.py`）与 ok-nte 项目的 `git status -sb` 均未变化。

**已知文案瑕疵（暂未改代码）**：`run_benchmark.py` 在 `reset=True` 后仍打印「终点站未重置开战被拦截」，后续可改为按是否执行过重置区分文案。

**未覆盖项**：冲突的 `Lv.80` 弧盘/空幕仍被其他已通关路线占用，尚未取得第 12 站上行实战进战、HUD 耗时、四槽 `_load_team` 加载验证与结算成绩。

## 逻辑调整与实机 Run #4 三路全重置验收（3840fc6cccb44be1b47507c2ecb1a54c）

### 逻辑调整（仅改测轴 Skill，零改 `ok-nte`）

针对第 12 站跨路共用角色或 `Lv.80` 弧盘/空幕触发占用弹窗的问题，在用户明确授权「三路都重置并调整逻辑」后，完成以下最小改动：

1. `scripts/workflow.py`：统一入口 `run` 的 `--reset-lane` 支持 `all` 与重复指定（按 `upper/middle/lower` 规范排序去重），并允许三路终点站 `--scope single` 传多路或 `all` 前置重置（10/11 双半场仍拒绝 `--reset-lane`，旧 `lane` 子命令保持兼容）。
2. `scripts/run_benchmark.py`：将 `_run_terminal_plan` 的重置步骤提前到备队与挑战循环之前，集中前置清空所有获准且非空的路线，再切回目标路套队与挑战；单路日志补充 `reset_lanes=[...]`，返回字典补充 `reset_lanes` 与 `reset_lanes_performed`；`_check_terminal_loadout_conflict()` 按当前三路成绩区分跨路占用提示与未重置提示（仍保留「未执行重置」且零点击弹窗重置按钮）。
3. `scripts/terminal.py`：新增 `_parse_reset_lanes()`（`ast.literal_eval` 解析列表，兼容旧无 `reset_lanes` 日志），逐条校验每次 `cleared=` 只清空一个已获准且原非空的路线，区分 `before` 与 `baseline`（`cleared or before`），并在返回结果新增 `cleared_lanes`。
4. 同步更新 `SKILL.md`、`references/workflow.md` 及 `tests/test_unified_benchmark.py`（新增 4 项用例）。

### 离线验证

- `unittest discover -s skills/ok-nte-rotation-benchmark/tests`：161 项通过，退出 0。
- `unittest discover -s %USERPROFILE%\.agents\skills\ok-use-ok-mcp-orchestration\tests`：122 项通过，退出 0。
- `workflow.py ... terminal 4f0944e0a54b4851bb3f8d1993c9aa43`（历史 Run #3 兼容校验）：退出 2（预期 inspect），正确解析 `cleared={'上行线': None, '中行线': 139, '下行线': 33}` 与 `cleared_lanes=['上行线']`，无 `ValueError`。
- `git diff --check`：退出 0。

### 实机 Run #4 证据（2027-01-02 16:45–16:48 UTC+8）

- 预检回执：`plan_id=631c9be08f09b64bf51b2604a0825650ab070b4abc4e11a76c6279c04d294061`，`state=ready`，`reset_lanes=["upper", "middle", "lower"]`，`capture.cached=false`（`logs/mcp/observations/da32df1f90ae41af820c71dbd73538b1.png`），`pid=28528`，`latest_id=4f0944e0a54b4851bb3f8d1993c9aa43`。
- 产物：`logs/mcp/3840fc6cccb44be1b47507c2ecb1a54c/status.json` 与 `run.log`（`created_at=1798879524.7556083`，`finished_at=1798879710.1539443`，总墙钟 **185.398 秒**）。

| 时间（UTC+8） | 关键日志 |
| --- | --- |
| 16:45:30.668–.669 | `TERMINAL version=1.0.21 before={'上行线': None, '中行线': 139, '下行线': 33}`，`target=上行线 reset=True allow_no_reset=True preset=2 reset_lanes=['上行线', '中行线', '下行线']` |
| 16:45:33.333–35.152 | 跳过已空的 `上行线`；重置 `中行线`（`MCP_EFFECT=requested/observed`），`cleared={'上行线': None, '中行线': None, '下行线': 33}` |
| 16:45:37.816–39.626 | 重置 `下行线`（`MCP_EFFECT=requested/observed`），`cleared={'上行线': None, '中行线': None, '下行线': None}` |
| 16:45:40.433–42.944 | 切回 `上行线`，套用预设队伍 2（头像相似度 `[0.99, 0.987, 0.991, 0.989]`） |
| 16:45:44.477–45.014 | 点击 `trackless_prep_start (1684, 988)`，`已点击开始挑战, 等待第12站载入` |
| 16:45:51.732–53.376 | `STATION_LOAD` 经 `is_in_team=true`、`read_station_line="上行线"`、关闭增益弹窗、`read_wave=[0, 1]` 后记录 `TERMINAL loaded=上行线`（无占用弹窗） |
| 16:47:32.846 | `SEASON_COMBAT=95.796`（脱战结束，无 `mark dead`、`switch_timeout`、`revive` 或 `HUD_TIMER_OUTLIER`） |
| 16:48:25.208–29.070 | 找回浮游小姐点击 `trackless_npc_continue (1408, 661)` 返回准备页，`TERMINAL after={'上行线': 54, '中行线': None, '下行线': None}` |

### 关键验收指标与收尾核验

- **结果**：`state=succeeded`，`accepted=true`，`outcome=measured`，`qualified=true`（`lane_sec=54`，`remaining_sec=246`）。
- **计时与声音**：`hud_first=04:59`、`hud_last=04:09`、`hud_sample_count=25`、`hud_seconds=50`、`entry_sec=17.42`、`elapsed_sec=95.8`、`wall_sec=185.398`、`sound=listening`、`sound_actions=8`。
- **四槽核验**：`rotation_verified=true`；实战加载 `ZeroUpper11`、`JiuyuanUpper11`、`HotoriUpper11`、`NanallyUpper11`（均为 `external:zjhn11/*` `1.0.0`，SHA-256 与预检一致）。
- **三路前后**：`before={'上行线': None, '中行线': 139, '下行线': 33}` → `cleared_lanes=['中行线', '下行线']` → `after={'上行线': 54, '中行线': None, '下行线': None}`（`action_evidence={"requested": 2, "observed": 2}`，`pending=['中行线', '下行线']`）。
- **命令退出码**：`workflow.py run` 预检 0，`--execute` 0，`resume --timeout 900` 0，`terminal` 0，`focus` 0（`samples=17807`，`activations=1`，`posted=1`，`foreground_evidence="none"`，`game_events=0`），`assert-idle` 0（`idle=true`，PID `28528`）。
- **受保护文件**：四个受保护文件 SHA-256 与 ok-nte 项目的 `git status -sb` 均未变化。

**告警与未覆盖项**：`run.log` 含 4 次大招解冻等待 2s 超时（`BaseChar._wait_ultimate_unfreeze`）及脱战时的 `CombatCheck:target_enemy failed` / `sleep_check error`，未见角色死亡或 HUD 异常重锚；回找浮游小姐耗时约 43 秒（16:47:42–16:48:25）。`中行线` 与 `下行线` 当前已清空为 `None` 待后续重打；`--scope all` 加 `--reset-lane all` 尚仅通过离线单测，未实机跑三路连打。

## 实机 Run #5 与 Run #6（授权自动退站、不重置复跑与覆盖弹窗发现）

### Run #5（`d78a5c70a9594f088a91c64076052b31`，16:51 UTC+8）

- 默认不重置且未授权退站时提交 1 次，**2.221 秒**即失败退出：`RuntimeError: Already inside station (上行线). Obtain user authorization before setting OK_NTE_BENCH_ALLOW_LEAVE_STATION=1`。
- 根因：Run #4 返回准备页并记录 `TERMINAL after=...` 后，宿主 `ok_import/nte_mcp_bridge/nte_mcp_bridge.py` 的 `finally: self.ensure_main(time_out=15)` 按 Esc 关闭准备页，将角色留在已通关的 `终点站 上行线` 房间内。

### `--allow-leave-station` 与 Run #6（`1b967f911b514ec98527c4b5b23fce0a`，16:59–17:02 UTC+8）

- 为避免重启在线管理员 MCP（PID `28528`）或修改进程环境变量，在 `scripts/workflow.py` 的 `run` 新增默认关闭的 `--allow-leave-station`（纳入 `plan_id`），在 `scripts/run_benchmark.py` 的 `leave_station_if_inside()` 获授权时复用宿主退站并双查 `read_wave()` / `read_station_line()` 清空。
- Run #6 预检回执：`plan_id=696b381a3c75a60d80fa6b7355010565887363c869c22a313fc78a22c8798374`，`capture.cached=false`（`logs/mcp/observations/8b2ab0b511814c33bde023e6b0361f2e.png`），`reset_lanes=[]`，`allow_leave_station=true`。
- `status.json`：`created_at=1798880374.550856`，`finished_at=1798880526.864163`，总墙钟 **152.313 秒**，`state=succeeded`，`accepted=true`，`qualified=true`，`rotation_verified=true`。
- **关键对比（同口径，Run #6 vs Run #4）**：
  - `hud_seconds`：`53s`（`04:59 → 04:06`，27 帧）vs `50s`（`04:59 → 04:09`，25 帧），**慢 `3s`**。
  - 游戏保存分 `saved_after`：`57s` vs `54s`，**慢 `3s`**（两局保存分均比 HUD 采样稳定多 `4s`）。
  - 验收字段 `lane_sec`：`53s`（不重置改用 HUD 口径）vs `54s`（重置首通用保存分口径），**跨模式不可直接互比 `lane_sec`**。
  - `SEASON_COMBAT`：`95.844s` vs `95.796s`（Run #6 实战慢 `3.31s`，但靠覆盖成绩弹窗提前脱战省了 `4.11s`）。
  - 战后找浮游小姐寻路：`7.67s` vs `42.82s`（总墙钟缩短 `33.085s` 几乎全来自该段寻路差异）。
  - `sound_actions`：`10` vs `8`；`entry_sec`：`19.06s` vs `17.42s`；`focus`：`samples=14591`，`foreground_evidence="none"`，`game_events=0`，`other_events=1`。
- **发现宿主覆盖弹窗行为**：尽管 `no_reset=True`，战斗结束（`17:01:42.221`）仍触发 `双帧确认成绩弹窗`，宿主 `trackless_realm.py` 的 `handle_confirm_dialog()` 自动点击了 `[确认]`（`17:01:42.278`、`left_click 确认 (1124, 861)`），把上行保存成绩从 **`54s` 覆盖成了 `57s`**（`中行线` 与 `下行线` 仍为 `None`）。

## 重置规范与终点站自动「结束行程」修复（离线已验）

按用户确认的策略（CLI 默认不重置以保护进度；第 12 站单路 A/B 测轴推荐每局显式传 `--reset-lane <目标路>`，首次有跨路冲突时用 `--reset-lane all`；并在终点站测轴结束后自动「结束行程」回站台），完成以下改动（仅改测轴 Skill，零改 `ok-nte`）：

1. `scripts/run_benchmark.py`：
   - 将 `"_settlement_verified"` 加入 `temporary_keys`，并在 `Task.run()` 的 `previous` 快照之后、`try:` 内显式置 `self._settlement_verified = False`（`finally` 自动还原原属性），确保宿主 `exit_run()` 走浮游小姐「结束行程」对话路径而非 `quick_exit` ESC 退站，保留宿主 45 秒 ESC 兜底。
   - 在 `Task._run_terminal_plan()` 输出 `TERMINAL after=...` 之后（保留最后一个出战 `_terminal_line` 供 `read_npc_dialog()` 匹配 `npc_continue` / `npc_end`），调用 `exit_sec = self._exit_to_platform()` 做两帧站台 HUD 复核（未回站台 Fail-Fast 抛 `RuntimeError("Return to platform unconfirmed after station clearance")`），并在 `lane` 与 `terminal_all` 两个返回字典补充 `exited_to_platform=True` 与 `exit_sec`。
2. `scripts/terminal.py` 与 `scripts/workflow.py`：
   - `read_run()` 解析并校验 `exited_to_platform`（`bool | None`）与 `exit_sec`（非负有限 `int | float | None`），并在两类返回字典透出。
   - `terminal.review()` 与 `workflow.resume()` 对非历史记录（并非 `exited_to_platform is None and exit_sec is None`）要求 `exited_to_platform is True`，否则进 `inspect_ids`（rc=2）/ `accepted=false`（rc=4）；历史无退出字段记录（含 Run #4、Run #6）保持兼容。
3. `SKILL.md`、`references/workflow.md` 与 `tests/test_unified_benchmark.py`：更新重置规范与自动退站说明，更新 `test_single_lane_upfront_resets_other_lanes_before_challenging`、`test_terminal_no_reset_direct_run_hud_sampling_and_conductor_entry`、`test_terminal_explicit_reset_clears_before_applying_preset`，新增 `test_terminal_single_and_all_exit_to_platform_and_fail_fast` 与 `test_terminal_receipt_exited_to_platform_validation`。

### 本轮离线验证

- `unittest discover -s skills/ok-nte-rotation-benchmark/tests`：**164 项通过**（退出 0，9.411s）。
- `unittest discover -s %USERPROFILE%\.agents\skills\ok-use-ok-mcp-orchestration\tests`：**122 项通过**（退出 0，3.285s）。
- `workflow.py ... terminal 3840fc6cccb44be1b47507c2ecb1a54c 1b967f911b514ec98527c4b5b23fce0a`（历史 Run #4/#6 向后兼容）：退出 0，`inspect_ids=[]`，两局 `exited_to_platform=null`、`exit_sec=null`。
- `git diff --check`：退出 0；ok-nte 项目四个受保护文件 SHA-256 与 `git status -sb` 均未变化。

**未覆盖项**：尚未实机验证终点站自动点击浮游小姐「结束行程。」回站台；未修改无重置复跑结束时宿主 `handle_confirm_dialog()` 自动点击覆盖成绩确认弹窗的逻辑；`--scope all` 仍仅离线验证。

## 实机 Run #7：单路重置 + 自动「结束行程。」回站台验收（5b0caeee1e8d435d8ce3b1babd74539a）

2027-01-02 18:07–18:10（UTC+8）在复用管理员版 `ok-use` 新拉起的管理员 MCP（PID `31564`，`launcher_pid=17564`，`target_pid=28632`；此前已用直连 `run-code` `4631e7bca91b4e0d9132fabb6adee678` 纯后台点掉残留的「结束行程。」9.88s 回到幽灵号站台）上，通过统一入口 `workflow.py run` 单次执行第 12 站上行（`--reset-lane upper`，不传 `--allow-leave-station`，预设 2 `零、九原、浔、娜娜莉`，`external:zjhn11/*` `1.0.0`）。

### 关键日志与指标

- 预检回执：`plan_id=cc3db78b7794c641c4639dfb8429b2e11272896d53ba386127c5884fb2fd9413`，`state=ready`，`reset_lanes=["upper"]`，`allow_leave_station=false`，`capture.cached=false`（`logs/mcp/observations/c903d5f99ec94fe494062ba8a167fd6b.png`），`latest_id=4631e7bca91b4e0d9132fabb6adee678`。
- `status.json`：`created_at=1798884469.3732207`，`finished_at=1798884647.0173428`，总墙钟 **177.644 秒**，`state=succeeded`，`accepted=true`，`qualified=true`，`rotation_verified=true`。

| 时间（UTC+8） | 关键日志 |
| --- | --- |
| 18:08:00.065–.066 | `TERMINAL version=1.0.21 before={'上行线': 57, '中行线': None, '下行线': None}`，`target=上行线 reset=True allow_no_reset=True preset=2 reset_lanes=['上行线']` |
| 18:08:04.911 | `TERMINAL cleared={'上行线': None, '中行线': None, '下行线': None}`（单路前置重置耗时约 `4.85s`，`action_evidence={"requested": 1, "observed": 1}`） |
| 18:08:05.144–16.692 | 套用预设 2 → 进站载入 `is_in_team=true`、`read_station_line="上行线"`、`read_wave=[0, 1]` → `TERMINAL loaded=上行线`（无占用弹窗） |
| 18:09:52.807 | `SEASON_COMBAT=88.234`（无 `mark dead`） |
| 18:10:31.280 | `TERMINAL after={'上行线': 47, '中行线': None, '下行线': None}` |
| 18:10:36.128–.246 | `NPC 对话: 点击[结束行程]` → `left_click trackless_realm/trackless_npc_end (1408, 813)` |
| 18:10:45.732–46.207 | `已结束行程, 回到站台` → `EXITED_TO_PLATFORM=True exit_sec=14.94` |

### 与 Run #4 / Run #6 对比

| 指标 | Run #4（`3840fc6c`，全重置） | Run #6（`1b967f91`，不重置） | Run #7（`5b0caeee`，上行重置 + 自动退站） |
| --- | --- | --- | --- |
| 保存分 `saved_before → saved_after` | `None → 54s` | `54s → 57s`（覆盖弹窗） | `57s → 47s`（**新低**） |
| `hud_seconds`（首→尾 / 采样帧） | `50s`（`04:59→04:09` / 25） | `53s`（`04:59→04:06` / 27） | `45s`（`04:59→04:14` / 17） |
| `lane_sec`（口径） | `54s`（保存分） | `53s`（HUD） | `47s`（保存分） |
| `SEASON_COMBAT` | `95.796s` | `95.844s` | `88.234s` |
| `entry_sec` | `17.42s` | `19.06s` | `19.64s` |
| `sound_actions` | `8` | `10` | `3` |
| `exited_to_platform` / `exit_sec` | `null`（历史无自动退站） | `null`（历史无自动退站） | `true` / `14.94s`（零 ESC 兜底） |
| `wall_sec` | `185.398s` | `152.313s` | `177.644s` |
| `focus`（`game_foreground` / `evidence`） | `false` / `none` | `false` / `none` | `true` / `sample_only`（`15658/16810`） |

> 对比口径提示：Run #7 运行期间采样到游戏位于前台（`foreground_evidence="sample_only"`、`other_events=2`），与 Run #4 / Run #6 的后台采样条件不同；若做严格 A/B，建议保持前后台状态一致。

### 收尾核验与未覆盖项

- **退出码**：`workflow.py run` 预检 0、`--execute` 0、`wait` 0、`resume` 0（`accepted=true`）、`terminal` 0（`inspect_ids=[]`）、`focus` 0、`assert-idle --check-mcp --run-id 5b0caeee1e8d435d8ce3b1babd74539a` 0（`idle=true`，PID `31564`）。
- **视觉与文件核验**：窗口 `395538` 实拍截图确认角色娜娜莉已回到幽灵号站台（正对乘务员 `浮游小姐10320号` 与 `[F] 「幽灵号」`），四个受保护文件 SHA-256 与 ok-nte 项目的 `git status -sb` 均未变化；MCP PID `31564` 保持在线空闲。
- **附记**：独立启动 MCP 后首次用 `run-task` 跑自定义退出脚本 `c1231405` 时，受 `ok_import/nte_mcp_bridge/nte_mcp_bridge.py` 前置 `ensure_main()` 影响（新实例 `logged_in=False` 将超时拉至 600s）被阻塞，已取消并改用 `run-code`（`4631e7bc`）绕过；正式测轴 `workflow.py run` 从站台起步未受影响。
- **未覆盖项**：`--scope all` 加 `--reset-lane all` 仍仅离线验证；`中行线` 与 `下行线` 当前为 `None`；宿主 `handle_confirm_dialog()` 自动确认无重置覆盖弹窗逻辑未改动。
