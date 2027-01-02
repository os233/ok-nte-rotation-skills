# 测轴和验轴操作

- 只读已有记录，直接去[三路复盘](#三路终点站)、[双半场验收](#3-离线验收与多轮比较)或[历史对比](history.md)。离线命令只访问本机文件。缺编排工具时先做不依赖它的检查。
- 需要实机时，先按 [SKILL.md](../SKILL.md) 核实授权、占用和配置，优先使用下文的[统一测轴入口](#统一测轴入口)，兼容入口见[单路](#单路测轴)或[双半场](#1-预检和单次提交)。服务只按需[启动](#显式启动测轴服务)。已拿到 ID 时直接续查，禁止重投。

## 统一测轴入口

`workflow.py run` + `scripts/run_benchmark.py` 是 10 / 11 / 12 层共用的单一测轴入口（默认 `--station 12 --scope single --lane upper`；传 `--scope all` 时 10/11 层自动双半场、12 层自动三路）。

1. **自动进图**：从站台出发时复用插件 `ensure_route_panel(ROUTE_SPECIAL)` 自动找幽灵号乘务员按 F 打开路线图并选中目标层（必要时回退节点点击）；若停在其他层准备页会先关闭再重进；已在站内默认拒绝退出，仅在获用户明确授权时传 `--allow-leave-station`（无需重启 MCP）。
2. **先扫当前行已有 4 槽**：连续两帧逐槽匹配指定预设对应的四人名单——一致就跳过套队（`formation_action=matched_existing`）；不一致或缺人就套用指定预设队伍（`applied_preset_<N>`）。若 12 层未重置时游戏锁定不允许改队，安全报错中止且**绝不擅自重置**。
3. **缺头像自动导向 `prepare`**：预检先核对指定预设 4 槽角色和头像特征，缺项时退出码 2 返回 `next="prepare"` 和 `missing_slots`。
4. **角色中心自动配轴（零改 `db.json`）**：优先级为显式 `--rotation` → `TracklessRealmTask.json` 已绑定的预设方案（错序/空 `char_id` 走内存覆盖，不一致直接报错）→ 原生 `auto_match_team` → 静态 AST 匹配角色中心唯一方案（含 `auto_match_team=false` 与工坊空 `char_id`）→ 个人默认实现。仅多套候选冲突时列出 `candidates` 停下。
5. **CLI 默认不重置 vs A/B 测轴重置规范**：CLI 默认不重置以保护已有进度；已有保存成绩时默认不重置直接进战并持续采样 `read_station_timer()`（注意：Run #6 实测宿主 `handle_confirm_dialog()` 会在不重置复跑结束时自动点击覆盖确认弹窗）。做第 12 站单路 A/B 测轴时，推荐每局显式传 `--reset-lane <目标路>`（单路约 4.5s、统一使用精确游戏保存分且无弹窗冲突）；首次存在跨路角色/弧盘/空幕占用时传 `--reset-lane all` 或重复 `--reset-lane`，于备队与开战前集中逐路双帧核对确认框并前置清空所有授权且非空的路线（单路与 `--scope all` 均支持；10/11 双半场拒绝 `--reset-lane`）。遇占用弹窗时双帧确认后立即中止（`RoundAbort: station loadout conflict`），绝不代点弹窗「重置并继续挑战」。
6. **12 层测轴结束后自动「结束行程」回到站台**：读取并打印 `TERMINAL after=...` 后，脚本保留最后出战行线并临时将 `_settlement_verified=False`，调用宿主 `exit_run()` 关闭准备页 → 交互浮游小姐点击「结束行程」 → 双帧复核站台 HUD（无行线、无波次、无准备页与路线图且队伍 HUD 可见），回执写入 `exited_to_platform=true` 与 `exit_sec`。旧日志缺少退出字段时复盘仍向后兼容；新运行显式为 `false` 时 `review` 会列入 `inspect_ids`、`resume` 判 `accepted=false`。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
# 默认第 12 层上行单路（preset 2）
$one = @('run', '--preset', '2', '--roster', '零', '九原', '浔', '娜娜莉')
$check = & $ProjectPython @online @one | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $check.state -ne 'ready') { throw '预检未通过' }
$job = & $ProjectPython @online @one --execute --expected-pid $check.pid --expected-latest $check.latest_id --expected-plan $check.plan_id | ConvertFrom-Json
& $ProjectPython @online resume $job.run_id
```

## 编队与退站边界

- 终点站使用 `run --formation-policy verify-only` 核对现场四槽。四槽不符或无法确认时中止，重置前失败会保留原成绩。重置后重新核对，发现变化即中止。该模式禁止重置本轮不挑战的行线。
- 默认 `apply-if-needed` 保留按需套用预设的流程。确认执行时沿用同一预检参数，编队策略变更需要重新预检。
- 统一入口只有计划带 `--allow-leave-station` 才能退出任务开始前已在的站点。旧环境变量仅由兼容入口读取。任务完成后按统一入口的流程结算并退站。
- `terminal` 与 `resume` 采用同一测轴证据标准。免重置复跑需要有效 HUD 计时，超时可作为有效样本单独判定。占用冲突按原运行 ID 核对已清除路线和入场状态。

## 设置路径

示例从 ok-nte 宿主根目录运行。将 `$SkillRoot` 设为测轴技能目录，`$McpCli` 设为可信编排技能的 `scripts/mcp_cli.py` 路径。纯离线的 `prepare`、`review`、`history`、`terminal-plan` 无需设置 `$McpCli`。使用 Python 3.12，实机须用宿主解释器。

```powershell
$ProjectRoot = (Get-Location).Path
$ProjectPython = Join-Path $ProjectRoot '.venv/Scripts/python.exe'
$flow = Join-Path $SkillRoot 'scripts/workflow.py'
```

`$run`、`$base` 等变量只填已核实的原运行 ID。示例里的站点、预设、路线和时间仅示范参数，按已确认的目标替换。只读日志时不要执行启动、登录、预热、预检或提交命令。

双半场先在大世界切队之前按[头像与练度准备](prepare.md)列出缺项。普通 `submit` 预检返回 `next=prepare` 时也走此流程。清单不代表游戏授权。已提交或回执不明时只查原记录。

## Skyreach 0.8.0 日常推荐路径

**管理员游戏走项目本地管理员 MCP 通道。** 主会话派单不附带 `pc` 窗口绑定（任务级 `pc` 仅面向非提权窗口）；实机预检与单次挑战直接复用已核实的在线管理员 MCP，离线且获授权时按 `admin_mcp/start_admin_mcp` 拉起同项目服务。

1. **按是否触发 MCP 写入或改配置三档分流**：
   - **纯离线复盘 / 纯只读诊断**（不触发 `warmup`、不调用 `run`/`submit`/`lane` 预检、不跑 `run-task`/`run-code`）：派给项目新会话，不带 `pc`，使用 `work="read"`、`dispatch="confirm"`，严禁在项目目录创建或修改任何文件。
   - **实机测轴（默认，会触发 `warmup` / `run` / `submit` / `lane` / `--execute`）**：外部管理员 MCP 在取帧预检和实机运行时**必然向 `.gitignore` 忽略的 `logs/mcp/` 写入运行产物**（`logs/mcp/observations/*.png`、`logs/mcp/<run_id>/{status.json,run.log,benchmark.json}`）。若使用 `work="read"`，Skyreach 注入的 `Do not change, create or delete files of the project` 系统约束会与这些运行留痕冲突并导致严格执行器在开战前暂停。**日常实机测轴推荐改用串行 `work="edit"` + 显式传入已核实的当前本地 `branch`**（如 `branch="dev"`；不传 `parallel` 和 `merge="hold"`，无并发占用时留在真实本地目录、不建 Git worktree，保留 `.venv`、`launch_mcp.py`、`ok_import`、`logs/mcp` 与新会话私有网关 `admin_mcp`），使用 `dispatch="confirm"`、不带 `pc`，每次派单、追加、续派、重试均逐次确认；并在任务卡内写死**业务禁改边界**：严禁创建、修改或删除任何 Git 跟踪文件、`user_data/custom_chars/db.json`、`user_data/backups/*`、`configs/*`、插件或 Skill 源码，不改变 `git status -sb`、不切分支、不提交；明确允许已核实的外部管理员 MCP 在 `logs/mcp/` 下写入本次观测与运行产物且收尾保留勿删。第 12 站三路单路优先用 `run`（或兼容 `lane`）内存判轴（必要时传 `--rotation`），零改配置即可单卡闭环。
   - **明确授权持久化改配置**（如为日常 GUI 永久改写 `db.json`）：绝不混入 `work="read"`；同样走串行 `work="edit"` 并显式传入已核实的当前本地 `branch`（如 `branch="dev"`），或在测轴卡前独立完成。MCP 在线时改 `db.json` 必须通过运行中进程的 `CustomCharManager` 同步内存缓存与磁盘。
2. 先查本轮原记录，有 ID 只续查，回执不明禁止补投。用宿主解释器依次执行编排 CLI 的 `guide --skyreach`、`preflight --check-mcp --target-exe HTGame.exe`、`assert-idle --check-mcp`。核对项目、PID、启动时间、目标、输入权限和独占。优先复用在线空闲的管理员 MCP，外部 `start_receipt=mismatch` 实例不关闭、不重启。占用或归属不明时停查。
3. 仅确认无合适在线服务且获准启动时，按编排 Skill 使用 `admin_mcp/start_admin_mcp`，传 `config="src.config:config"`，由用户本人在 Skyreach 单次确认。缺工具、拒绝、失败或结果不明即停，不用下文的普通启动命令兜底。上线后重做第 2 步。
4. **核对用户亲自确认的测轴卡。** 串行 `work="edit"` 仅用于避开 Skyreach 只读系统文案与 `logs/mcp/` 运行留痕的冲突，不授予修改项目源码、用户配置或 `db.json` 的权限；实机操作与零改配置边界以卡内明示授权为准。外部管理员 MCP 在 `.gitignore` 忽略的 `logs/mcp/` 下写入观测截图、`status.json`、`run.log` 和 `benchmark.json` 属于正常执行证据，不视为修改项目文件，收尾须保留勿删。若收到的却是 `work="read"` 实测卡且存在只读零创建冲突，不强行绕过，停在提交前并回报改用串行 `work="edit"` + 本地 `branch` 确认卡。普通派单、仅批准 `start_admin_mcp` 或纯只读诊断卡均不授权取帧、输入、挑战、退站、重置或改队；纯诊断卡只做指定的只读检查后回报，不运行会取帧的测轴预检。
5. 卡内须明确站点、行线、四槽名单、轴版本、仅执行 1 次、退站或不重置以及允许外部 MCP 写 `logs/mcp/` 但禁改源码/配置/`db.json` 等边界。第 2 步三项检查通过，且目标窗口、原编队和所需操作符合卡内范围时，直接通过已核实的管理员 MCP 预检与单次提交，不要因 `logs/mcp/` 运行产物中止提交。范围缺失、环境或预检不符，或需未授权操作（如重置成绩、改 `db.json` 或加跑）时，停止并回报。
6. 推荐用[统一测轴入口](#统一测轴入口) `workflow.py run`（兼容旧双半场 `workflow.py submit --mode upper` 与旧三路 `workflow.py lane --lane ...`）。预检通过且计划和四槽与卡内一致后加 `--execute`，绑定原 `--expected-plan`、`--expected-pid`、`--expected-latest` 只投一次。用 `resume` [按 ID 续查](#2-按-id-续查)（会自动识别 12 层单路/全站三路与双半场），双半场终态后用 `summarize_benchmark.py` 汇总并按[编队收尾](#编队收尾)分项核验，三路用 `terminal`/`focus` 复盘。

## 单路测轴

用 `lane` 单独测限时第 12 站的上行（upper）、中行（middle）或下行（lower）。指定一路无需先通关其他路线。每次只跑一局，完成后留在准备页。采用游戏已保存的四人，不套用预设，不自动换装、不按 X、不花羽毛、不领赏。判轴优先级为：显式 `--rotation <方案名>` → 宿主已启用的完整自动匹配或有效角色默认 → 静态 AST 按角色身份在内存匹配唯一已安装方案（多候选时优先用本路在 `configs/TracklessRealmTask.json` 已配置的绑定消歧；仍有歧义或无匹配时退出码 2 并返回含 `candidates`、`auto_match_team`、`configured_lane_binding` 的结构化 JSON，不盲猜、不改盘）。内存判轴在战斗加载时仍强制调用 `identify_char` 实识别四格 HUD 头像并逐槽校验源码哈希，全程不修改 `db.json`。记录现有被动增益，比较时保持相同条件。

1. 核对用户授权、当前游戏槽序、角色头像特征、目标插件和窗口。缺少头像特征会在重置前停止。`lane_plugin` 会检查插件清单的三段式版本号和源码中的 `_challenge_terminal_line` 入口。仅有版本号不足以确认兼容。升级插件后确认 MCP 实际加载版本。不要用满星成绩做未授权的试跑。重置会清除本路旧成绩，后续失败不会自动恢复。
2. 从简中路线图或终点站准备页开始。按[启动说明](#显式启动测轴服务)核实独占 MCP。单路冷启动用 `start --mode lane --check-only` 检查权限，不传站号或预设。提交时才把计划写入临时任务，不依赖旧双半场环境变量。下面这一步会联机预检中行，尚未提交挑战（需要显式指定内存方案时追加 `'--rotation', '方案名'`）。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
$one = @('lane', '--lane', 'middle', '--roster', '零', '九原', '浔', '娜娜莉')
# 多候选歧义或要锁定特定已安装方案时，在内存指定（不改 db.json）：
# $one += @('--rotation', '轨外11上行 零九浔娜', '--roster-version', '1.0.0')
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
2. **套队前后只比占位。** 未指定下行预设时，`lower_avatar_slots_before` 在已打开的准备页上只读采一帧，无额外点击。`lower_avatar_slots` 仍为套队后、进战前在同一帧检出头像的位置（1–4），首帧全空才重查一次。`[]` 表示该帧未检出头像，缺采样为 `null`。例如 `[1, 2, 3, 4]` 变为 `[1, 2, 4]` 表示第三格不再检出头像。
3. `lower_avatar_slots_changed` 比较位置，`lower_avatar_count_decreased` 比较检出数量。同人数换位仅前者为真，旧记录等缺任一帧时两者均为 `null`。`review` 的 `formation_review` 分列 `changed_ids`、`decreased_ids` 和 `unknown_ids`。`formation_review_ids` 保留所有上行局，包括占位相同、指定下行预设或证据不足的局。失败也可能已经换人。任务终态、服务空闲、`exited_to_platform`、本机配置恢复和站内编队恢复分别验收。
4. **退站后重开核验身份需明确授权。** 脚本默认不增加退站后点击，`post_exit_identity=unverified`。即使四格都有头像，也不能证明角色、顺序或保存结果。获准后重开同站准备页，按原图逐格核对两行。另获恢复授权才可调整，退出编辑页后须重开准备页再比。第 10 站曾在编辑页八格全部匹配，重开后下行第三格仍为空。多轮保留首轮原图和最终画面。若未保留、证据不足或用户叫停，报告残留槽位或未核实项。不得为保存编队另开挑战、打下行、重置成绩或覆盖游戏预设。

## 显式启动测轴服务

Skyreach 项目派单走[日常推荐路径](#skyreach-080-日常推荐路径)，跳过本节启动命令。仅在其他获准环境使用下方命令。离线时按提示检查 GUI 的 MCP 开关、隔离配置和开发版 Admin 快捷方式的虚拟环境、入口与起始目录。未确认归属、权限或旧启动恢复时不启动或接管。已有服务需核对项目、PID、启动时间、最新记录、在线空闲和实际游戏窗口，外部 GUI 不凭旧回执关闭。

普通 GUI 服务可直接按下方双半场预检确认计划。任务按本次计划取站点、上行和下行，不回写服务环境。显式启动参数有冲突时会在游戏操作前停止，包括计划指定下行但服务显式留空的情况。单上行须关闭常驻自动战斗，禁止放弃已有挑战，转下行时自动退出。回执不明只查原 ID。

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

汇总跳过 `--- Logging error ---` 到 `Arguments:` 的日志写入异常块，遇下一条正常时间戳提前恢复统计。块内源码与 `Message:` 可能重复原事件，原始日志保留供排查。真实任务 ERROR 和 WARNING 仍计入 `issues`。

每局 `diagnostics.alerts` 统计 `input_access_denied`、`capture_unsupported`、`switch_timeout`、`revive_prompt` 与 `other_death_marker` 日志行。重复报错行不等于独立故障次数。`diagnostics.switches` 汇总血条变化和槽位回退确认次数。以上告警进入 `inspect_ids`，`accepted` 只说明验收证据满足要求。必须结合 `log_available`、通关和退站结果判断。

## 单次上行交接诊断

**专项扩展。** 本节 `skyreach-upper` 和下节 `submit_upper11` 仅在用户明确限定 Skyreach 主会话原生直连，且已部署定制 Skyreach 构建、支持扩展的新版 ok-script 与可信签名器时适用。限定直连而缺条件就停止，不切换提交路径。日常项目派单直接走[标准预检](#1-预检和单次提交)。

先核对本轮进度。已有明确归属的 `run_id` 就[按 ID 续查](#2-按-id-续查)，即使服务已空闲也不要补投。编排明确拦截时返回 `blocked` 和 `submitted=false`，先查交接条件。投递后超时、回执矛盾或 `submitted=null` 时只查原记录。若有 `candidate_run_id`，用编排工具 `recover --run-id ID` 核对归属。只有提交前的记录 ID 时用 `recover --after ID` 找候选。点号表示之前没有记录，不能用作查询 ID。候选未确认归属前不再投递。

本轮尚未投递且允许在线只读检查时，复用同一项目的在线服务及现有连接。用本轮 `guide --skyreach` 成功结果核对项目、服务 PID、启动时间、目标游戏 PID、权限和独占。缺项、记录待查或实例不一致就停止。原生连接回执和调用批准需分别核对，连接成功不授予取帧、输入、开战或退站权限。

当原生任务入口仅接受 `run_task(file_path)` 时，以下示例只诊断一次上行。按[设置路径](#设置路径)设置变量，`$guide` 为本轮已核实的结果，`$connectedPid` 来自本轮原生连接回执，缺该证据时省略 `--connected-pid`。按本轮已审查的轴包填写四槽实现，不能从待核配置反推目标。

```powershell
if ($guide.state -ne 'idle' -or $guide.next -ne 'verify_window_and_preflight' -or
    -not $guide.PSObject.Properties['latest_record']) { throw '核对本轮服务和原记录' }
$latest = if ($null -eq $guide.latest_record) { '.' } else { $guide.latest_record.run_id }
$stamp = $guide.process_start_time.ToString('R', [cultureinfo]::InvariantCulture)
$checkUpper = @('skyreach-upper', '--station', '11', '--upper', '2',
    '--upper-roster', '零', '九原', '浔', '娜娜莉', '--upper-version', '1.0.0',
    '--expected-impl', 'external:zjhn11/zero', 'external:zjhn11/jiuyuan',
    'external:zjhn11/hotori', 'external:zjhn11/nanally',
    '--expected-pid', $guide.pid, '--expected-start', $stamp, '--expected-latest', $latest,
    '--game-pid', $guide.input_permissions.target_pid, '--connected-pid', $connectedPid)
& $ProjectPython -B -X utf8 $flow --project $ProjectRoot --cli $McpCli @checkUpper
```

- 退出码 2 表示交接未核实。按错误核对原连接、权限、最新记录、绑定和头像，不刷新参数自动重试。退出码 3 表示只读计划校验通过，但原生路径仍受阻。核对 `sources`、`portraits` 和插件哈希。`diagnostic_id` 不能用于 `--expected-plan`。
- `--native-call` 仅记录本轮原生调用的确认情况，默认 `unknown`。只按真实回执填写 `denied` 或 `approved`，拒绝即停。它和 `--connected-pid` 都不授予权限。即使两项齐全，文件路径接口也无法单独完成计划绑定、监测和投递前复核。不要重连、导出临时文件、发送代码或换通道代投。
- 原生直连需提供受确认的单次上行入口，能在可信端绑定并复核同一计划、实例、最新记录、独占及新帧，套用四槽校验和监测，仅投递一次并返回运行 ID。一次提交只用一种获准路径。收到新 ID 仅表示已提交，入战、上行完成、进入下行及退站都要另核实。

### 限时第 11 站原生单次提交

只读诊断继续使用上面的 `skyreach-upper`，不取帧、不投递，成功核对本地计划仍返回 3。原生仅有通用工具时保持 `guarded_upper_submission` 缺失。出现 `native_tool=submit_upper11` 只证明服务声明了能力，仍缺 `trusted_single_call_approval`。锁定版服务默认不挂载。带扩展的开发版可用同一原生会话的只读 `inspect_upper11` 获取计划，见[原生调用与隔离验收](upper11-native.md)。主会话必须核对编排 Skill 中的可信接入条件和本轮原生发现结果。

1. 逐项核实本轮服务与游戏身份、输入权限、独占、最新记录、无未明投递。另获窗口授权后检查当前站点、进度、原编队、可退站条件及恢复点。常驻自动战斗和全局固定队必须关闭。核对安装插件 1.0.21（5899E877…CFE3B69）、预设 2、上行零九原浔娜娜莉四槽头像、实现 ID、类、版本 1.0.0 和 SHA256。仅允许经审核的 zjhn11。
2. 发现、连接和本轮工具调用分别核权。由用户在原生界面确认本次取帧、输入、一次第 11 站上行及转下行立即退站。只向可信专用工具传本轮 `diagnostic_id`。禁止发送代码或路径。宿主在批准、取帧、排队、开战前复核，准入窗口 30 秒，超时停止。任何未知回执只查原记录，不刷新参数补投。
3. `submitted=true` 加新 `run_id` 仅证明入队。用 `resume ID` 查终态，核对同 ID 的 status.json、run.log、benchmark.json 摘要及焦点记录。分别核对插件站点调用、实际上场四槽及各角色动作、HUD 用时、上行结果、下行交接与退站。缺某角色动作证据需单列。不得打下行、重置、消费或领奖。最后核对空闲、进度、原队、绑定、插件及配置差异，按本轮恢复授权收尾。

隔离联调用宿主虚拟环境，工作目录为临时目录，模块搜索路径包含宿主根、两 Skill 的 scripts 和测轴 tests。执行 `python -B -X utf8 -m unittest tests.TestUpper11MCP upper11_integration.Integrated`。内存注册表、真实任务运行器配模拟设备、批准核验器和插件，未验证真实原生链路。

## 1. 预检和单次提交

本节只用于双半场站。`submit` 和单路的 `lane` 不加 `--execute` 时均会检查在线实例、空闲和输入权限，并调用 `warmup` 获取非缓存截图。它们不会开始挑战。请勿将这些命令用于离线检查。

先记录已验证包、候选包版本和本轮唯一变量。核实授权、窗口、路线图、槽位、装备、实现和声音开关。示例假定第 11 站已确认是双半场，使用上行预设 2，不指定下行，常驻自动战斗和全局固定队均关闭。只测上行时保持同一份 `$plan` 至本次提交结束。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
$plan = @('submit', '--mode', 'upper', '--station', '11', '--upper', '2',
          '--upper-roster', '零', '九原', '浔', '娜娜莉', '--upper-version', '1.0.0')
$check = & $ProjectPython @online @plan | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $check.state -ne 'ready' -or $check.submitted -ne $false -or !$check.pid -or !$check.latest_id -or !$check.plan_id) {
    throw '预检未通过，请核对窗口和服务'
}
$check
```

预检的 `rotations` 只列出本次出战预设已指定的方案。单上行即使传了 `--lower` 也只加载上行轴。全站分别加载上下行轴。未绑定行按头像识别，启用自动匹配时需有完整角色 ID 才能命中整队。临时任务不继承日常领奖或补给设置。配置变化后重新核对预检结果。

将示例名换为角色中心的唯一名称或 ID，按 HUD 槽序填写。全站另传 --lower-roster 和下行四人。显式绑定的四个角色 ID 齐全时可以省略该行名单。未绑定、工坊空角色槽和终点站必须提供名单。示例只描述已核实的目标，不能由编号推断阵容。

此例用本轮参数指定第 11 站上行预设 2。普通 GUI MCP 无需为此重启，已有显式服务参数必须与本轮一致。核对 teams 中的 ZeroUpper11、JiuyuanUpper11、HotoriUpper11、NanallyUpper11 和每槽 SHA-256。按需用 --upper-version、--lower-version 或单路 --roster-version 指定版本，要求四槽均有对应版本与显式或自动匹配实现。未指定时允许可核实的角色默认实现。缺少角色特征、源码、唯一实现类或指定版本证据时停止。核对 selections 中绑定和覆盖项，勿将默认轴计作指定版本。

核对回执中的站号、预设、PID、`latest_id` 和目标窗口。没有上次记录时 `latest_id` 返回点号，原样传入。预检读取本地配置并核对服务在线、空闲及 PID 一致性，无法看到进程内全部设置。仅在另有全站授权时才用 `--mode full` 重新预检。单上行补下行阵容时也要传对应的 `--lower`。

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
