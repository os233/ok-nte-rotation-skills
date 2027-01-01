# 测轴和验轴操作

- 只读已有记录，直接去[三路复盘](#三路终点站)、[双半场验收](#3-离线验收与多轮比较)或[历史对比](history.md)。离线命令只访问本机文件。缺编排工具时先做不依赖它的检查。
- 需要实机时，先按 [SKILL.md](../SKILL.md) 核实授权、占用和配置，再选[单路](#单路测轴)或[双半场](#1-预检和单次提交)。服务只按需[启动](#显式启动测轴服务)。已拿到 ID 时直接续查，禁止重投。

## 设置路径

示例从 ok-nte 宿主根目录运行。将 `$SkillRoot` 设为测轴技能目录，`$McpCli` 设为可信编排技能的 `scripts/mcp_cli.py` 路径。纯离线的 `prepare`、`review`、`history`、`terminal-plan` 无需设置 `$McpCli`。使用 Python 3.12，实机须用宿主解释器。

```powershell
$ProjectRoot = (Get-Location).Path
$ProjectPython = Join-Path $ProjectRoot '.venv/Scripts/python.exe'
$flow = Join-Path $SkillRoot 'scripts/workflow.py'
```

`$run`、`$base` 等变量只填已核实的原运行 ID。示例里的站点、预设、路线和时间仅示范参数，按已确认的目标替换。只读日志时不要执行启动、登录、预热、预检或提交命令。

双半场先在大世界切队之前按[头像与练度准备](prepare.md)列出缺项。普通 `submit` 预检返回 `next=prepare` 时也走此流程。清单不代表游戏授权。已提交或回执不明时只查原记录。

## 单路测轴

用 `lane` 单独测限时第 12 站的上行（upper）、中行（middle）或下行（lower）。指定一路无需先通关其他路线。每次只跑一局，完成后留在准备页。采用游戏已保存的四人和当前角色实现，不套用预设，不自动换装、不按 X、不花羽毛、不领赏。记录现有被动增益，比较时保持相同条件。

1. 核对用户授权、当前游戏槽序、角色头像特征、目标插件和窗口。单路不读取指定方案，缺少头像特征会在重置前停止。`lane_plugin` 会检查插件清单的三段式版本号和源码中的 `_challenge_terminal_line` 入口。仅有版本号不足以确认兼容。升级插件后确认 MCP 实际加载版本。不要用满星成绩做未授权的试跑。重置会清除本路旧成绩，后续失败不会自动恢复。
2. 从简中路线图或终点站准备页开始。按[启动说明](#显式启动测轴服务)核实独占 MCP。单路冷启动用 `start --mode lane --check-only` 检查权限，不传站号或预设。提交时才把计划写入临时任务，不依赖旧双半场环境变量。下面这一步会联机预检中行，尚未提交挑战。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
$one = @('lane', '--lane', 'middle', '--roster', '零', '九原', '浔', '娜娜莉')
$check = & $ProjectPython @online @one | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $check.state -ne 'ready' -or $check.submitted -ne $false -or !$check.pid -or !$check.latest_id -or !$check.plan_id) {
    throw '预检未通过，请核对窗口和服务'
}
$check
```

3. 已有任何成绩（含超时）默认保留。仅在获准清除中行旧成绩并重测时，先给上述数组追加 `$one += @('--reset-lane','middle')` 再预检。禁止从“测轴”自动推断重置授权。将 --roster 后的示例换成该行实际槽序。预检核对本地角色、特征、实现和服务，重置前须连续两帧逐槽唯一匹配，缺证保留成绩。确认 PID、最新 ID、目标行及重置选项与原计划相符。只向唯一提交人交付核准的参数。下方命令会提交挑战，确认本轮已获授权后仅执行一次。

```powershell
$job = & $ProjectPython @online @one --execute --expected-pid $check.pid --expected-latest $check.latest_id --expected-plan $check.plan_id | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$job.submitted -or !$job.run_id) { throw '核对原回执，禁止重投' }
$job.run_id
& $ProjectPython @online resume $job.run_id --lane $job.lane
```

4. 重置时必须两次读到同一目标行确认框和左右按钮。只有该行清空且另外两路成绩不变才开战。丢失回执先 recover，不重投。已清空后中断须复核游戏状态，不重复重置。多局测同一路时每次都核对授权次数、最新记录与剩余额度。
5. `accepted` 表示本局取得目标行成绩且 rotation_verified 为真，`qualified` 表示通关用时小于 150 秒。其他行未通关不影响本局验收。旧记录或错误证据标未验证，仍可用 `lane_sec` 比较游戏用时，另列 `combat_calls_sec`、`wall_sec`、声音动作与实际角色来源。`preserved` 不计入样本。续查退出码 3 只继续等待，4 表示没有取得有效样本。用 `terminal` 可离线复盘多个 ID。其他行发生变化、载入错误行、没有清空证据却重复使用旧成绩均中止验收。

## 三路终点站

以下命令只读本机文件。第二条用时仅演示参数。第三条的 `$failedRun` 和 `$resumedRun` 代表中断前后两份已核实的记录。`terminal-plan` 不连接服务。`terminal` 还需要编排脚本执行本地 `audit`。先核对 ID 归属，按旧到新传入。旧赛季的上下半场样本单独用 history。

```powershell
& $ProjectPython $flow --project $ProjectRoot terminal-plan
& $ProjectPython $flow --project $ProjectRoot terminal-plan --times 00:44 02:13 - --lower 4
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli terminal $failedRun $resumedRun
```

- `terminal-plan` 读取 `configs/TracklessRealmTask.json`。缺文件时 `config_found=false`，上、中、下行预设默认分别为 2、3、4。参数 `--upper`、`--middle`、`--lower` 只模拟本次方案。沿用已有编队时不套预设，也不能传入预设覆盖参数。另核对游戏四人槽序与角色实现。没有成绩时按三路全待打检查。传入按上、中、下排序的游戏保存用时，未通关写 `-`。只在待打行线之间查重。预设不重号仍需核对角色互斥。
- 每路 300 秒，通关用时须小于 150 秒。02:30 仍需补打。报告使用 `after` 的保存秒数，`remaining_sec` 由 300 减去用时。战斗调用 `combat_calls_sec` 包含动画等墙钟开销，任务 `wall_sec` 还含导航和等待。不能用两者反推通关用时。成绩相同且无进场证据不能算新样本。三路均达标不自动重置。
- `terminal` 需要带分路标记的验收记录。任务 INFO 行用 `TERMINAL version=1.0.13 before=字典`、`TERMINAL loaded=下行线`、`SEASON_COMBAT=51.313`、`TERMINAL after=字典`。字典包含上行线、中行线、下行线三个键，值是整数秒或 null。成功回执的 times 必须与末次成绩一致。兼容 REAL 加数字的旧标记。普通插件日志若缺标记，查现场和原记录，不补造数据。
- 补给只从 `current=SupplyPanel(...)` 与 `after action=SupplyPanel(...)` 的余额读数推算本条记录内的 `balance_drop`。读数不足或回升时为 null。预留、按键与回执中的空扣费表都不能证明实际消费。跨中断先确认游戏余额、本路装备和已用额度，避免重复消费。核对插件实际加载版本、临时适配和完整实战分别覆盖了什么。
- 退出码 2 时查 `error`、`conflicts` 或 `inspect_ids`。涉及失败、仍待补打或交易的记录逐条复核，已达标路线发生变化则停止比较。退出码 0 也不表示在线空闲或允许提交。

## 单测上行时下行被清空

旧版双半场第 12 站曾出现过空队。上行套用预设 3 前，下行只剩早雾。套用后早雾移到上行，下行四槽全空。上行头像核验通过，点击开始挑战后仍未进入战斗，60 秒后报 `station load`。指定上行 3 和下行 2 后进站成功。

准备页截图回放中，头像纹理采样中心比彩色描边中心偏下约 8 像素（1080p），直接用纹理中心检测会漏掉单人队。空队检查按描边中心取样，随分辨率缩放。

只测上行时，套队后至少要能在下行识别到一个角色。连续两帧都未检出头像就停止，保留当前编队供核对。只有获准更换下行编队时，才在重启测轴服务的 `start` 和 `submit` 两处传相同的 `--upper 3 --lower 2`，选择与上行无重复角色的下行预设。该参数只补齐编队，仍只打上行。

### 编队收尾

1. 开跑前记录站点准备页两行的槽序，另记游戏预设、角色中心自动匹配状态和预设战斗轴绑定。只测上行也可能移走下行的同名角色。核对这一影响是否符合本轮授权，保留原图供本机复核。
2. 未指定下行预设时，`lower_avatar_slots` 记录套队后、进战前在同一帧识别到头像的下行位置，按 1–4 编号。例如 `[1, 2, 4]` 表示第三格未检出头像。只检测占位，不识别身份。旧记录或未采集时为 null。即使四格都有头像，仍需核对角色和顺序。
3. `formation_review_ids` 列出需要复查的上行局。任务终态、服务空闲、`exited_to_platform`、本机配置恢复和站内编队恢复应分别验收。任务失败也可能已经换人。多轮共用同一编队时保存首轮原图和最终画面。
4. 已获操作授权时，退站后核对同一站点。恢复后退出编辑页，再次打开准备页，按原图逐格比较。第 10 站曾在编辑页八格全部匹配，重开后下行第三格仍为空。若未保留、证据不足或用户要求停止，明确报告残留槽位或未核实项。不得为保存编队另开挑战、打下行、重置成绩或覆盖游戏预设。

## 显式启动测轴服务

国服冷启动按 MCP 编排技能的「官方启动器后台点击」操作。仅从官方启动器进入，新窗口通过保护后，在 MCP 离线时执行下方命令。将 `$newFolder` 设为本轮启动目录，`$desktopPid` 设为 ok-use 服务 PID，重启后重新核实。

```powershell
& $ProjectPython -B $flow --project $ProjectRoot --cli $McpCli login --launch-dir $newFolder --ok-use-pid $desktopPid
```

默认后台等待，只有用户明确授权本轮短暂前台登录时才能追加 `--allow-foreground`。该入口复用编排技能，不会启动 MCP 或提交战斗。未就绪时检查本地登录截图，已点击时禁止重复提交。核实 `verify_hud`、实际队伍 HUD、窗口恢复和客户端 PID 后再启动 MCP。分别报告启动、登录和战斗，缺少连续记录时不声称全程后台。

从宿主根目录执行，先确认目标窗口和授权。仅查看服务状态时执行 `guide` 即可。检查启动权限时再执行带 `--check-only` 的命令。下例假设已确认第 11 站是双半场。若目标是三路终点站，改用 `start --check-only --mode lane`，不传 `--station`、`--upper`、`--lower`。

```powershell
& $ProjectPython $McpCli --project $ProjectRoot guide
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli start --check-only --mode upper --station 11 --upper 6 --wait-ready 60
```

只有在确认服务离线且获准启动时才去掉 `--check-only` 执行一次。保留原模式、站点、队号、等待时间和项目解释器。`start_here` 使用当前环境。`use_authorized_elevated_launcher` 需要本轮允许对可信项目复用管理员版 ok-use，此时自动追加 `--reuse-ok-use`，无需再次询问。若本轮明确限定其他工具，禁止切换。始终不主动申请管理员权限。

使用含 `mcp_start.py` 的完整编排 Skill。静默交接只复用在线 full 服务，核对 `via=ok-use`、`start_receipt=matched`、服务和游戏 PID、输入权限及新帧。该步骤不启动游戏、不提交测轴。没有可用服务、超时或回执不明时停止，按 `guide` 核实，不自动重发。

```powershell
& $ProjectPython $McpCli --project $ProjectRoot preflight --check-mcp --target-exe HTGame.exe
if ($LASTEXITCODE -ne 0) { throw 'Input preflight failed' }
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp
```

全站使用 `--mode full` 并传不同的 `--lower`。三种模式都要求角色中心未启用全局固定队。角色库缺失或固定状态不明时停止，不改配置。默认 `--combat-timeout 360 --poll-interval 2`，禁止放弃已有挑战，上行完成后退站。启动成功不代表已经进站。仅申请启动服务时在这里结束。

`started=true` 表示确认了本轮新进程，`settings_applied=true` 表示已传入环境，实际任务仍需核对进程内设置。已在线的服务不会被改写或替换。已有实例、冷启动超时或状态不明时先查 guide，勿重启或提交。旧 CLI 不支持启动预检时停止，核对编排技能版本和更新授权。

## 先区分故障阶段

离线复盘时先看启动、截图准备、按键投递、战斗、退站分别走到了哪一步。切人超时会令宿主跳过目标角色。该标记不能证明角色实际倒地。复活确认框与超时需要分别计数，必要时查看同一时段的画面。

每局 `diagnostics.alerts` 统计 `input_access_denied`、`capture_unsupported`、`switch_timeout`、`revive_prompt` 与 `other_death_marker` 日志行。重复报错行不等于独立故障次数。`diagnostics.switches` 汇总血条变化和槽位回退确认次数。以上告警进入 `inspect_ids`，`accepted` 只说明验收证据满足要求。必须结合 `log_available`、通关和退站结果判断。

## 1. 预检和单次提交

本节只用于双半场站。`submit` 和单路的 `lane` 不加 `--execute` 时均会检查在线实例、空闲和输入权限，并调用 `warmup` 获取非缓存截图。它们不会开始挑战。请勿将这些命令用于离线检查。

先记录已验证包、候选包版本和本轮唯一变量。核实授权、窗口、路线图、槽位、装备、实现和声音开关。服务启动前设置站点及预设，示例假定第 11 站已确认是双半场、上行队伍 6、下行变量留空。上行单测还须关闭常驻自动战斗。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
$plan = @('submit', '--mode', 'upper', '--station', '11', '--upper', '6', '--upper-roster', '角色一', '角色二', '角色三', '角色四')
$check = & $ProjectPython @online @plan | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $check.state -ne 'ready' -or $check.submitted -ne $false -or !$check.pid -or !$check.latest_id -or !$check.plan_id) {
    throw '预检未通过，请核对窗口和服务'
}
$check
```

预检的 `rotations` 只列出本次出战预设已指定的方案。单上行即使传了 `--lower` 也只加载上行轴。全站分别加载上下行轴。未绑定行按头像识别，启用自动匹配时需有完整角色 ID 才能命中整队。临时任务不继承日常领奖或补给设置。配置变化后重新核对预检结果。

将示例名换为角色中心的唯一名称或 ID，按 HUD 槽序填写。全站另传 --lower-roster 和下行四人。显式绑定的四个角色 ID 齐全时可以省略该行名单。未绑定、工坊空角色槽和终点站必须提供名单。示例只描述已核实的目标，不能由编号推断阵容。

    $plan = @('submit','--mode','upper','--station','11','--upper','2',
              '--upper-roster','零','九原','浔','娜娜莉','--upper-version','1.0.0')

此例要求服务已按第 11 站上行预设 2 启动。核对 teams 中的 ZeroUpper11、JiuyuanUpper11、HotoriUpper11、NanallyUpper11 和每槽 SHA-256。按需用 --upper-version、--lower-version 或单路 --roster-version 指定版本，要求四槽均有对应版本与显式或自动匹配实现。未指定时允许可核实的角色默认实现。缺少角色特征、源码、唯一实现类或指定版本证据时停止。核对 selections 中绑定和覆盖项，勿将默认轴计作指定版本。

核对回执中的站号、预设、PID、`latest_id` 和目标窗口。没有上次记录时 `latest_id` 返回点号，原样传入。预检读取本地配置并核对服务在线、空闲及 PID 一致性，无法看到进程内全部设置。全站将 `$plan` 换为 `@('submit','--mode','full','--station','11','--upper','3','--lower','2')`。单上行补下行阵容时也要传对应的 `--lower`。

确认允许本轮输入后单独执行一次。脚本复查空闲，只提交一次临时任务。任务在游戏操作前核对服务实际站号、两队预设、`ALLOW_LEAVE_STATION=0` 和单上行 `EXIT_AFTER_UPPER=1`。参数不会改写服务环境或启动服务。

```powershell
$job = & $ProjectPython @online @plan --execute --expected-pid $check.pid --expected-latest $check.latest_id --expected-plan $check.plan_id | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$job.submitted -or !$job.run_id) { throw '核查 MCP 记录，禁止重投' }
$run = $job.run_id
$run
```

## 2. 按 ID 续查

宿主将任务返回值限制为 2,000 个字符。工作流在超出限制时将完整 JSON 独占写入同一运行目录的 `benchmark.json`，回执只返回原 ID 和 SHA-256。续查、汇总和历史筛选会先验证目录、ID 和摘要。短回执沿用内联结果。单独复制 `status.json` 无法复盘长回执。历史记录已被截断且没有完整文件时，保留验收失败，按原日志和画面核实业务结果。

双半场换终端后先按[设置路径](#设置路径)恢复变量，把 `$run` 设为原 ID。单路沿用 `resume ID --lane 原路线`。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
& $ProjectPython @online resume $run --timeout 1200
```

等待预算随战斗上限增加。超时或停滞时任务可能仍在运行，只续查同一 ID。终态后检查空闲，成功时自动验收。旧版 `run-task --wait` 可能依次输出提交、等待两份 JSON，注意保留同一 ID。未确认空闲前禁止抢焦点、输入或重提。响应丢失时先从 MCP 记录核实 ID 和终态。预热失败时先核对服务 PID、空闲状态和目标窗口，单独执行 warmup。结束后依照主流程核实画面并还原临时设置。

## 3. 离线验收与多轮比较

```powershell
& $ProjectPython $flow --project $ProjectRoot review $run
& $ProjectPython $flow --project $ProjectRoot review $run1 $run2 --baseline $base --rollback-seconds 5
```

每个 ID 只传一次。读取 `logs/mcp/<ID>`。严格验收检查成功终态、通关、退站、Planner 动作及每半场四个角色、墙钟、声音动作计数、至少两次 HUD 采样。全站检查转场倒计时。`review` 兼容同时缺少 `exited_to_platform` 和 `exit_sec` 值的旧全站记录，但不能据此确认退站。`history` 要求明确的 `exited_to_platform=true`。跨局还核对站点、模式、预设、角色顺序及模块、声音状态、轮询和超时。包版本、装备和窗口状态仍需人工核对。旧日志缺字段可用 `summarize_benchmark.py` 查看。

`accepted` 表示通过当前模式的证据检查。计时局还要核对可比条件，诊断局单列。失败时按 `reasons` 补证，不计算差值。`hud` 只统计候选局，差值为候选减基线。给出基线时按以下顺序建议操作。

1. 默认组内任一候选局比基线慢 5 秒及以上时提示 `rollback`，列出 `rollback_ids`，由人复核并决定是否回退。
2. `inspect_ids` 标记 ERROR、诊断告警、HUD 异常、路线失败或过期、重击起止计数不一致的局，提示 `inspect`。重新锚定 HUD 会直接阻断验收。
3. 源码证据缺损时提示 `inspect`，与基线源码相同的复测提示 `same_source`。其他候选不足两局或中位差不超过轮询间隔时提示 `repeat`。其余按中位数给出 `candidate` 或 `keep_baseline`。

`review` 与 `history` 用实际加载顺序的角色类名、源码 SHA-256 和可用的版本号计算 `source_id`。单上行要有四条，全站按上行、下行顺序核对八条。相同版本号下改过源码也会分组。摘要来自任务结束时的文件，仍需确认运行期间未替换文件。

- 多组看 `source_groups` 内的 `run_ids` 和各自统计。多组时 `review` 不返回混合的顶层 `hud`，有基线时建议为 `per_source`，保留逐局差值和所有触发回退的 ID。`--baseline` 指定的记录不计入候选中位数。要统计基线本身的多次重复成绩，另用不带基线的 `review` 传入这些 ID。
- `history` 多组时顶层 `stats` 为空，Markdown 展示最新局所在组的中位数及各组 HUD。逐局差值仍按前一局或 `--vs-first` 对照。
- `unverified_source_ids` 标出缺失、顺序不符或摘要不完整的记录。与已记录源码的样本一起查询时，证据不足的局各自单列。全部计时记录都没有 `sources` 时保留旧统计，不能据此认定同版或直接选版。

退出码 0 表示命令完成，仍要看建议。2 表示参数、文件、服务或状态检查失败。3 表示仍需续查。4 表示运行失败或证据未通过。脚本不自动重投、安装或回滚。

## 单次委派和诊断复盘

预检不带 `--execute`。从返回的 plan_id、pid 和 latest_id 生成一次性委派参数，空记录用点号。沿用本次确认的站点和上下行参数。下面的数组由执行者使用一次，父 Agent 不再执行。

```powershell
$job = @('submit','--mode','upper','--station','11','--upper','6','--upper-roster','角色一','角色二','角色三','角色四')
$ready = & $ProjectPython $flow --project $ProjectRoot --cli $McpCli @job | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $ready.state -ne 'ready' -or $ready.submitted -ne $false -or !$ready.pid -or !$ready.latest_id -or !$ready.plan_id) { throw 'Preflight failed' }
$once = $job + @('--expected-pid', $ready.pid, '--expected-latest', $ready.latest_id, '--expected-plan', $ready.plan_id, '--execute')
```

实例、站点、行线、绑定或实现变化，或已有新记录时，回到 guide 核查。预检保护不能代替唯一提交人，也不能保证并发互斥。收到 ID 后用 `resume ID`，不靠轮询日志末行判断完成。状态仍在运行即使已经有退站文字也要等终态，最后核对站台和恢复状态。

对临时屏蔽技能、强制触发分支或改变采样条件的实验单独运行 `review ID --diagnostic`。脚本也会识别 `BENCH_DIAGNOSTIC=True` 和历史的 `BENCH6 diagnostic mask Q`。没有标记时由 Agent 主动指定。诊断局仍检查成功、退站和证据，排除于速度统计和回退投票之外，不能用作比较基线。`accepted` 表示证据通过校验，不代表提速或可以发布。单场授权在完成一场后结束，即使建议重复也不自动重跑。

队伍 6 复盘先看 `handoff` 的白闪时长、补等、稳定满标和无 Q 消耗或超时次数。未采到白闪不能推断它在何时出现。区分调用次数、发键、实际释放、跳字、资源消耗与切人确认。用同一时间轴对齐日志和裁剪帧。旧实验中满标可早于第三段命中，松手后仍有尾伤。不要把一组角色的时间阈值推广给其他队伍。

## 旧版第 12 站双队计时

上行 entry_sec 从进入 fight_station 开始，下行从确认切线开始，均到首次 combat_once。进场包含识别和寻路重试。全站 elapsed_sec 只累计各半场战斗调用，单上行原有 elapsed_sec 包含确认切线。MCP 总时间还包含编队和加载。

全站下行 settlement_sec 从最后一次战斗调用返回到宿主确认清站。settlement_hud 取清站后两帧一致的倒计时，须在战斗末次采样后 0 到 10 秒内。缺失或不一致时留空并核对画面。它不覆盖 hud_last，也不参与历史速度比较。比较时分开列出上下行和进场差值，勿将上行波动或下行寻路耗时计入换轴收益。

### 全站退站

新版全站脚本在确认两场战斗和清站之后调用宿主 exit_run，结束本轮行程。不得用它放弃已有挑战。连续两帧看到队伍 HUD、无站内行线及波次、无准备页及路线图才记录 exited_to_platform 为真。未确认时报错，核实终态和空闲后查看现场，禁止自动重投。历史全站记录缺退站证据时可按[离线验收规则](#3-离线验收与多轮比较)复盘，单列未确认项。

exit_sec 从开始结束行程起算，包含退站复核。MCP 总时长包含退站。比较旧版时另列扣除 exit_sec 的时长。战斗末帧、清站双帧读数和退站分开记录。转向索敌日志中的 4.5 秒是预算，须对齐实际退出时间及成绩弹窗或切线证据。

## 焦点监测与收尾

单路、单半场和全站共用此流程。先运行 `doctor live`，确保编排技能包含 `mcp_focus.py`、`mcp_config.py` 和 `mcp_close.py`。预检核对 HTGame.exe 与 MCP 的输入权限。保留启动回执的 `started`、PID、`protected_configs`。单路启动没有双半场参数，`settings_applied=false` 属正常情况。

`lane` 和 `submit` 在临时任务中核对监测模块摘要，覆盖任务主体并沿用宿主的输入逻辑。运行时保持游戏在后台。监测启动失败时停止本次任务，先查原 ID。直接提交旧脚本不会自动监测。`resume` 确认终态和空闲后返回 `focus`，也可在关服后将 `$run` 设为原 ID 只读复盘。

```powershell
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli focus $run
```

多局可用 `& $ProjectPython $flow --project $ProjectRoot --cli $McpCli review $run1 $run2 --with-focus`。只对指定的运行记录调用本地 `focus-report`，读每局 `focus` 和汇总 `focus_ids`。不带该选项时无需编排脚本。

`activations` 和 `posted` 分别表示激活消息调用数和成功投递数。`foreground_evidence` 为 `event_only`、`sample_only`、`event_and_sample`、`none` 时依次表示只有事件、只有采样命中、两者都有、采样和事件均未命中。只有采样命中时无法确定切换时刻。任何命中都不能直接证明脚本导致切换。无记录、旧版缺分类或未有效观测归为 `unknown`。`other_events` 是其他窗口的切换。未模拟打字时不评价丢键。成绩和焦点分别验收，不为补记录重打。

先核实最终画面、终态和空闲。仅本轮新启且独占的服务可关闭。核对 `$job.pid` 与启动 PID 一致，`$job.run_id` 仍是最新记录。复用他人服务时跳过此步。多轮只在最后一局收尾。

```powershell
& $ProjectPython @online close --expected-pid $job.pid --expected-latest $job.run_id
```

普通终端可以发起收尾。若启动时已提升，编排工具自动交给已授权的高权限 ok-use，不弹 UAC。确认 `closed=true`、`launcher_elevated` 与 `closer_elevated` 一致，保护清单逐项为 `restored` 或 `unchanged`。只还原启动时已存在的 `devices.json` 和 `TracklessRealmTask.json` 中已知的初始化改动。遇到冲突保留备份，核对用户变更。回执不明先查 guide 和配置，不重发关闭命令。
