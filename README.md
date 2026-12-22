# ok-nte-rotation-skills

## 从一句话到服务预检

- “看看能不能跑”使用 MCP 的 `guide` 和在线预检，保持只读。
- “帮我拉起第 12 站上行队伍 6 的测轴服务”使用[测轴 workflow 的 start](skills/ok-nte-rotation-benchmark/references/workflow.md)，启动服务后停止。需配套支持 `start` 的 [MCP 编排技能](https://github.com/os233/ok-use-ok-mcp-orchestration)。
- “查上次为什么慢”使用 `review`，看 `diagnostics.alerts`、`inspect_ids` 和 `rollback_ids`。服务启动、提交和按 ID 续查是独立操作。暂停迭代时不发起战斗。

“采集当前角色完整档案”或“查已核实的角色属性”走[全页采集与建档](skills/ok-nte-inspect-loadout/profile.md)。

问“查整套技能和各段倍率”走[公开检索](skills/ok-nte-rotation-authoring/references/skill-lookup.md)。问“按我当前等级逐项核对”先走[角色页采集与复核](skills/ok-nte-inspect-loadout/SKILL.md)，再按实装等级检索。

面向 `ok-nte` 外置写轴与轨外之境任务验轴的配套 Skill 集合。单仓库包含 5 个独立的 Skill，既可单独安装，也可配合形成“写轴 → 校验 → 实机测轴 → 日志复盘”的流程。

本仓库 [ok-nte-rotation-skills](https://github.com/os233/ok-nte-rotation-skills) 提供五个 Skill，工坊社区角色与出招表代码见 [ok-nte-char-code](https://github.com/BnanZ0/ok-nte-char-code)。

```powershell
git clone https://github.com/os233/ok-nte-rotation-skills.git
```

## 一句话开始

告诉 agent 目标即可。先核对上下文和已有记录，按用户的操作范围执行。脚本路径、运行 ID 和核对流程由 agent 负责。

- “队伍五上次为什么慢？只复盘。” → [队伍卡片和历史](skills/ok-nte-rotation-library/SKILL.md)，本机有日志时再离线复核。
- “妮夏 E 是什么？查我现在的倍率。” → [公开资料](skills/ok-nte-rotation-authoring/references/skill-lookup.md)与[游戏异能页](skills/ok-nte-inspect-loadout/SKILL.md)对照。
- “给这套写个轴，先别装。” → 确认四槽、机制、增益和交接，交付已静态校验的独立 ZIP。
- “继续刚才那局。” → [编排工具](https://github.com/os233/ok-use-ok-mcp-orchestration)核对 ID 和状态，已有任务只续查。

## 包含的 Skill

| Skill 目录 | 用途 | 关键脚本与资源 | 运行依赖 |
| --- | --- | --- | --- |
| [`skills/ok-nte-rotation-library`](skills/ok-nte-rotation-library/SKILL.md) | 按自然语言目标、队号、分类和角色查历史 | [wish.py](skills/ok-nte-rotation-library/scripts/wish.py)、队伍卡 | Python 标准库，离线只读 |
| [`skills/ok-nte-open-team`](skills/ok-nte-open-team/SKILL.md) | 通过可见 UI 打开大世界编队、按编号选择预设队伍，并可选启用 | [scripts/open_team.py](skills/ok-nte-open-team/scripts/open_team.py) | 已安装 ok-use 与 Pillow 的解释器、受控游戏窗口（1920x1080、16:9、简中） |
| [`skills/ok-nte-inspect-loadout`](skills/ok-nte-inspect-loadout/SKILL.md) | 写轴前采集当前队伍配装截图，读图核对弧盘、空幕 Buff、R 冷却与觉醒 | [scripts/inspect_loadout.py](skills/ok-nte-inspect-loadout/scripts/inspect_loadout.py) | 装有 ok-use 的解释器、可控简中窗口（1920×1080） |
| [`skills/ok-nte-rotation-authoring`](skills/ok-nte-rotation-authoring/SKILL.md) | 编写外置角色轮转包、审查与迁移既有包、指引 `ok-nte` 源码贡献 | [scripts/validate_package.py](skills/ok-nte-rotation-authoring/scripts/validate_package.py)、[scripts/classify_plan.py](skills/ok-nte-rotation-authoring/scripts/classify_plan.py)、[assets/team.json](skills/ok-nte-rotation-authoring/assets/team.json)、[assets/rotation_template.py](skills/ok-nte-rotation-authoring/assets/rotation_template.py)、`references/` | 离线校验与分类仅需 Python 3.12 标准库；实机验证另需 `ok-nte` 与测轴 Skill |
| [`skills/ok-nte-rotation-benchmark`](skills/ok-nte-rotation-benchmark/SKILL.md) | 轨外之境单半场 A/B 测轴、全站双半场验收、MCP 日志汇总与基线对比 | [scripts/run_upper_benchmark.py](skills/ok-nte-rotation-benchmark/scripts/run_upper_benchmark.py)、[scripts/run_full_station_benchmark.py](skills/ok-nte-rotation-benchmark/scripts/run_full_station_benchmark.py)、[scripts/summarize_benchmark.py](skills/ok-nte-rotation-benchmark/scripts/summarize_benchmark.py)、[references/metrics.md](skills/ok-nte-rotation-benchmark/references/metrics.md) | 实机测轴需 `ok-nte`、`ok-use`、`ok-use-ok-mcp-orchestration`；离线汇总仅需 Python 3.12 标准库 |

各 Skill 的完整操作约定见对应目录下的 `SKILL.md`，使用说明见各自的 `README.md`。

## 前置依赖

以下依赖均为外部前置条件，不随本仓库捆绑或安装。已核实的兼容基线为 **`ok-script 3.0.28` / Python 3.12（`>=3.12,<3.13`）**；该基线仅表示已在上述版本组合上验证，不代表已验证更低或更高版本。

- **[ok-nte](https://github.com/BnanZ0/ok-nte)**：支持**无参 Planner API** 的当前宿主版本。当前兼容基线为 `describe_role()`、`combat_plan()`、`combat_policies()`、`switch_in_guard(from_char, has_intro)` 以及 `plan.register`、路线、保留、窗口等公开接口（见 [`references/api_reference.md`](skills/ok-nte-rotation-authoring/references/api_reference.md)）；不声明最低版本，宿主升级后请按目标版本的公开接口与工坊加载规则重新核对。实机测轴前需手动导入独立插件 trackless_realm。测轴脚本还依赖宿主的 SoundCombatContext、MCP 服务与 `logs/mcp` 运行日志结构。`$ProjectRoot` 指向宿主目录，`$ProjectPython` 指向宿主解释器。
- **[ok-use](https://github.com/ok-oldking/ok-use)**：用于观察桌面窗口并发送普通键鼠输入。`open_team.py` 必须用已安装 `ok-use` 与 Pillow 的解释器运行（`$OkUsePython`）。游戏进程为高完整性时，需获授权后以匹配权限启动服务。
- **[ok-use-ok-mcp-orchestration](https://github.com/os233/ok-use-ok-mcp-orchestration)**：用于协调 ok-use 窗口观察与 ok-nte MCP 任务执行，包括实机验收、任务重载、排查 `run` 卡住或领取失败，以及两套工具之间的输入交接。
- **Python 3.12（`>=3.12,<3.13`）**：离线校验、分类、日志汇总与单元测试均只使用标准库；`inspect_loadout.py` 采集时需要 ok-use，技能详情采集和离线复核还需要 Pillow，`open_team.py` 需要 ok-use 与 Pillow。

### 依赖自检与补齐

克隆后将所需的 `skills/<名称>` 完整目录放到 Agent 的技能目录，保留原名。离线查队、验包和日志复盘无需额外安装桌面或宿主依赖。实机验轴另装上列编排技能。下面以用户级安装为例，在 ok-nte 根目录按场景选用。单独安装编队或角色采集技能时可直接按各自 SKILL.md 检查，无需为了自检安装测轴技能。

```powershell
$skills = "$HOME/.codex/skills"
$flow = "$skills/ok-nte-rotation-benchmark/scripts/workflow.py"
$cli = "$skills/ok-use-ok-mcp-orchestration/scripts/mcp_cli.py"
.\.venv\Scripts\python.exe $flow --project . --cli $cli doctor live
.\.venv\Scripts\python.exe $flow --project . doctor ocr
$desktop = Join-Path (uv tool dir) "ok-use/Scripts/python.exe"
& $desktop $flow --project . doctor desktop
```

- `live` 查 ok-nte 源码标记、编排 CLI 路径、ok-script 和 psutil。`ocr` 查 opencv-python、numpy、onnxocr-ppocrv6 和 openvino。缺项目环境时在有匹配 uv.lock 的宿主根目录用 `uv sync --locked`，遵循宿主版本约束。
- `desktop` 查 ok-use 和 Pillow。新环境可用 `uv tool install --with Pillow ok-use`，再按上游说明配置服务。项目解释器里没有 ok-use 时优先切换到工具解释器。
- 检查只读，缺项返回 2 并给出 `missing` 和 `hints`。返回 0 只说明文件和模块可发现，不验证运行时兼容性、模型、服务、窗口或权限。实机前仍要按各技能预检。

## 角色机制参考 Wiki

按[写轴前调研清单](skills/ok-nte-rotation-authoring/references/research-sources.md)先查工坊, 再逐站核对机制并检索社区图文和视频。外部结论一律标为 `UNVERIFIED`, 核对宿主输入语义后用单变量实机 A/B 验证。

用 [fetch_workshop_refs.py](skills/ok-nte-rotation-authoring/scripts/fetch_workshop_refs.py) 在线查询或下载只读参考包（Python 3.12 标准库）。在仓库根目录运行 `python skills/ok-nte-rotation-authoring/scripts/fetch_workshop_refs.py --list --query Zero`。离线 mock 测试运行 `python -m unittest discover -s skills/ok-nte-rotation-authoring/tests -p test_fetch_workshop_refs.py -v`。

- [哔哩哔哩 Wiki](https://wiki.biligame.com/yh/)
- [Fandom](https://neverness-to-everness.fandom.com/)
- [nte.hq1.pro](https://nte.hq1.pro/)
- [everness.info](https://everness.info/zh-Hans)

## 多宿主安装

将 `skills/` 下的五个目录原样复制到宿主对应的 skills 目录，保留文件夹名称：

- `.agents/skills/`
- `~/.codex/skills/`
- `~/.codebuddy/skills/`
- `~/.claude/skills/`

五个目录为 `ok-nte-rotation-library`、`ok-nte-open-team`、`ok-nte-inspect-loadout`、`ok-nte-rotation-authoring`、`ok-nte-rotation-benchmark`。每个 Skill 目录自带 `SKILL.md` 和 `scripts/`，并按需提供 `references/` 等资源，可独立加载。避免在多个位置同时保留同名旧副本，以免宿主重复加载或命中过期版本；更新时整体替换对应目录。

## 端到端使用示例

以下为自然语言请求示例，可分别交给对应 Skill 处理：

- 编队：`用 ok-nte-open-team 打开异环编队，切到 2 队并启用，最后截图确认底部显示“已启用”。`
- 写轴：`用 ok-nte-rotation-authoring 审查这个工坊 ZIP，标出旧 API、内部访问和固定轴；按迁移对照改写成无参 Planner 写法，并分别校验目录和 ZIP。`
- 测轴：`用 ok-nte-rotation-benchmark 在轨外之境 12 站跑一次单半场 A/B 测轴，与上一轮基线对比；只通过可见 UI 和普通键鼠操作，站内已有行线时先停下询问。`
- 复盘：`只读复盘上一轮 run_id，汇总 HUD 耗时、脚本墙钟、角色动作、严格路线与告警统计。`

对应的 PowerShell 占位命令如下。先按实际位置设置占位符，不要写入或提交真实的本机路径：

```powershell
$OkUsePython = '<带 ok-use 与 Pillow 的 Python 解释器路径>'
$ProjectRoot = '<ok-nte 宿主目录>'
$ProjectPython = '<ok-nte 宿主解释器路径>'
$McpCli = '<外部 MCP CLI 脚本路径>'
$SkillsRoot = '<本仓库 skills 目录>'
$SkillRoot = '<本仓库 skills/ok-nte-rotation-benchmark 目录>'
```

### 1. 打开与切换编队

预设范围为 1–6，按实际请求只执行其中一条：

```powershell
& $OkUsePython "$SkillsRoot/ok-nte-open-team/scripts/open_team.py"
& $OkUsePython "$SkillsRoot/ok-nte-open-team/scripts/open_team.py" --team 2
& $OkUsePython "$SkillsRoot/ok-nte-open-team/scripts/open_team.py" --team 2 --enable
```

三条命令依次为仅打开、预览预设、选择并启用。启用会改变当前队伍；多窗口时先核对目标，再追加 `--hwnd <十进制句柄>`；本地排查可加 `--debug`。

### 2. 写轴校验与既有包分类

按当前阶段替换 `$PackageDir`、`$PackageZip`、`$ArchiveOrDirectory`：

```powershell
python "$SkillsRoot/ok-nte-rotation-authoring/scripts/validate_package.py" $PackageDir
python "$SkillsRoot/ok-nte-rotation-authoring/scripts/validate_package.py" $PackageZip --json
python "$SkillsRoot/ok-nte-rotation-authoring/scripts/classify_plan.py" $ArchiveOrDirectory --json
```

`validate_package.py` 用于严格工坊归档校验；`classify_plan.py` 用于对已有 ZIP/目录做静态分类和风险标记。两者都不导入或执行包内代码。

交付前可在 ZIP 校验命令追加 `--against $PackageDir --check-hooks`，核对源码一致性和 Planner 签名。

### 3. 实机测轴

环境变量由 **MCP 服务进程** 读取，须在启动服务前设置在其环境中；只修改已连接 CLI 所在终端不会生效。默认值为：`OK_NTE_BENCH_STATION=12`；`OK_NTE_BENCH_UPPER_TEAM=1`（单半场）/`3`（全站）；`OK_NTE_BENCH_LOWER_TEAM` 单半场留空、全站为 `2`；`OK_NTE_BENCH_COMBAT_TIMEOUT=360`（每半场）；`OK_NTE_BENCH_POLL_INTERVAL=2.0`；`OK_NTE_BENCH_ALLOW_LEAVE_STATION=0`。

```powershell
$env:OK_NTE_BENCH_STATION = '12'
$env:OK_NTE_BENCH_UPPER_TEAM = '1'
$env:OK_NTE_BENCH_LOWER_TEAM = ''
$env:OK_NTE_BENCH_COMBAT_TIMEOUT = '360'
$env:OK_NTE_BENCH_POLL_INTERVAL = '2.0'
$env:OK_NTE_BENCH_ALLOW_LEAVE_STATION = '0'
$env:OK_NTE_BENCH_EXIT_AFTER_UPPER = '1'

# 在宿主根目录启动（仅当尚无匹配的已连接服务时）
& $ProjectPython -m ok mcp --config src.config:config --port 0
```

在客户端终端执行预检。确认项目一致、在线、空闲，且没有其他 GUI 任务或常驻自动战斗抢占输入；任一失败就停止：

```powershell
& $ProjectPython $McpCli --project $ProjectRoot preflight --check-mcp
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp
```

**单半场测轴前必须确认 GUI 常驻触发器 `AutoCombatTask` 已关闭。** 若原先启用，先临时关闭，验收结束且脱离战斗后再恢复。否则 MCP 独占任务退出后，触发器可能接管未结束的上行或下行战斗。

Q 技能演出可能暂停 HUD 倒计时，战斗墙钟仍在计时。低 DPS 或频繁开 Q 的队伍可将单半场 `OK_NTE_BENCH_COMBAT_TIMEOUT` 设为 360–600 秒。CLI 推荐 `--timeout 900`，为启动、准备和转场留足余量。

A/B 每轮只改一个变量，路由超时与爆发手法分版本验证。后台窗口用 `mouse_down(key="right")` 长按闪避时，mock 只能验证调用顺序和释放。高伤手法能否稳定触发，须在相同窗口状态下实机复测，对比 HUD 耗时。

推荐使用[预检、单次提交、按 ID 续查和离线验收](skills/ok-nte-rotation-benchmark/references/workflow.md)。使用 `workflow.py` 提交后跳过下面的旧版提交命令。

每轮只选一个入口。单半场默认 `OK_NTE_BENCH_EXIT_AFTER_UPPER=1`，上行清站并严格确认进入下行线后自动退回站台。设为 `0` 则停在下行线。开跑前仍由 `OK_NTE_BENCH_ALLOW_LEAVE_STATION=0` 保护已有挑战。全站连打上下行，清站后应返回 `station_cleared`。全站 CLI `--timeout` 至少覆盖 `COMBAT_TIMEOUT * 2 + 120` 秒并另留启动余量，推荐 `1200`：

```powershell
& $ProjectPython $McpCli --project $ProjectRoot run-task "$SkillRoot\scripts\run_upper_benchmark.py" --wait --timeout 900
& $ProjectPython $McpCli --project $ProjectRoot run-task "$SkillRoot\scripts\run_full_station_benchmark.py" --wait --timeout 1200
```

保存返回的 run_id。任务排队、运行、停止中或状态未知时禁止 ok-use 输入和抢焦点；超时不会自动停止任务，应先按同一 ID 查询，不要重投。

### 4. 汇总与前后对比

将 `$run` 和 `$base` 分别设为本轮与基线的运行 ID。`--project` 会定位到 `<项目>/logs/mcp/<run>`；`--log-root` 直接指定日志根目录，两者互斥。`--baseline` 在有完整可比较数据时输出本轮减基线的差值；`--include-excerpts` 输出告警摘录，默认仅统计类别与数量：

```powershell
$run = '<本轮运行 ID>'
$base = '<基线运行 ID>'

& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --baseline $base
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --log-root "$ProjectRoot\logs\mcp" --json
& $ProjectPython "$SkillRoot\scripts\summarize_benchmark.py" $run --project $ProjectRoot --include-excerpts
```

离线汇总只依赖标准库，也可以在任意装有 Python 3.12 的环境执行。

## 离线单元测试

在仓库根目录执行以下 5 条命令：

```powershell
python -m unittest discover -s tests -v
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
