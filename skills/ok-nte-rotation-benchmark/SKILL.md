---
name: ok-nte-rotation-benchmark
description: 测轴前检查预设队伍的头像与练度档案，按缺项合并切队、补录与复扫。用于三路终点站单独测上行、中行或下行、预设检查、分路成绩与补给中断复盘、测轴、验轴、显式启动测轴服务、排查切人超时与死亡标记、预检、按运行 ID 续查和多轮复盘。在 ok-nte 轨外之境进行单半场 A/B 测轴（run_upper_benchmark.py）与全站双半场验收（run_full_station_benchmark.py），采样 HUD 倒计时，汇总 MCP 日志并对比外置轴改动前后的耗时、角色动作和严格路线。也适用于只读复盘已有运行、历次验轴对比、连站 NPC 寻路耗时对比、自动诊断进场慢、隐藏 HUD 转场、结算与退站耗时。
---

# 轨外之境测轴与终点站复盘

**推荐统一入口 `workflow.py run`（`scripts/run_benchmark.py`）。** 一套脚本覆盖 10 / 11 / 12 层，省略 `--station` / `--scope` / `--lane` 时默认 **第 12 层上行单路**；指定 `--scope all` 时按插件站型自动分两路（10/11）或三路（12）。进入时自动调用插件 `ensure_route_panel` 从站台找幽灵号乘务员进路线图选层；开打前先扫描当前行 4 槽（与目标预设一致就跳过套队，不一致才套用指定预设）；缺头像时引导去 `prepare` 补扫，齐全后按优先级自动匹配角色中心轴方案（零改 `db.json`）；**CLI 默认不重置以保护已有进度**（直打时同步采战斗内 HUD 倒计时）；做第 12 站单路 A/B 测轴时，推荐每局显式传 `--reset-lane <目标路>`（单路约 4.5s、口径精确且无弹窗冲突），首次存在跨路角色或弧盘/空幕占用时传 `--reset-lane all` 或重复 `--reset-lane` 一次清完（于准备与开战前集中前置重置）。遇占用弹窗时脚本自动快速中止且绝不代点弹窗重置；**第 12 站测轴结束读取 `after` 后自动调用 `exit_run()` 经浮游小姐点击「结束行程」回到幽灵号站台并复核 `exited_to_platform=true`**。旧 `submit`、`lane` 及三份分拆入口仅作兼容/原生 `upper11` 保留。

## 统一测轴入口

```powershell
# 默认第 12 层上行单路（不重置直打 + 采 HUD 倒计时，零改 db.json）
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli run --preset 2 --roster 零 九原 浔 娜娜莉
# 第 11 层上行单路预设 2
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli run --station 11 --preset 2 --roster 零 九原 浔 娜娜莉
# 全站（12 层自动三路，10/11 层自动两路；各路须为互异预设）
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli run --station 12 --scope all --upper 2 --upper-roster ... --middle 4 --middle-roster ... --lower 3 --lower-roster ...
```

预检返回 `next="prepare"` 表示目标预设缺角色或头像特征，先按[准备步骤](references/prepare.md)补扫。仅多套候选冲突时才需追加 `--rotation`（单路）或 `--upper-rotation` / `--middle-rotation` / `--lower-rotation`（全站）消歧。预检通过后以同参数加 `--execute --expected-pid ... --expected-latest ... --expected-plan ...` 单次提交，完成后用 `resume <run_id>` 自动识别站型并复盘。

**先分清站型。** 新版限时第 12 站分三路独立结算，先用 [终点站预检与复盘](references/workflow.md#三路终点站) 的 `terminal-plan` 核对待打路线。`terminal` 只读原 ID，区分成绩、战斗调用、任务总耗时与补给余额差。旧 `upper` 和 `full` 子命令只用于已核实的双半场站点，旧第 12 站的双半场记录仍可用 `history` 查。三路实战走宿主轨外之境插件，未授权不重置、不兑换。

用户只允许核对现有编队时，统一入口使用 `--formation-policy verify-only`。终点站在重置前确认目标行四槽，重置后、开战前复核。四槽不符即停，不套用预设。只校验模式仅可重置本轮挑战的行线。详见[编队与退站边界](references/workflow.md#编队与退站边界)。

## 终点站单路实战（兼容入口 `lane`）

用户只测一路时，按[单路测轴](references/workflow.md#单路测轴)使用 `lane`，`--lane` 只选 `upper`、`middle`、`lower` 中的一个。从限时路线图或终点站准备页进入，沿用该行现有四人，只挑战一次。默认先走宿主自动匹配或有效角色默认；若角色缺默认实现，或指定 `--roster-version` 而 `auto_match_team` 关闭/预设 `char_id` 为空，`lane` 会自动按静态角色身份在内存匹配唯一已安装方案（多候选时用本路已配置绑定消歧，仍有歧义即输出结构化 `candidates` 并停止、不盲猜），也可显式传 `--rotation <方案名>`。运行期仍强制识别四格 HUD 头像并逐槽校验源码哈希，全程不改 `db.json`。不要使用下面的双半场入口。已有成绩默认跳过，单路重置必须明确获准。入口不会改预设、买补给或补打其他行。续查按回执给出的 `resume ID --lane ...` 进行。

## 双半场测轴

单测上行默认选 `workflow.py submit --mode upper`，包括第 11 站预设 2，确认转入下行后自动退站。Skyreach 派单先看[日常路径与直连限制](#skyreach-与普通开发版-gui)。仅明确要求连打上下行时才选 `--mode full`，清站后复核回到站台。两种模式都须核实本轮退站许可，已在计划中明确授权就不单独再问。入口脚本由工作流绑定计划，禁止直接投递。不要手动开战、改用普通挑战或全站任务来替代测轴。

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

## Skyreach 与普通开发版 GUI

**Skyreach 0.8.0 日常推荐路径**（涵盖统一入口 `run`，以及兼容双半场 `submit` 与三路单路 `lane`）

**管理员游戏走项目本地管理员 MCP 通道。** 主会话派单不附带 `pc` 窗口绑定（任务级 `pc` 仅面向非提权窗口）；实机预检与单次挑战直接复用已核实的在线管理员 MCP，离线且获授权时按 `admin_mcp/start_admin_mcp` 拉起同项目服务。

1. **按是否触发 MCP 写入或改配置三档分流**：
   - **纯离线复盘 / 纯只读诊断**（不触发 `warmup`、不调用 `run`/`submit`/`lane` 预检、不跑 `run-task`/`run-code`）：派给项目新会话，不带 `pc`，使用 `work="read"`、`dispatch="confirm"`，严禁在项目目录创建或修改任何文件。
   - **实机测轴（默认，会触发 `warmup` / `run` / `submit` / `lane` / `--execute`）**：外部管理员 MCP 在取帧预检和实机运行时**必然向 `.gitignore` 忽略的 `logs/mcp/` 写入运行产物**（`logs/mcp/observations/*.png`、`logs/mcp/<run_id>/{status.json,run.log,benchmark.json}`）。若使用 `work="read"`，Skyreach 注入的 `Do not change, create or delete files of the project` 系统约束会与这些运行留痕冲突并导致严格执行器在开战前暂停。**日常实机测轴推荐改用串行 `work="edit"` + 显式传入已核实的当前本地 `branch`**（如 `branch="dev"`；不传 `parallel` 和 `merge="hold"`，无并发占用时留在真实本地目录、不建 Git worktree，保留 `.venv`、`launch_mcp.py`、`ok_import`、`logs/mcp` 与新会话私有网关 `admin_mcp`），使用 `dispatch="confirm"`、不带 `pc`，每次派单、追加、续派、重试均逐次确认；并在任务卡内写死**业务禁改边界**：严禁创建、修改或删除任何 Git 跟踪文件、`user_data/custom_chars/db.json`、`user_data/backups/*`、`configs/*`、插件或 Skill 源码，不改变 `git status -sb`、不切分支、不提交；明确允许已核实的外部管理员 MCP 在 `logs/mcp/` 下写入本次观测与运行产物且收尾保留勿删。第 12 站单路优先用 `run`（或兼容 `lane`）内存判轴（必要时传 `--rotation`），零改配置即可单卡闭环。
   - **明确授权持久化改配置**（如用户明确要求为日常 GUI 永久改写 `db.json`）：绝不放进 `work="read"`；同样走串行 `work="edit"` 并显式传入已核实的当前本地分支（如 `branch="dev"`），或在测轴卡前独立完成。MCP 在线时改 `db.json` 必须经运行中进程的 `CustomCharManager` 同步内存缓存与磁盘。
2. 先查原回执，有 ID 只续查，未知先查原记录。依次用 `guide --skyreach`、`preflight --check-mcp --target-exe HTGame.exe`、`assert-idle --check-mcp` 核对归属、权限和独占。优先复用在线空闲的管理员 MCP，保留现有连接，外部 `start_receipt=mismatch` 实例不关不重启。
3. 仅无合适在线服务且已获启动授权时，按 `ok-use-ok-mcp-orchestration` 的「Skyreach 0.8 项目任务的管理员 MCP」使用 `admin_mcp/start_admin_mcp`（`config="src.config:config"`），由用户本人在 Skyreach 确认。缺工具、被拒、失败或状态不明即停，不换通道重试。上线后重做上述检查。
4. **核对用户亲自确认的测轴卡。** 串行 `work="edit"` 仅用于避开 Skyreach 只读系统文案与 `logs/mcp/` 运行留痕的冲突，不授予修改项目源码、用户配置或 `db.json` 的权限；实机操作与零改配置边界以卡内明示授权为准。外部管理员 MCP 在 `.gitignore` 忽略的 `logs/mcp/` 下写入观测截图、`status.json`、`run.log` 和 `benchmark.json` 属于正常执行证据，不视为修改项目文件，收尾须保留勿删。若收到的却是 `work="read"` 实测卡且存在只读零创建冲突，不强行绕过，停在提交前并回报改用串行 `work="edit"` + 本地 `branch` 确认卡。普通派单、仅批准 `start_admin_mcp` 或纯只读诊断卡均不授权取帧、输入、挑战、退站、重置或改队；纯诊断卡只做指定的只读检查后回报，不运行会取帧的测轴预检。
5. 卡内须明确站点、行线、四槽名单、轴版本、仅执行 1 次、退站或不重置以及允许外部 MCP 写 `logs/mcp/` 但禁改源码/配置/`db.json` 等边界。第 2 步三项检查通过，且目标窗口、原编队和所需操作符合卡内范围时，直接通过已核实的管理员 MCP 预检与单次提交，不要因 `logs/mcp/` 运行产物中止提交。范围缺失、环境或预检不符，或需未授权操作（如重置成绩、改 `db.json` 或加跑）时，停止并回报。
6. **日常推荐用 `workflow.py run` 统一入口**（默认 12 层上行单路，自动从站台找幽灵号乘务员进路线图选层、先扫当前行 4 槽一致跳过/不一致换指定预设、12 层默认不重置直打并采 HUD 倒计时）；双半场兼容入口 `workflow.py submit --mode upper` 与旧三路兼容入口 `workflow.py lane --lane ...` 仍保留。预检通过且计划和四槽与卡内一致后以同份计划加 `--execute` 和原 `--expected-plan`、`--expected-pid`、`--expected-latest` 仅提交一次。按 ID `resume`（会自动识别 12 层单路/全站三路与双半场），双半场用 `summarize_benchmark.py` 复盘，三路用 `terminal`/`focus` 复盘。

**主会话原生直连专项扩展**仅在用户明确限定此路径，且已部署定制 Skyreach 构建、支持扩展的新版 ok-script 与可信签名器时适用。`skyreach-upper` 仅做[只读诊断](references/workflow.md#单次上行交接诊断)，不取帧、不生成任务文件、不投递。`submit_upper11` 是[受保护单次入口](references/workflow.md#限时第-11-站原生单次提交)。隐藏任务注册不证明同实例工具可用或已获批准。限定直连但条件不齐时停止，禁止向通用工具传文件或改道提交。

Skyreach 下直接观察和操作桌面只用获准的原生工具。先在开发版核对编排脚本 `guide --skyreach` 的状态、服务归属和目标 PID，按[准备步骤](references/prepare.md)核实活动队与身份。两条旧桌面无头 BAT 路径已失效。只有另获相应工具授权的环境才使用下文的 ok-use 入口。原生工具的操作单独记录，不能算作独立 ok-use 验收。

普通 GUI MCP 无需预设双半场环境变量。每次用 `submit` 预检本轮站点、上行及可选下行，全站必传不同的下行队。任务只使用本次核准的计划，服务已有显式站点或队号时必须一致。更换站点、队号、绑定或版本时重新预检，沿用新回执的 `--expected-plan`、`--expected-pid`、`--expected-latest` 单次执行。三路终点站仍走单路流程。

## 服务与提交分开

已获启动且允许启动时切换焦点的国服环境，用 `workflow.py game` 调用已授权的 ok-use。后台打开编队页、生成首次头像预览和确认后保存用[准备步骤](references/prepare.md)。只读 prepare 不执行这些动作，按缺项调用，无需重复询问已授权的常规步骤。

冷启动国服时，先读 MCP 编排技能的 `references/mcp-client.md` 中「官方启动器后台点击」。由官方启动器打开客户端，再用 [login](references/workflow.md#显式启动测轴服务) 等待登录控件并限次点击。默认后台，仅本轮获明确授权时才加 `--allow-foreground`。确认队伍 HUD 和原窗口恢复后再预检测轴服务。启动、登录与战斗分开验收。

通过工作流提交的长回执会在本轮目录保存 `benchmark.json`。复盘时和 `status.json`、`run.log` 一起保留。缺失、校验失败或旧记录遭截断时只复核原有证据，不重投。

Skyreach 项目派单按上文复用或由本人确认启动管理员 MCP。其他环境获准显式启动服务时按[启动与预检](references/workflow.md#显式启动测轴服务)使用 `workflow.py start`。终点站单路用 `start --mode lane --check-only` 先检查权限，不传双半场预设。双半场仅为新进程传入测轴环境。已有服务须核对原设置。三种模式均检查全局固定队冲突，单上行另检查常驻自动战斗。纯离线复盘用 review。仅需核对服务状态时用编排工具的 guide。运行 ID 已存在时按 ID 续查。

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

Skyreach 项目派单跳过本节的启动命令，按[日常路径](#skyreach-与普通开发版-gui)核实管理员 MCP 后进入第 4 步。

仅在 Skyreach 项目派单以外、获准用 `workflow.py start` 新启服务时明确传入双半场的站号与上行预设，全站另传下行预设。它为新服务固定设置 `ALLOW_LEAVE_STATION=0` 和 `EXIT_AFTER_UPPER=1`，受保护的任务会核对对应设置。单路启动不传双半场参数。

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
