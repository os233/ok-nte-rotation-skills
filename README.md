# ok-nte-rotation-skills

这五个技能可单独安装，也可配合完成《异环》外置轮转的编写、校验、实机测轴和复盘。社区角色与出招表见 [ok-nte-char-code](https://github.com/BnanZ0/ok-nte-char-code)。

## 按任务选技能

| 想做什么 | 从哪里开始 | 需要什么 |
| --- | --- | --- |
| 查队伍卡、按角色找队、复盘上次记录 | [队伍经验库](skills/ok-nte-rotation-library/SKILL.md) | 本地记录和 Python 3.12。查询只生成计划 |
| 打开编队、预览或启用预设 | [编队操作](skills/ok-nte-open-team/SKILL.md) | ok-use、Pillow、1920×1080 简中游戏窗口 |
| 核对角色等级与装备、建立本地档案 | [配装采集](skills/ok-nte-inspect-loadout/SKILL.md) · [角色建档](skills/ok-nte-inspect-loadout/profile.md) | 截图用 ok-use，详情复核需 Pillow，建档另需宿主 OCR 环境 |
| 查技能倍率、编写轮转、审查工坊包 | [轮转开发](skills/ok-nte-rotation-authoring/SKILL.md) · [技能检索](skills/ok-nte-rotation-authoring/references/skill-lookup.md) | 离线验包只需 Python 3.12，查询公开资料需联网 |
| 对比单半场耗时、验收全站、按运行 ID 复盘 | [测轴](skills/ok-nte-rotation-benchmark/SKILL.md) · [操作步骤](skills/ok-nte-rotation-benchmark/references/workflow.md) | 离线汇总只需 Python 3.12。实机需宿主、轨外插件和 MCP 编排技能 |

只查资料或复盘时无需启动游戏。想核对本人当前倍率，先确认角色页的技能等级，再按等级查公开资料。

```powershell
git clone https://github.com/os233/ok-nte-rotation-skills.git
cd ok-nte-rotation-skills
```

## 安装到宿主

将 `skills/` 下的五个目录原样复制到宿主对应的 skills 目录，保留文件夹名称：

- `.agents/skills/`
- `~/.codex/skills/`
- `~/.codebuddy/skills/`
- `~/.claude/skills/`

五个目录为 `ok-nte-rotation-library`、`ok-nte-open-team`、`ok-nte-inspect-loadout`、`ok-nte-rotation-authoring`、`ok-nte-rotation-benchmark`。每个 Skill 目录自带 `SKILL.md` 和 `scripts/`，并按需提供 `references/`、`assets/` 或 `teams/` 等资源，可独立加载。避免在多个位置同时保留同名旧副本，以免宿主重复加载或命中过期版本；更新时整体替换对应目录。离线查队、验包和日志复盘无需额外安装桌面或宿主依赖；实机验轴另安装外部编排技能。

## 前置依赖

以下依赖均为外部前置条件，不随本仓库捆绑或安装。已核实的兼容基线为 **`ok-script 3.0.28` / Python 3.12（`>=3.12,<3.13`）**；该基线仅表示已在上述版本组合上验证，不代表已验证更低或更高版本。

- **[ok-nte](https://github.com/BnanZ0/ok-nte)**：支持**无参 Planner API** 的当前宿主版本。当前兼容基线为 `describe_role()`、`combat_plan()`、`combat_policies()`、`switch_in_guard(from_char, has_intro)` 以及 `plan.register`、路线、保留、窗口等公开接口（见 [`references/api_reference.md`](skills/ok-nte-rotation-authoring/references/api_reference.md)）；不声明最低版本，宿主升级后请按目标版本的公开接口与工坊加载规则重新核对。实机测轴前需手动导入独立插件 [trackless_realm](https://github.com/os233/ok-nte-trackless-realm)。测轴脚本还依赖宿主的 SoundCombatContext、MCP 服务与 `logs/mcp` 运行日志结构。`$ProjectRoot` 指向宿主目录，`$ProjectPython` 指向宿主解释器。
- **[ok-use](https://github.com/ok-oldking/ok-use)**：用于观察桌面窗口并发送普通键鼠输入。`open_team.py` 必须用已安装 `ok-use` 与 Pillow 的解释器运行（`$OkUsePython`）。游戏进程为高完整性时，需获授权后以匹配权限启动服务。
- **[ok-use-ok-mcp-orchestration](https://github.com/os233/ok-use-ok-mcp-orchestration)**：用于协调 ok-use 窗口观察与 ok-nte MCP 任务执行，包括实机验收、任务重载、排查 `run` 卡住或领取失败，以及两套工具之间的输入交接。显式启动服务需支持 `start` 的版本；受保护的 `submit --execute` 需支持 `--expected-pid` 与 `--expected-latest`。
- **Python 3.12（`>=3.12,<3.13`）**：离线校验、分类、日志汇总与单元测试均只使用标准库。`inspect_loadout.py` 基础截图需 ok-use；技能详情采集、扩展面板、弧盘滚动与离线复核还需要 Pillow。`character_profile.py --ocr` 建档使用宿主已有的 onnxocr、OpenVINO、NumPy 和 OpenCV。`open_team.py` 需要 ok-use 与 Pillow。

### 依赖自检与补齐

在 ok-nte 根目录按场景选用以下只读检查。单独安装编队或角色采集技能时可直接按各自 `SKILL.md` 检查，无需为了自检安装测轴技能。

```powershell
$skills = "$HOME/.codex/skills"
$flow = "$skills/ok-nte-rotation-benchmark/scripts/workflow.py"
$cli = "$skills/ok-use-ok-mcp-orchestration/scripts/mcp_cli.py"
.\.venv\Scripts\python.exe $flow --project . --cli $cli doctor live
.\.venv\Scripts\python.exe $flow --project . doctor ocr
$desktop = Join-Path (uv tool dir) "ok-use/Scripts/python.exe"
& $desktop $flow --project . doctor desktop
```

- `live` 查 ok-nte 关键源码、trackless_realm 插件文件、编排 CLI 路径、ok-script 和 psutil。`ocr` 查 opencv-python、numpy、onnxocr-ppocrv6 和 openvino。缺项目环境时在有匹配 uv.lock 的宿主根目录用 `uv sync --locked`，遵循宿主版本约束。
- `desktop` 查 ok-use 和 Pillow。新环境可用 `uv tool install --with Pillow ok-use`，再按上游说明配置服务。项目解释器里没有 ok-use 时优先切换到工具解释器。
- 检查只读，缺项返回 2 并给出 `missing` 和 `hints`。返回 0 只说明文件和模块可发现，不验证运行时兼容性、模型、服务、窗口或权限。实机前仍要按各技能预检。

## 写轴前调研

先查工坊和本地参考包，再按[八站清单与提取样本](skills/ok-nte-rotation-authoring/references/research-sources.md)核对机制、配队和手法。只查公开页面，遇到登录墙、验证码或反爬校验即停止访问该来源。

外部结论标为 `UNVERIFIED`。记录版本、技能等级、觉醒与装备，缺失的倍率留空，不从队员排列推断动作顺序。核对宿主键位和输入方式后，经授权再做单变量实机 A/B 验证。

用 [fetch_workshop_refs.py](skills/ok-nte-rotation-authoring/scripts/fetch_workshop_refs.py) 联网查询或下载只读参考包（Python 3.12 标准库）。先列出匹配项，再下载到宿主、自动加载目录和 Python 搜索路径之外的新目录；文件设为只读，目标目录必须尚不存在。在仓库根目录运行：

```powershell
python skills/ok-nte-rotation-authoring/scripts/fetch_workshop_refs.py --list --query Zero
python skills/ok-nte-rotation-authoring/scripts/fetch_workshop_refs.py --query Zero --dest "$env:TEMP/workshop-zero"
```

**严禁导入、安装或执行未审查的第三方 Python 代码。** 下载包只做静态阅读；下载器会省略未声明文件，子集通过校验不能证明原目录合规。离线 mock 测试运行 `python -m unittest discover -s skills/ok-nte-rotation-authoring/tests -p test_fetch_workshop_refs.py -v`。

### 查公开技能与机制

在写轴技能目录运行 `python scripts/skill_lookup.py --list`，再按角色或技能检索，例如 `python scripts/skill_lookup.py 早雾 --levels "a=7,e=8,q=9,support=6"`。脚本只解析公开页面，联网只读，仅需 Python 3.12 标准库；公开值标为 `public_unverified`，要求本人当前等级时先走[角色页采集与复核](skills/ok-nte-inspect-loadout/SKILL.md)。

## 离线与实机示例

以下为自然语言请求示例，可分别交给对应 Skill 处理：

- 编队：`用 ok-nte-open-team 打开异环编队，切到 2 队并启用，最后截图确认底部显示“已启用”。`
- 写轴：`用 ok-nte-rotation-authoring 审查这个工坊 ZIP，标出旧 API、内部访问和固定轴；按迁移对照改写成无参 Planner 写法，并分别校验目录和 ZIP。`
- 测轴：`用 ok-nte-rotation-benchmark 在轨外之境 12 站跑一次单半场 A/B 测轴，与上一轮基线对比；只通过可见 UI 和普通键鼠操作，站内已有行线时先停下询问。`
- 复盘：`只读复盘上一轮 run_id，汇总 HUD 耗时、脚本墙钟、角色动作、严格路线与告警统计。`

对应的 PowerShell 占位命令如下。先按实际位置设置占位符，不要写入或提交真实的本机路径：

```powershell
$OkUsePython = '<带 ok-use 与 Pillow 的 Python 解释器路径>'
$ProjectRoot = '<ok-nte 宿主目录>'
$ProjectPython = '<ok-nte 宿主解释器路径；离线示例可用任意 Python 3.12>'
$McpCli = '<ok-use-ok-mcp-orchestration/scripts/mcp_cli.py 路径>'
$SkillsRoot = '<本仓库 skills 目录>'
$SkillRoot = '<本仓库 skills/ok-nte-rotation-benchmark 目录>'
$flow = "$SkillRoot/scripts/workflow.py"
```

### 离线示例

以下示例只读本地文件，不连接游戏、ok-use 或 MCP 服务。

**查队伍卡和历史。** 脚本输出 JSON 计划，不执行请求文字中的命令：

```powershell
& $ProjectPython "$SkillsRoot/ok-nte-rotation-library/scripts/wish.py" '只读复盘队伍五'
& $ProjectPython "$SkillsRoot/ok-nte-rotation-library/scripts/wish.py" --brief '查黯星队'
```

**写轴校验与既有包分类。** 按阶段替换 `$PackageDir`、`$PackageZip`、`$ZipDirectory`：

```powershell
& $ProjectPython "$SkillsRoot/ok-nte-rotation-authoring/scripts/validate_package.py" $PackageDir
& $ProjectPython "$SkillsRoot/ok-nte-rotation-authoring/scripts/validate_package.py" $PackageZip --json
& $ProjectPython "$SkillsRoot/ok-nte-rotation-authoring/scripts/validate_package.py" $PackageZip --against $PackageDir --check-hooks
& $ProjectPython "$SkillsRoot/ok-nte-rotation-authoring/scripts/classify_plan.py" $PackageZip --json
& $ProjectPython "$SkillsRoot/ok-nte-rotation-authoring/scripts/classify_plan.py" $ZipDirectory --json
```

`validate_package.py` 对目录或 ZIP 做严格工坊归档校验；`--against` 逐字节核对清单和源码，`--check-hooks` 检查声明类直接定义的方法签名。`classify_plan.py` 对 ZIP 或包含 ZIP 的目录做静态分类（只收集顶层 `*.zip`，不递归，不接受已解压包目录）；已解压的单个包目录交给 `validate_package.py`。两者都不导入或执行包内代码，静态通过不代表运行时兼容或安全。

**离线检索档案与复核截图。** `$library` 指向本机档案目录；`--audit` 只读取已采集的截图和清单，不发游戏输入，需 Pillow：

```powershell
$library = '<本机档案目录>'
& $ProjectPython "$SkillsRoot/ok-nte-inspect-loadout/scripts/character_profile.py" find $library 妮夏 --section skills_e
& $OkUsePython "$SkillsRoot/ok-nte-inspect-loadout/scripts/inspect_loadout.py" --out ./detail --slots 1 --tabs skills --skill all --audit
```

## 实机示例

以下操作仅在用户授权范围内执行。先确认唯一目标窗口、实时画面和 MCP 空闲，且没有其他 GUI 任务或常驻自动战斗抢占输入；只使用可见 UI、截图、OCR 与普通前台键鼠输入。

### 空闲检查与输入交接

启动或接手任何桌面操作前，先确认 MCP 没有活跃任务；任务排队、运行、停止中或状态未知时保持只读，禁止 ok-use 输入和抢焦点。终态后用同一运行 ID 再查空闲：

```powershell
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp --run-id $run
```

只有空闲检查成功后才可截图或发送键鼠输入；ok-use 与 MCP 之间保持串行交接。

### 打开与切换编队

预设范围为 1–6，按实际请求只执行其中一条：

```powershell
& $OkUsePython "$SkillsRoot/ok-nte-open-team/scripts/open_team.py"
& $OkUsePython "$SkillsRoot/ok-nte-open-team/scripts/open_team.py" --team 2
& $OkUsePython "$SkillsRoot/ok-nte-open-team/scripts/open_team.py" --team 2 --enable
```

三条命令依次为仅打开、预览预设、选择并启用。`--enable` 必须与 `--team` 同时使用，启用会改变当前队伍；多窗口或匹配不唯一时先核对目标，再追加 `--hwnd <十进制句柄>`；`--max-wait` 默认 30 秒且须为有限正数；本地排查可加 `--debug`，可能暴露句柄与本机信息。结束后重新截图核对标题、高亮编号与底部“已启用”。

### 采集配装与角色页

在 `ok-nte-inspect-loadout` 技能目录运行，截图和档案保存到本机独立目录，不要放入仓库或上传。基础截图需 ok-use；技能详情、扩展面板、弧盘滚动与复核需 Pillow。先确认游戏处于简中、1920×1080 大世界前台且 MCP 空闲：

```powershell
& $OkUsePython "$SkillsRoot/ok-nte-inspect-loadout/scripts/inspect_loadout.py" --out ./loadout
& $OkUsePython "$SkillsRoot/ok-nte-inspect-loadout/scripts/inspect_loadout.py" --out ./detail --slots 1,2 --tabs info,arc,drive,awakening
```

默认保存四个槽位的弧盘和空幕共 8 张 PNG 与 `manifest.json`，并尝试按 Esc 退出；`--already-open` 跳过按 `c` 打开角色页，`--keep-open` 保留页面，`--delay` 默认 0.6 秒且须为有限正数，`--save-max-size` 默认 1600。技能详情先看计划、再采集、最后离线复核；新目录避免覆盖或混入上轮截图：

```powershell
$detail = @('--out','./detail-skills','--slots','1','--tabs','skills','--skill','all')
& $OkUsePython "$SkillsRoot/ok-nte-inspect-loadout/scripts/inspect_loadout.py" @detail --auto-scroll --page-limit 14 --plan
& $OkUsePython "$SkillsRoot/ok-nte-inspect-loadout/scripts/inspect_loadout.py" @detail --auto-scroll --page-limit 14
& $OkUsePython "$SkillsRoot/ok-nte-inspect-loadout/scripts/inspect_loadout.py" @detail --audit
```

`--plan` 与 `--audit` 不连接游戏；采集默认每栏最多 14 页（可设 3–24），遇到底部、连续两次近似画面或上限即停；`--audit` 退出码 3 表示有 `needs_review` 项，需逐项看 `sections`。完整角色页与离线建档使用 `--full` 或 `--panels`，不能与 `--tabs`、`--skill`、`--scrolls`、`--audit` 混用；`--full` 默认每栏最多 24 页。详见[全页采集与建档](skills/ok-nte-inspect-loadout/profile.md)。

### 测轴、续查与验收

实机测轴前需在 ok-nte 宿主手动导入独立插件 [trackless_realm](https://github.com/os233/ok-nte-trackless-realm)。环境变量由 **MCP 服务进程** 读取，须在启动服务前设置在其环境中；只修改已连接 CLI 所在终端不会生效。

| 变量 | 默认（单半场 / 全站） | 范围与说明 |
| --- | --- | --- |
| `OK_NTE_BENCH_STATION` | `12` | 限时环线站号 `1–12` |
| `OK_NTE_BENCH_UPPER_TEAM` | `1` / `3` | 轨外游戏预设 `1–6` |
| `OK_NTE_BENCH_LOWER_TEAM` | 留空 / `2` | 非空或全站时取 `1–6`，且必须与上行预设不同；单半场可在上行调走下行全部角色导致空队时指定它补齐下行阵容，不打下行 |
| `OK_NTE_BENCH_COMBAT_TIMEOUT` | `360` / `360` | 每半场战斗墙钟 `1–600` 整秒，不含准备与转场等待 |
| `OK_NTE_BENCH_POLL_INTERVAL` | `2.0` | HUD 采样间隔 `0.3–60` 秒 |
| `OK_NTE_BENCH_ALLOW_LEAVE_STATION` | `0` | 仅允许 `0` 或 `1`；开跑前若已在站内默认停止。退出可能丢失进度，只有用户明确授权该次退出后才能在服务启动前设为 `1`，完成后恢复 `0` |
| `OK_NTE_BENCH_EXIT_AFTER_UPPER` | `1` / 不适用 | 单半场严格确认进入下行线后，`1` 自动退回站台，`0` 停在下行线；返回的 `exited_to_platform` 表示是否已退回 |

**单半场测轴前必须确认 GUI 常驻触发器 `AutoCombatTask` 已关闭。** 若原先启用，先临时关闭，验收结束且脱离战斗后再恢复。否则 MCP 独占任务退出后，触发器可能接管未结束的上行或下行战斗。全站双队须关闭固定队伍（`is_fixed: false`），并在角色中心逐角色绑定各自外置 `impl_id`，防止下行线被固定队覆盖实现。

先用 `guide` 核对实例。只有确认离线且获准启动时，才运行下面的示例。已有服务不会被改写，需核实原设置。

```powershell
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli start --mode upper --station 12 --upper 1 --wait-ready 60
```

**预检不会提交任务。** `start` 和不带 `--execute` 的 `submit` 会调用 `warmup`，确认同一实例能取得非缓存的新截图。在线时也可单独运行 `warmup`。预检会检查本地配置，但无法确认进程内全部设置。

```powershell
$online = @($flow, '--project', $ProjectRoot, '--cli', $McpCli)
$plan = @('submit', '--mode', 'upper', '--station', '12', '--upper', '1')
$check = & $ProjectPython @online @plan | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $check.state -ne 'ready' -or $check.submitted -ne $false) {
    throw '预检未通过，请核对服务和窗口'
}
$check
```

全站示例将启动和预检的参数都改为 `--mode full --station 12 --upper 3 --lower 2`。核对站点、预设、PID 和画面，确认本轮已获输入授权后，单独执行一次。若实例或最新运行记录变化，先查明原因。

```powershell
$job = & $ProjectPython @online @plan --execute --expected-pid $check.pid --expected-latest $check.latest_id | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$job.submitted -or !$job.run_id) {
    throw '请核对 MCP 运行记录，禁止重投'
}
$run = $job.run_id
$run
```

保存运行 ID。等待超时后任务可能仍在运行，用原 ID 续查。全站等待时间至少覆盖两次战斗超时和 120 秒转场，另留启动余量。终结技可能暂停 HUD 倒计时，实际耗时仍在增加。

```powershell
& $ProjectPython @online resume $run --timeout 1200
```

每轮只选一个提交入口。参数与交接条件见[测轴流程](skills/ok-nte-rotation-benchmark/references/workflow.md)。旧版脚本示例见[测轴说明](skills/ok-nte-rotation-benchmark/README.md)。每次 A/B 只改一个变量，结束后核对任务终态、退站画面和设置恢复情况。

## 离线汇总、验收与历史对比

将 `$run` 和 `$base` 分别设为本轮与基线的运行 ID（或运行产物目录）。`--project` 定位到 `<项目>/logs/mcp/<run>`；`--log-root` 直接指定日志根目录，两者互斥；都不传时默认读取当前目录下的 `logs/mcp/<run>`。`--baseline` 仅在数据完整且可比较时输出“本轮减基线”的差值，否则列出原因；`--include-excerpts` 额外输出每类最多 3 条 `ERROR`/`WARNING` 摘录并做基础脱敏，默认只统计类别与数量：

```powershell
$run = '<本轮运行 ID>'
$base = '<基线运行 ID>'

& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --baseline $base
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --log-root "$ProjectRoot\logs\mcp" --json
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --include-excerpts
```

离线汇总只依赖标准库，也可以在任意装有 Python 3.12 的环境执行。

优先用 `workflow.py review` 做严格验收与多轮比较。默认只读本地日志。需要合并焦点证据时，按最后一条示例传入编排脚本。

```powershell
& $ProjectPython $flow --project $ProjectRoot review $run
& $ProjectPython $flow --project $ProjectRoot review $run --baseline $base
& $ProjectPython $flow --project $ProjectRoot review $run --baseline $base --rollback-seconds 5
& $ProjectPython $flow --project $ProjectRoot review $run --diagnostic
& $ProjectPython $flow --project $ProjectRoot --cli $McpCli review $run --baseline $base --with-focus
```

`accepted` 表示证据通过校验且各局可比。先看 `reasons`、`inspect_ids` 和 `unverified_source_ids`。多版本按 `source_groups` 分组统计，给出基线时 `per_source` 提醒逐组读建议。默认任一候选慢于基线 5 秒及以上时，该组提示 `rollback`，逐局记录见 `rollback_ids`。诊断局排除于速度统计和回退投票之外，不能作比较基线。退出码 0 表示证据验收通过，4 表示运行失败或证据未通过，2 表示参数、文件或状态检查失败。

最后一条示例额外使用编排脚本读取本地焦点记录。`focus_ids` 区分前台事件、采样和未知，不影响速度判断。单测上行后按 `formation_review_ids` [核对站内编队](skills/ok-nte-rotation-benchmark/references/workflow.md#编队收尾)，即使成功退站也可能有下行空槽。

历次全站对比和 CSV/Markdown 导出见[全站验轴复盘](skills/ok-nte-rotation-benchmark/references/history.md)，例如：

```powershell
& $ProjectPython $flow --project $ProjectRoot history --latest 6 --station 12 --upper 2 --lower 6
```

## 离线单元测试

在仓库根目录执行以下 6 条命令：

```powershell
python -m unittest discover -s tests -v
python -m unittest discover -s skills/ok-nte-rotation-library/tests -v
python -m unittest discover -s skills/ok-nte-open-team/tests -v
python -m unittest discover -s skills/ok-nte-inspect-loadout/tests -v
python -m unittest discover -s skills/ok-nte-rotation-authoring/tests -v
python -m unittest discover -s skills/ok-nte-rotation-benchmark/tests -v
```

这些测试使用 mock 与临时目录，不连接游戏、ok-use 或 MCP 服务。**单测通过仅表示脚本逻辑、包校验和布局检查通过，不代表实机轴、编队操作或全站通关已经验证。**

## 安全、输入交接与隐私边界

- **可见 UI 与普通键鼠**：仅在用户授权的可控窗口上操作，只使用可见界面、截图、OCR 与普通前台键鼠输入；不读取或修改游戏内存，不绕过挑战规则。战斗、副本或其他菜单中先停止并报告。
- **独占输入与串行交接**：MCP 任务排队、运行、停止中或状态未知时，禁止 ok-use 输入和抢焦点；等终态确认并执行 `assert-idle --check-mcp --run-id $run` 成功后，再进行截图或键鼠操作。ok-use 与 MCP 之间保持串行交接，避免双方争抢输入。
- **保留已有挑战**。测轴脚本开跑前发现角色已在站内行线时默认停止。退出可能丢失进度，只有用户明确授权该次退出后，才能在 MCP 服务启动前设置 `OK_NTE_BENCH_ALLOW_LEAVE_STATION=1`，完成后恢复为 `0`。
- **日志摘录默认脱敏**：`summarize_benchmark.py` 默认只输出告警类别与数量；`--include-excerpts` 仅做基础脱敏（用户目录、令牌、Bearer 等），分享前仍需人工复查。不要输出令牌、账号、本机路径或原始截图。
- **`assets/` 保持干净**：模板目录只放清单和声明的源码，不要混入 `__pycache__`、`.pyc` 或其他额外文件，否则工坊归档校验会因实际文件集合与声明不一致而失败。
- **外部 Python 代码执行风险**：工坊外置包在宿主加载或导入时会执行其中的 Python 代码。校验器与分类器只做静态结构、语法和顶层类检查，无法确认运行时兼容性或代码安全；陌生源码只做静态阅读，重点检查模块顶层副作用、文件与网络操作。

## 许可证

本项目采用 MIT 许可证，版权归 `os233` 所有，详见 [LICENSE](LICENSE)。
