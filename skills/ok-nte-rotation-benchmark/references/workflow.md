# 测轴和验轴操作

路径和服务环境按 [SKILL.md](../SKILL.md) 设置。`$SkillRoot` 指向含有 `workflow.py` 的测轴技能根目录。只读复盘可直接跳到第三步。每轮在新入口和旧版 `run-task` 中任选一个。旧版加 `--wait` 时可能依次输出提交、等待两份 JSON。

## 单测上行时下行被清空

第 12 站上行套用预设 3 前，下行只剩早雾。套用后早雾移到上行，下行四槽全空。上行头像核验通过，点击开始挑战后仍未进入战斗，60 秒后报 `station load`。指定上行 3 和下行 2 后进站成功。

准备页截图回放中，头像纹理采样中心比彩色描边中心偏下约 8 像素（1080p），直接用纹理中心检测会漏掉单人队。空队检查按描边中心取样，随分辨率缩放。

只测上行时，套队后至少要能在下行识别到一个角色。连续两帧都未检出头像就停止，保留当前编队供核对。重启测轴服务时在 `start` 和 `submit` 两处传相同的 `--upper 3 --lower 2`（示例），选择与上行无重复角色的下行预设。该参数只补齐编队，仍只打上行。

## 显式启动测轴服务

从宿主根目录执行，先确认目标窗口和授权。仅检查时执行第一条 Python 命令即可。以下站号和上行队号为示例。

```powershell
$cli = "$HOME/.codex/skills/ok-use-ok-mcp-orchestration/scripts/mcp_cli.py"
$flow = "$SkillRoot/scripts/workflow.py"
.\.venv\Scripts\python.exe $cli --project . guide
.\.venv\Scripts\python.exe $flow --project . --cli $cli start --mode upper --station 12 --upper 6 --wait-ready 60
.\.venv\Scripts\python.exe $cli --project . preflight --check-mcp
.\.venv\Scripts\python.exe $cli --project . assert-idle --check-mcp
```

全站使用 `--mode full` 并传不同的 `--lower`。启动前会校验本地自动战斗或固定队设置。默认 `--combat-timeout 360 --poll-interval 2`，禁止放弃已有挑战，上行完成后退站。启动成功不代表已经进站。仅申请启动服务时在这里结束。

`started=true` 表示确认了本轮新进程，`settings_applied=true` 表示已传入环境，实际任务仍需核对进程内设置。已在线的服务不会被改写或替换。已有实例、冷启动超时或状态不明时先查 guide，勿重启或提交。老版本 CLI 不支持 start 时更新配套技能，或按主流程手动启动。

## 先区分故障阶段

离线复盘时先看启动、截图准备、按键投递、战斗、退站分别走到了哪一步。切人超时会令宿主跳过目标角色。该标记不能证明角色实际倒地。复活确认框与超时需要分别计数，必要时查看同一时段的画面。

每局 `diagnostics.alerts` 统计 `input_access_denied`、`capture_unsupported`、`switch_timeout`、`revive_prompt` 与 `other_death_marker` 日志行。重复报错行不等于独立故障次数。`diagnostics.switches` 汇总血条变化和槽位回退确认次数。以上告警进入 `inspect_ids`，`accepted` 只说明验收证据满足要求。必须结合 `log_available`、通关和退站结果判断。

## 1. 预检和单次提交

先记录已验证包、候选包版本和本轮唯一变量。核实授权、窗口、路线图、槽位、装备、实现和声音开关。服务启动前设置站点及预设，示例使用第 12 站、上行队伍 6、下行变量留空。上行单测须关闭常驻自动战斗，全站须关闭固定队伍。

```powershell
$flow = Join-Path $SkillRoot 'scripts/workflow.py'
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
$plan = @('submit', '--mode', 'upper', '--station', '12', '--upper', '6')
& $ProjectPython @online @plan
```

检查 `submitted=false`、`state=ready` 和 PID。预检读取本地配置并核对服务在线、空闲及 PID 一致性，无法看到进程内全部设置。全站将 `$plan` 换为 `@('submit','--mode','full','--station','12','--upper','3','--lower','2')`。单上行补下行阵容时也要传对应的 `--lower`。

确认允许本轮输入后单独执行一次。脚本复查空闲，只提交一次临时任务。任务在游戏操作前核对服务实际站号、两队预设、`ALLOW_LEAVE_STATION=0` 和单上行 `EXIT_AFTER_UPPER=1`。参数不会改写服务环境或启动服务。

```powershell
$job = & $ProjectPython @online @plan --execute | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$job.submitted -or !$job.run_id) { throw '核查 MCP 记录，禁止重投' }
$run = $job.run_id
$run
```

## 2. 按 ID 续查

```powershell
& $ProjectPython @online resume $run --timeout 1200
```

保存 ID。换终端后重建路径变量并填回原 ID。等待预算随战斗上限增加。超时或停滞时任务可能仍在运行，只续查同一 ID。终态后检查空闲，成功时自动验收。未确认空闲前禁止抢焦点、输入或重提。响应丢失时先从 MCP 记录核实 ID 和终态。预热失败时先核对服务 PID、空闲状态和目标窗口，单独执行 warmup。已有运行 ID 时仅续查，不自动重投。结束后依照主流程核实画面并还原临时设置。

## 3. 离线验收与多轮比较

```powershell
$flow = Join-Path $SkillRoot 'scripts/workflow.py'
& $ProjectPython $flow --project $ProjectRoot review $run
& $ProjectPython $flow --project $ProjectRoot review $run1 $run2 --baseline $base --rollback-seconds 5
```

每个 ID 只传一次。读取 `logs/mcp/<ID>`。严格验收检查成功终态、通关、单上行退站、Planner 动作及每半场四个角色、墙钟、声音动作计数、至少两次 HUD 采样。全站检查转场倒计时。跨局还核对站点、模式、预设、角色顺序及模块、声音状态、轮询和超时。包版本、装备和窗口状态仍需人工核对。旧日志缺字段可用 `summarize_benchmark.py` 查看。

`accepted` 表示证据够用且各局可比。失败时按 `reasons` 补证，不计算差值。`hud` 只统计候选局，差值为候选减基线。给出基线时按以下顺序建议操作。

1. 默认任一候选局比基线慢 5 秒及以上时提示 `rollback`，列出 `rollback_ids`，由人复核并决定是否回退。
2. `inspect_ids` 标记 ERROR、HUD 异常、路线失败或过期、重击起止计数不一致的局，提示 `inspect`。重新锚定 HUD 会直接阻断验收。
3. 候选不足两局或中位差不超过轮询间隔时提示 `repeat`。其他情况按中位数给出 `candidate` 或 `keep_baseline`。

退出码 0 表示命令完成，仍要看建议。2 表示参数、文件、服务或状态检查失败。3 表示仍需续查。4 表示运行失败或证据未通过。脚本不自动重投、安装或回滚。

## 单次委派和诊断复盘

预检不带 `--execute`。从返回的 `pid` 和 `latest_id` 生成一次性委派参数，空记录用点号。沿用本次确认的站点和上下行参数。下面的数组由执行者使用一次，父 Agent 不再执行。

```powershell
$job = @('submit','--mode','upper','--station','12','--upper','6')
$ready = & $ProjectPython $flow --project . --cli $cli @job | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $ready.state -ne 'ready') { throw 'Preflight failed' }
$once = $job + @('--expected-pid', $ready.pid, '--expected-latest', $ready.latest_id, '--execute')
```

实例变化或已有新记录时，回到 guide 核查。两项检查不能代替唯一提交人，也不能保证并发互斥。收到 ID 后用 `resume ID`，不靠轮询日志末行判断完成。状态仍在运行即使已经有退站文字也要等终态，最后核对站台和恢复状态。

对临时屏蔽技能、强制触发分支或改变采样条件的实验单独运行 `review ID --diagnostic`。脚本也会识别 `BENCH_DIAGNOSTIC=True` 和历史的 `BENCH6 diagnostic mask Q`。没有标记时由 Agent 主动指定。诊断局仍检查成功、退站和证据，排除于速度统计和回退投票之外，不能用作比较基线。`accepted` 表示证据通过校验，不代表提速或可以发布。单场授权在完成一场后结束，即使建议重复也不自动重跑。

队伍 6 复盘先看 `handoff` 的白闪时长、补等、稳定满标和无 Q 消耗或超时次数。未采到白闪不能推断它在何时出现。区分调用次数、发键、实际释放、跳字、资源消耗与切人确认。用同一时间轴对齐日志和裁剪帧。旧实验中满标可早于第三段命中，松手后仍有尾伤。不要把一组角色的时间阈值推广给其他队伍。

## 第 12 站双队计时

上行 entry_sec 从进入 fight_station 开始，下行从确认切线开始，均到首次 combat_once。进场包含识别和寻路重试。全站 elapsed_sec 只累计各半场战斗调用，单上行原有 elapsed_sec 包含确认切线。MCP 总时间还包含编队和加载。

全站下行 settlement_sec 从最后一次战斗调用返回到宿主确认清站。settlement_hud 取清站后两帧一致的倒计时，须在战斗末次采样后 0 到 10 秒内。缺失或不一致时留空并核对画面。它不覆盖 hud_last，也不参与历史速度比较。比较时分开列出上下行和进场差值，勿将上行波动或下行寻路耗时计入换轴收益。

### 全站退站

新版全站脚本在确认两场战斗和清站之后调用宿主 exit_run，结束本轮行程。不得用它放弃已有挑战。连续两帧看到队伍 HUD、无站内行线及波次、无准备页及路线图才记录 exited_to_platform 为真。未确认时报错，核实终态和空闲后查看现场，禁止自动重投。历史全站记录缺少退站字段时仍可复盘，不代表曾成功退站。

exit_sec 从开始结束行程起算，包含退站复核。MCP 总时长包含退站。比较旧版时另列扣除 exit_sec 的时长。战斗末帧、清站双帧读数和退站分开记录。转向索敌日志中的 4.5 秒是预算，须对齐实际退出时间及成绩弹窗或切线证据。

## 预检权限与退出服务

使用支持 `preflight --target-exe` 的编排工具。测轴自动核对 HTGame.exe 和 MCP 的令牌提升状态，检查缺失时拒绝提交。终态确认空闲后，仅对本轮启动且独占的服务使用 `mcp_cli.py --project . close --expected-pid PID --expected-latest ID`。服务退出后核对备份与临时文件再还原。
