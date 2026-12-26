# Changelog

本项目的变更记录遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 的格式，版本号采用语义化版本。

## [Unreleased]

- 单上行和全站按角色源码分组复盘，保留逐局回退阈值。可选 `review --with-focus` 区分前台事件与采样。
- 单测上行默认记录套队后识别到的下行槽位，收尾时单独核对站内编队。

- 支持“队3”简写，独立解析上下行预设。六张队伍卡分开记录工坊源码、候选、未定版观察与全站样本。
- 单测上行时提前检查下行是否为空。执行提交需同步升级 ok-use-ok-mcp-orchestration，实际提交客户端会复核进程和最新记录。

- 新增全站历史对比和六轮复盘，按队伍筛选，分别诊断进场、转场、战斗、结算和退站，导出 CSV 与 Markdown。

- 增加角色扩展面板、离线 OCR 档案、证据复核与检索，区分实机角色采集和战斗测轴。

- 角色页支持多技能分页、首屏回滚、采集预览和离线复核。公开检索支持按技能分别指定等级、批量提取被动、区分同名形态和报告缺项。

- 新增队伍经验库、自然语言查询、角色公开技能检索与游戏异能页分栏采集。验轴支持 BENCH5 连段和重击统计。

### 新增

- 验包可选检查 Planner 方法签名与交付包字节一致性。测轴增加 `workflow.py` 预检、单次提交、按 ID 续查、多轮验收与回退建议，保留原命令。
- 对比排除不同预设、角色实现和采样条件，统一双半场 HUD 异常检测，汇总妮夏重击及闪避记录。

- 增补[妮夏队伍 5、6 的测轴复盘](skills/ok-nte-rotation-benchmark/references/nitsa-benchmark.md)与[重击、连段和交接核验](skills/ok-nte-rotation-authoring/references/synergy-checklist.md)。
- 新增 [ok-nte-inspect-loadout](skills/ok-nte-inspect-loadout/SKILL.md)，写轴前可采集当前队伍配装截图，核对弧盘、空幕 Buff 与觉醒。
- 写轴前按实际配装核查空幕、驱动块套装和弧盘效果，合轴时检查触发顺序与爆发窗口。

### 修复

- 上行线 HUD 倒计时遇到连续两次自洽的离群读数时自动重锚，避免单帧低读数锁死后续采样。
- 工坊下载遇到 HTTP 403、404 时给出针对性提示，单上行测轴过滤 HUD 倒计时突变并记录日志。

## [0.1.0] - 2026-12-21

初始开源版本。已核实的兼容基线为 `ok-script 3.0.28` / Python 3.12（`>=3.12,<3.13`），不代表已验证更低或更高版本。

### 新增

- **`ok-nte-open-team`**：通过可见 UI 与普通前台键鼠输入打开《异环》/NTE 大世界编队页，按编号选择预设队伍，并可选启用。
  - `open_team.py` 支持无参仅打开、`--team 1..6` 预览预设、`--team N --enable` 选择并启用；`--enable` 必须与 `--team` 同时使用。
  - 启用按钮状态按亮度比例做三态判定（`enabled` / `ready` / `unknown`），仅在确认 `ready` 时点击启用，出现 `unknown` 时停止并报告。
- **`ok-nte-rotation-authoring`**：编写外置角色轮转包、审查与迁移既有包、指引 `ok-nte` 源码贡献。
  - `validate_package.py` 提供严格工坊归档校验，包括扁平根目录与文件数量/体积限制、`team.json` 清单字段、槽位与外部实现声明、实际文件集合一致性、`.py` 语法与顶层类检查。
  - `classify_plan.py` 对已有 ZIP/目录做静态分类，识别新/旧 API、内部访问与固定轴风险。
  - 提供无参 Planner API 模板、团队清单模板及 `references/` 参考文档。
- **`ok-nte-rotation-benchmark`**：在轨外之境执行单半场 A/B 测轴与全站双半场验收，并离线汇总 MCP 日志、对比基线。
  - `run_upper_benchmark.py` 与 `run_full_station_benchmark.py` 作为 MCP `run-task` 入口，通过环境变量配置站点、预设队伍、超时与轮询间隔。
  - `summarize_benchmark.py` 读取 `logs/mcp` 运行产物，汇总 HUD 耗时、脚本墙钟、角色动作、严格路线与告警，支持 `--json` 与 `--baseline` 差值对比。
- 仓库级与各 Skill 独立的离线单元测试，共 **33 项**，使用 mock 与临时目录，不连接游戏、`ok-use` 或 MCP 服务。

### 安全与脱敏边界

- **可见 UI 与普通键鼠**：仅在授权窗口上通过可见界面、截图、OCR 与前台键鼠操作，不读写游戏内存，不绕过挑战规则。
- **默认不退出挑战**：测轴脚本发现角色已在站内行线时默认停止；只有用户明确授权该次退出，才可在 MCP 服务启动前设置 `OK_NTE_BENCH_ALLOW_LEAVE_STATION=1`，完成后恢复为 `0`。
- **日志摘录默认脱敏**：`summarize_benchmark.py` 默认只统计告警类别与数量；`--include-excerpts` 仅做基础脱敏（用户目录、令牌、Bearer 等），分享前仍需人工复查。
- **输入串行交接**：MCP 任务排队、运行、停止中或状态未知时禁止 ok-use 输入和抢焦点，须确认终态并执行 `assert-idle --check-mcp --run-id` 成功后再操作。
- **静态检查边界**：`validate_package.py` 与 `classify_plan.py` 不导入或执行包内代码，无法确认运行时兼容性或代码安全；陌生源码只做静态阅读。

### 验证

- 33 项离线单元测试通过，覆盖归档校验、包分类、编队状态判定、测轴入口逻辑与日志汇总逻辑。
- 使用真实 `logs/mcp` 运行产物对 `summarize_benchmark.py` 做了离线汇总冒烟，验证了运行目录定位、指标汇总与告警统计/摘录输出。

### 未验收项

- **实机键鼠编队与 MCP 在线测轴尚未在本次发布中验收**。离线单测与真实日志汇总冒烟仅覆盖脚本逻辑、校验规则与离线解析，不代表实机编队操作、在线测轴或全站通关已经验证。

[0.1.0]: https://github.com/os233/ok-nte-rotation-skills/releases/tag/v0.1.0
