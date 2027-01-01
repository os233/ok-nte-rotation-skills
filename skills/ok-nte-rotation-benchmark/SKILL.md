---
name: ok-nte-rotation-benchmark
description: 测轴前检查预设队伍的头像与练度档案，按缺项合并切队、补录与复扫。用于三路终点站单独测上行、中行或下行、预设检查、分路成绩与补给中断复盘、测轴、验轴、显式启动测轴服务、排查切人超时与死亡标记、预检、按运行 ID 续查和多轮复盘。在 ok-nte 轨外之境进行单半场 A/B 测轴（run_upper_benchmark.py）与全站双半场验收（run_full_station_benchmark.py），采样 HUD 倒计时，汇总 MCP 日志并对比外置轴改动前后的耗时、角色动作和严格路线。也适用于只读复盘已有运行、历次验轴对比、连站 NPC 寻路耗时对比、自动诊断进场慢、隐藏 HUD 转场、结算与退站耗时。
---

# 轨外之境测轴与终点站复盘

**先分清站型。** 新版限时第 12 站分三路独立结算，先用 [终点站预检与复盘](references/workflow.md#三路终点站) 的 `terminal-plan` 核对待打路线。`terminal` 只读原 ID，区分成绩、战斗调用、任务总耗时与补给余额差。下文的 `upper` 和 `full` 只用于已核实的双半场站点，旧第 12 站的双半场记录仍可用 `history` 查。三路实战走宿主轨外之境插件，未授权不重置、不兑换。

## 终点站单路实战

用户只测一路时，按[单路测轴](references/workflow.md#单路测轴)使用 `lane`，`--lane` 只选 `upper`、`middle`、`lower` 中的一个。从限时路线图或终点站准备页进入，沿用该行现有四人和角色中心的绑定，只挑战一次。不要使用下面的双半场入口。已有成绩默认跳过，单路重置必须明确获准。入口不会改预设、买补给或补打其他行。续查按回执给出的 `resume ID --lane ...` 进行。

## 双半场测轴

用 `run_upper_benchmark.py` 迭代上行轴，严格确认转入下行后默认退回站台。用 `run_full_station_benchmark.py` 连打上下行，确认清站后结束行程并复核回到站台。全站运行包含退站操作，启动前确认用户允许结束本轮行程。

只读复盘先按[记录类型选入口](README.md#已有记录怎么查)。双半场按第 1 步设置路径后直接到第 5 步。安装、改队、提权和游戏输入须在用户授权范围内，仅通过可见 UI、截图、OCR 和普通键鼠交互。不要输出令牌、账号、本机路径或原始截图。

用户说“继续”“上次哪里慢”“按队伍迭代”时，先查[队伍经验库](../ok-nte-rotation-library/SKILL.md)。先分清历史参考、已安装版、候选父版和回退目标。若暂停实测，只读旧日志，不开服务。用户没有提供 ID 时按本机记录的站点、角色类、版本证据和时间核对，存在多个可能时列出候选。

## 同一计划只核对一次业务决定

编排层、测轴和插件共用主会话的当次决定。准备、已获准的只读预检、按原 ID 查进度、证据归集和已授权的无冲突临时恢复静默进行。成功统一报告，受阻合并说明原因、影响和最小选择。保留各阶段记录。

1. 先排除已有提交、待定请求和旧回执。已有 ID 只续查。被拒即停，超时或结果不明先查原请求，不重新申请或补投。仅诊断、无可信入口、连接未核实或预检未通过时不问是否开战。
2. 限时第 11 站只读诊断的 `business_review.summary` 是供主会话核对的单条摘要。`if_needed_once_per_plan` 只标识计划。在本轮同一用户、会话、任务和目标内合并重复摘要。已有明确、可核实、未过期、未消费、与该计划完全一致的当次许可时不再问。仅在确需用户决定时一次列出站点、行线、预设、四槽、轴版本、次数、结束方式和影响。原生确认已完整承载该决定时不另加聊天确认。
3. 身份、服务实例、游戏目标、最新记录、计划或次数变化即作废。不得跨轮保存批准，摘要、诊断 ID、客户端报告和预检均不授予权限。保留桌面独立授权、原生逐次确认、可信核销、独占、新帧、四槽和防重放校验。只读检查不取帧，常规 `submit` 不能替代受控入口。
4. 一次上行不含额外开战、下行、连站、重置、领奖或消耗。未获准的改队、配置变更、前台接管和成绩覆盖均须停下。恢复前核实本轮归属及临时值，冲突不覆盖。

## 从愿望选入口

- “连站换站耗时”“NPC 寻路对比”用 [`itinerary` 命令](references/history.md#连站数据与单站数据)。只读本机日志，需要可信的编排脚本。
- “和上次比”“最近几局哪里慢”“只复盘”默认只读。查旧版第 12 站双半场时可用 `workflow.py --project . history --latest 2 --station 12 --upper 2 --lower 6`，按实际条件替换参数。需要趋势就取用户指定局数。已知 ID 时按旧到新传入，少于两局只报单局证据。详见[历次验轴与六轮案例](references/history.md)。
- “按上次基线继续改，派 CodeBuddy 跑一局”先从已有证据核实队伍、包版本和可用次数。给出可证伪的预期及反例，修改前先复现。预检后仅委派一次。结束按 ID 执行 resume、核验可见结果与还原，随后用原始基线和本局 ID 做 history。首次执行没有命中目标分支时保留未覆盖项，不自动加跑。
- “暂停任务，沉淀技能”只回放日志和做离线测试。对版本、额外实跑、提权、推送等未授权动作不作推断。已有明确范围无需反复确认。

单测上行要分别验收退站、编队和本机配置。上行套队后可能只移走下行一名角色。[编队收尾](references/workflow.md#编队收尾)要求记录槽位，并区分编辑页和重新进入后的结果。不要为保存编队额外开战。

## 一句话验收

用户指定现有轴时先确认实际加载版本，不装最新候选。交给 CodeBuddy 时先预检，按[单次委派和诊断复盘](references/workflow.md#单次委派和诊断复盘)锁定服务与上次记录。把普通计时、机制诊断和历史复盘分开。说明哪一条愿望已由证据验证、哪条仍缺样本。

排查长 E、漏采或尾伤时先查 `e_calls.longest` 与 `handoff`，再看对应帧。按[冷却与尾伤复盘](references/nitsa-benchmark.md#冷却与尾伤复盘)区分冷却内捕获、稳定满标、资源消耗、尾伤辅助判断与超时。更新中断时先用编排工具 `recover` 找原局，禁止用一次新跑覆盖旧证据。

## 按场景检查依赖

首次实测或环境变更时由 Agent 自动执行对应检查。用实际加载的技能路径，`$flow` 指向本技能的 `scripts/workflow.py`，`$McpCli` 指向 [MCP 编排技能](https://github.com/os233/ok-use-ok-mcp-orchestration) 的 `scripts/mcp_cli.py`。已有运行优先按 ID 续查。离线 `review` 和日志汇总只需 Python 3.12 标准库及日志。

- 在 ok-nte 根目录用项目解释器执行 `.\.venv\Scripts\python.exe $flow --project . --cli $McpCli doctor live`，检查宿主关键文件、ok-script、psutil 和 CLI 路径。缺项先确认项目和解释器。按宿主安装说明恢复依赖，有匹配的 uv.lock 时用 `uv sync --locked`。缺编排技能时按其 README 安装完整目录，核对 CLI 支持 start。
- 窗口交接还需可用的 [ok-use](https://github.com/ok-oldking/ok-use)。使用桌面脚本时用其独立解释器执行 `& $OkUsePython $flow --project . doctor desktop`，检查 ok-use 和 Pillow。新工具环境可用 `uv tool install --with Pillow ok-use`，再按上游说明配置服务。
- 仅在本地 OCR 建档时用项目解释器执行 `.\.venv\Scripts\python.exe $flow --project . doctor ocr`。桌面和 OCR 检查只查当前解释器，项目参数可用当前目录。

退出码 2 时查看 `missing` 和 `hints`，先尝试已有环境，未经授权不安装。通过只代表模块和文件可发现，仍需核对实际版本、服务、窗口和输入权限。

## 服务与提交分开

已获启动且允许启动时切换焦点的国服环境，用 `workflow.py game` 调用已授权的 ok-use。后台打开编队页、生成首次头像预览和确认后保存用[准备步骤](references/prepare.md)。只读 prepare 不执行这些动作，按缺项调用，无需重复询问已授权的常规步骤。

冷启动国服时，先读 MCP 编排技能的 `references/mcp-client.md` 中「官方启动器后台点击」。由官方启动器打开客户端，再用 [login](references/workflow.md#显式启动测轴服务) 等待登录控件并限次点击。默认后台，仅本轮获明确授权时才加 `--allow-foreground`。确认队伍 HUD 和原窗口恢复后再预检测轴服务。启动、登录与战斗分开验收。

通过工作流提交的长回执会在本轮目录保存 `benchmark.json`。复盘时和 `status.json`、`run.log` 一起保留。缺失、校验失败或旧记录遭截断时只复核原有证据，不重投。

授权启动服务时按[启动与预检](references/workflow.md#显式启动测轴服务)使用 `workflow.py start`。终点站单路用 `start --mode lane --check-only` 先检查权限，不传双半场预设。双半场仅为新进程传入测轴环境。已有服务须核对原设置。三种模式均检查全局固定队冲突，单上行另检查常驻自动战斗。纯离线复盘用 review。仅需核对服务状态时用编排工具的 guide。运行 ID 已存在时按 ID 续查。

新版工作流在单路、单半场和全站任务中自动监测焦点。游戏保持后台，`resume` 看 `focus`，离线用 `focus ID`。激活消息投递和实际前台切换分开报告。缺记录时标明未知。详见[焦点监测与收尾](references/workflow.md#焦点监测与收尾)。

复盘先查 `diagnostics.alerts`。分开报告按键拒收、捕获失败、切人超时和复活框。健康条变化与槽位识别仅表示脚本确认切换。缺日志不能当作零次。回退阈值保留 5 秒。

## 1. 离线校验

按[写轴 Skill](../ok-nte-rotation-authoring/SKILL.md)校验包。将 `$ProjectRoot` 设为 [ok-nte](https://github.com/BnanZ0/ok-nte) 宿主目录，`$ProjectPython` 为宿主解释器，`$SkillRoot` 为本 Skill 目录，`$McpCli` 为 [ok-use-ok-mcp-orchestration](https://github.com/os233/ok-use-ok-mcp-orchestration) 的 MCP CLI 脚本路径。实机命令在宿主根目录运行，离线汇总仅需标准库。

| 概念 | 含义 |
|---|---|
| 大世界编队 1–6 | 手机编队页的预设 |
| 轨外预设 1–6 | 各半场选用的游戏阵容 |
| 预设队伍 N 战斗轴 | 仅为对应游戏预设指定的四人方案 |
| 工坊 team.json 0–3 | 包内从零开始的角色 index |

双半场进站前先按[头像与练度准备](references/prepare.md)运行只读 `prepare`，复用本轮预设编号与四槽顺序。只验现成轴默认不查练度。需要采集时先记录原队，同队合并处理，首次关联头像需用户确认，换帧复扫并恢复后再预检。资料齐全就跳过采集。运行期仍须独立核对四槽和实现。

迭代已有轴时先按[写轴核查](../ok-nte-rotation-authoring/references/api_reference.md#出招核查)确定本轮预期变化及可观测分支。对照实际服务与游戏窗口权限，能截图仍可能无法发键。失败时由唯一提交人交回 ID，按编排技能查 `guide --run-id ID` 和现场，禁止父子双方各自重投。

## 2. 安装与启用

记录原外置包版本、预设战斗轴绑定、游戏编队与环境变量。安装新迭代前先备份上一已验证版本，便于回退时快速恢复。通过工坊安装或更新已审查的外置包，按游戏预设核对角色顺序和实现。

**测轴不使用全局固定队。** 单上行、全站和终点站单路预检发现全局固定队或无法确认其状态时停止。不要自动改写用户设置。

按阵容自动选轴时，预设战斗轴保持「未绑定」，核对角色中心已开启「自动匹配」、头像可识别、方案中四个角色 ID 齐全。只有实现 ID 的方案无法按阵容匹配。未命中时使用各角色自己的实现。

同一阵容有多套轴或要求指定版本时，使用兼容整队加载的插件给目标游戏预设绑定完整四人方案，按槽序验证。单上行只取上行方案，全站分别取上下行方案。先核对预检回执中的 rotations。终点站单路仅按现场头像识别，缺少头像特征时在重置前停止。

实机测轴前先在宿主手动导入[轨外之境插件（trackless_realm）](https://github.com/os233/ok-nte-trackless-realm)，离线复盘无需安装。确认限时环线和目标站已解锁，切到简中客户端的轨外之境路线图，右侧应有站点票号。单半场默认只套用上行预设，全站套用上下行两套预设。上行套队可能把下行最后一名角色移走。下行为空时停止，按[空队检查](references/workflow.md#单测上行时下行被清空)核对两队，在 start 和 submit 同时指定不重叠的下行预设。不能只凭载入超时断定空队。执行提交需配套支持 `--expected-pid` 和 `--expected-latest` 的 MCP CLI，参数不被识别时更新技能并复核原记录，禁止去掉保护重投。提交前将光标停在路线图上方空白处，避开编队头像及其悬浮区域。若首位头像核验不一致，先确认任务终态和空闲，再检查光标与预设行，不降低相似度阈值。

在实际运行目录核对 `ok_import/trackless_realm/trackless_realm.py`，源码仓库和安装副本可能不同。宿主使用 `_load_team` 而插件只覆盖 `_do_load_char` 时，只有确认六个预设均未绑定、自动匹配已启用、无固定队且有头像特征才放行。配置缺失或无法确认时先停。静态检查不证明实际匹配成功，仍须核对预设和运行时四槽 `impl_id`。任一不符先停，保留用户配置。

## 3. 提权与预检

推荐用 `workflow.py start` 明确传入双半场的站号与上行预设，全站另传下行预设。它为新服务固定设置 `ALLOW_LEAVE_STATION=0` 和 `EXIT_AFTER_UPPER=1`，受保护的任务会核对对应设置。单路启动不传双半场参数。

下表是旧版双半场脚本直接运行时的环境变量。**MCP 服务进程** 在其环境中读取设置，只改已连接的 CLI 终端不会生效。

| 变量 | 默认（单半场 / 全站） | 范围 |
| --- | ---: | --- |
| OK_NTE_BENCH_STATION | 12 | 限时环线站号 1–12，三路版须另选已确认的双半场站 |
| OK_NTE_BENCH_UPPER_TEAM | 1 / 3 | 游戏预设 1–6 |
| OK_NTE_BENCH_LOWER_TEAM | 留空 / 2 | 游戏预设 1–6，且与 OK_NTE_BENCH_UPPER_TEAM 不同 |
| OK_NTE_BENCH_COMBAT_TIMEOUT | 360 / 360 | 每半场战斗墙钟 1–600 整秒，不含准备与转场等待 |
| OK_NTE_BENCH_POLL_INTERVAL | 2.0 | HUD 采样间隔 0.3–60 秒 |
| OK_NTE_BENCH_ALLOW_LEAVE_STATION | 0 | 仅允许 0 或 1，开跑前检查已有挑战 |
| OK_NTE_BENCH_EXIT_AFTER_UPPER | 1 / 不适用 | 单半场确认进入下行线后，1 自动退回站台，0 停在下行线 |

开跑前发现站内行线默认停止。退出可能丢失进度。仅旧版直接入口在用户明确授权该次退出后才可在服务启动前设置 `OK_NTE_BENCH_ALLOW_LEAVE_STATION=1`，完成后恢复。全站 CLI `--timeout` 至少覆盖 `COMBAT_TIMEOUT * 2 + 120` 秒，另留启动余量，调高战斗预算也要调高 CLI 上限。

**单半场测轴前必须确认 GUI 常驻触发器 `AutoCombatTask` 已关闭。** 若原先启用，先临时关闭，验收结束且脱离战斗后再恢复。否则 MCP 独占任务退出后，触发器可能接管未结束的上行或下行战斗。

单半场测轴时，若上行预设会调走下行阵容的全部角色，导致下行空队，可设置 `OK_NTE_BENCH_LOWER_TEAM` 补齐下行阵容，脚本不进行下行战斗。

Q 技能演出可能暂停 HUD 倒计时，战斗墙钟仍在计时。低 DPS 或频繁开 Q 的队伍可将单半场 `OK_NTE_BENCH_COMBAT_TIMEOUT` 设为 360–600 秒。CLI 推荐 `--timeout 900`，为启动、准备和转场留足余量。全站推荐 CLI 使用 `--timeout 1200`，为准备和转场留出时间。

确认唯一窗口、实时画面和服务。已有匹配实例时直接预检。确需冷启动时先用下方命令只读检查权限，按照[测轴操作](references/workflow.md)保留实际站点、队伍等参数。返回 `start_here` 时在当前环境执行一次去掉 `--check-only` 的命令。返回 `use_authorized_elevated_launcher` 时，若本轮允许对可信项目调用已授权的 [ok-use](https://github.com/ok-oldking/ok-use)，在同一 workflow 命令去掉 `--check-only`、加 `--reuse-ok-use` 执行一次，不再就已授权步骤提问。没有可复用的服务就报告原因，不触发 UAC。不要先启动普通服务或跳过测轴预设。

```powershell
& $ProjectPython "$SkillRoot\scripts\workflow.py" --project $ProjectRoot --cli $McpCli start --check-only --mode upper --station 11 --upper 6
```

新版编排工具可先执行 `& $ProjectPython $McpCli --project $ProjectRoot guide --wait-ready 30`，已知 ID 追加 `--run-id $run`。只等待服务就绪，不自动提交。忙碌或未知时保持只读。委派时仅一人有权提交，其他人只读复核状态和业务证据。

在客户端终端分别运行以下命令。确认 `input_permissions.ready=true`、`target_pid` 与游戏窗口一致、服务空闲且没有其他任务抢输入。服务或游戏重启后重新检查。任一检查失败就停，不用试按键验证权限。

```powershell
& $ProjectPython $McpCli --project $ProjectRoot preflight --check-mcp --target-exe HTGame.exe
if ($LASTEXITCODE -ne 0) { throw 'Input preflight failed' }
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp
```

## 4. 执行测轴

按[测轴和验轴操作](references/workflow.md)使用 scripts/workflow.py。严格测轴需插件支持四槽核验。按实际槽序传入目标，核对预检返回的 teams、selections、版本及各文件 SHA-256。获授权后将原回执的 plan_id、pid、latest_id 分别传给 --expected-plan、--expected-pid、--expected-latest，加 --execute 提交一次。直接提交入口脚本缺少预检证据，会中止。保存 ID 并用 resume 续查。

上行只验证上行实战槽。全站分别验证两行并检查 station_cleared、BENCH_UPPER_* 和 BENCH_LOWER_*。终点站沿用编队，已有成绩默认跳过。重置前目标槽位证据不足则保留成绩。复盘时检查 rotation_verified，旧记录缺少预检摘要时仅用于查看成绩。

使用配套新版 MCP CLI。workflow 的 start 和 submit 预检会自动预热截图。服务已在线时也可独立执行 `& $ProjectPython $flow --project $ProjectRoot --cli $McpCli warmup`，无需改队或进入战斗。核实 PID、`capture_ready=true`、`cached=false` 和目标窗口。正式执行由 MCP 在 run-task 前复核新帧，最多尝试三次截图。失败查 guide 和窗口，不自动重投。

两种双半场入口均调用插件 `ensure_route_panel`。传送恢复条件按实际加载的插件版本核对。按条件查询单上行历史加 `--mode upper`。入战前每轮先用 `handle_buff_popup()` 处理每日增益弹窗，再走向触发点。

命令行 MCP 可能未启动 GUI 使用的声音服务。脚本尊重全局声音开关，开启时通过项目启动事件初始化运行时并等待监听线程，失败会在进站前停止。声音测轴须同时确认 `BENCH_SOUND=listening` 和 `BENCH_SOUND_ACTIONS > 0`，后者是实际执行的声音动作数，不能证明触发极限闪避。复跑应保持声音设置和窗口状态一致。

保存提交返回的 run_id。排队、运行、停止中或状态未知时禁止 ok-use 输入和抢焦点。超时不会停止任务，先用 `wait` 查询同一 ID，禁止重投。单半场脚本仅调用一次战斗，未确认转场会失败。仅在 `REACHED_LOWER_HALF=True` 后尝试自动退出，成功记录 `EXITED_TO_PLATFORM=True`，退出未确认则报错。关闭自动退出时返回 `exited_to_platform: false`。确认终态后再执行下面的空闲检查，成功后才用 ok-use 截图核对站台或行线。

```powershell
$run = '替换为本轮ID'
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp --run-id $run
```

## 5. 汇总与前后对比

优先用[离线验收与多轮比较](references/workflow.md)的 `review`。核对 `accepted`、`reasons`、`inspect_ids`，再看 `source_groups` 和 `unverified_source_ids`。多组分开读中位数和回退建议。候选与基线须同条件，每个 ID 只计一次。用 `--cli` 指定编排脚本后可给 `review` 加 `--with-focus`，按 `focus_ids` 区分前台采样、事件和缺证据的轮次。

妮夏重击、预设 5–6 和单变量回滚案例见[队伍 5 与 6 实测复盘](references/nitsa-benchmark.md)。

复盘把路线兑现与角色动作分开。查看每局 `team6` 的 Q1 零 E 次数、额外等待和后续 E，口径见[指标说明](references/metrics.md#队伍-6-连段)。版本未埋点或分支未触发时说明归因限制。遇到 `inspect_ids` 对齐错误时间、转场与退站，不凭 accepted 自动换版。

复盘先查 `run.log` 中的 `mark dead` 和主 C 动作数是否异常偏低。单上行还要检查 `HUD_TIMER_OUTLIER`，确认首尾采样可信后再比较耗时。

A/B 每轮只改一个变量，路由超时与爆发手法分版本验证。后台窗口用 `mouse_down(key="right")` 长按闪避时，mock 只能验证调用顺序和释放。高伤手法能否稳定触发，须在相同窗口状态下实机复测，对比 HUD 耗时。

一次历史实验同时调整两项后，路由过期从 2 次降至 0 次，兑现从 0 次升至 2 次，但 HUD 耗时从 228 秒增至 290 秒。两项改动对耗时的影响仍需分开验证。

将 `$run` 和 `$base` 分别设为本轮与基线的运行 ID。全站运行时，`summarize_benchmark.py` 自动输出 `upper` / `lower` 分半场统计。两轮都有完整双半场数据时，`--baseline` 还会分别列出 HUD 耗时、脚本墙钟和声音动作数的差值（本轮减基线）。

```powershell
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --baseline $base
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --log-root "$ProjectRoot\logs\mcp" --json
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --include-excerpts
```

默认仅汇总告警类别与数量。摘录仅作基础脱敏，分享前人工复查。比较资格不足时不计算差值。详见[指标口径](references/metrics.md)。

| 声音证据 | 能证明什么 |
|---|---|
| 1 全局开关开启 | 配置意图 |
| 2 `BENCH_SOUND=listening` | 监听线程在运行 |
| 3 捕获信号或匹配事件 | 音频进入识别流程 |
| 4 `BENCH_SOUND_ACTIONS > 0` | 已执行声音动作，极限闪避仍需画面验证 |

## 6. 清理和还原

即使失败也先核实终态、空闲和最终画面。只对本轮新启且独占的 MCP 按[焦点监测与收尾](references/workflow.md#焦点监测与收尾)执行受保护的 `close`。核对启动和关闭权限一致，逐项确认受保护配置已恢复或未变化。除此之外，另行复核并还原本轮临时改动的环境变量、逐角色绑定、预设战斗轴绑定、外置包和游戏编队。未授权退出挑战时保留现场并报告，不继续战斗或领奖。
