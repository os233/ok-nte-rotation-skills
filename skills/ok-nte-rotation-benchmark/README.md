# 轨外之境测轴与复盘

**只问哪里慢，先读原记录。** 有运行 ID 就沿用它，回执丢失时先找回原局。需要新跑时，先确认站型、实际加载的角色实现和本轮授权。

## 先试离线计划

在 `skills/ok-nte-rotation-benchmark` 目录用 Python 3.12 运行。无需游戏、插件或 MCP 服务。

```powershell
python -B -X utf8 scripts/workflow.py --project . terminal-plan
```

`--project .` 指当前目录。这里通常没有宿主配置，`config_found=false` 表示用了默认设置。没给成绩时 `all_pending_assumed=true`，三路都列入待打。`submitted=false` 表示未提交任务。要查实际配置，把 `.` 换成 ok-nte 根目录，另按[三路终点站](references/workflow.md#三路终点站)传入已核实的保存用时。

## 测轴前缺头像或要核对练度

用 [prepare 只读检查](references/prepare.md)列出每队缺项。单上行只查上行，全站分队核对。按需切一次队完成头像补录与角色页采集，恢复后重新预检。只验现成轴默认跳过练度页。

## 已有记录怎么查

以下命令都在本技能目录执行。`$ProjectRoot` 指向含 `logs/mcp/` 的宿主根目录，`$run`、`$base` 分别为本轮和基线的真实运行 ID。按需求选一条，只有一局时省略 `--baseline $base`。

```powershell
python -B scripts/summarize_benchmark.py $run --project $ProjectRoot --json
python -B scripts/workflow.py --project $ProjectRoot review $run --baseline $base
python -B scripts/workflow.py --project $ProjectRoot history $base $run --vs-first
```

| 要回答的问题 | 选哪个入口 | 先看什么 |
| --- | --- | --- |
| 双半场或只打上行，某局做了什么 | [summarize_benchmark.py](scripts/summarize_benchmark.py) | 终态、HUD 首尾、墙钟、动作、严格路线与告警。旧记录缺项保留未知 |
| 与基线能否比较 | [review](references/workflow.md#3-离线验收与多轮比较) | `accepted`、`reasons`、`inspect_ids` 和源码分组。诊断局加 `--diagnostic`，不计入速度比较 |
| 几次进站或退站慢在哪 | [history](references/history.md) | 按旧到新传 ID，先看排除项。导出时用 `--output` 指定全新目录 |
| 第 12 站三路各自成绩 | [terminal](references/workflow.md#三路终点站) | 保存用时、战斗调用、任务总时长分开看。旧双半场样本仍用 `history` |
| 连站寻路或前台切换 | [itinerary](references/history.md#连站数据与单站数据) · [focus](references/workflow.md#焦点监测与收尾) | 对照原局时间线。缺观测不能断言全程后台 |

- `summarize_benchmark.py` 接受 ID 或运行目录。`--project` 与 `--log-root` 二选一，后者直接指定日志根目录。加 `--baseline` 可看本轮减基线的差值。`--include-excerpts` 每类最多摘录 3 条错误或警告，分享前仍须人工脱敏。
- [workflow.py](scripts/workflow.py) 的复盘命令按 ID 读取 `logs/mcp/<ID>`。保留 `status.json`、`run.log` 及存在时的 `benchmark.json`。`review`、`history` 和 `terminal-plan` 无需编排脚本。`terminal`、`itinerary`、`focus` 和 `review --with-focus` 还需在子命令前传 `--cli $McpCli`，由可信的编排脚本读取本地记录。
- 按[指标口径](references/metrics.md)固定站点、队伍、装备、窗口、声音与采样条件，每次只换一个变量。分组列出样本量、成功和达标比例、成功样本的中位数与范围。诊断局、环境故障、业务失败分开报告。参考[队伍 5 与 6 案例](references/nitsa-benchmark.md)。

## 获准实机后选一条路线

实机需要 [ok-nte](https://github.com/BnanZ0/ok-nte)、手动导入的 [trackless_realm 插件](https://github.com/os233/ok-nte-trackless-realm)、[ok-use](https://github.com/ok-oldking/ok-use) 和 [MCP 编排技能](https://github.com/os233/ok-use-ok-mcp-orchestration)。先读[安装与预检](SKILL.md#2-安装与启用)。下表列的是工作流参数，脚本由 MCP 执行。

**选轴方式**　测轴不使用全局固定队。所有模式遇到固定队冲突会停止。通常在角色中心选择「自动匹配」，让目标游戏预设的战斗轴保持「未绑定」，按实际头像和阵容选轴。同阵容有多套方案且必须测指定版本时，用支持整队加载的轨外插件显式绑定目标方案。单上行只读取上行绑定，全站读取上下行绑定，终点站单路按现场头像识别。先检查预检回执中的 rotations，再核对运行日志里的四槽实现。

| 已确认的站型与目标 | 入口 | 结束时核对 |
| --- | --- | --- |
| 第 12 站三路终点站，只测一路 | [lane](references/workflow.md#单路测轴) 选 `upper`、`middle` 或 `lower` | 沿用该行四人，默认保留已有成绩。核对所选路线、有效样本与其他行成绩 |
| 双半场站，只打上行 | [submit --mode upper](references/workflow.md#1-预检和单次提交) | 先关闭常驻自动战斗。核对 `upper_cleared`、切入下行、退站及[编队恢复](references/workflow.md#编队收尾) |
| 双半场站，验收全站 | [submit --mode full](references/workflow.md#1-预检和单次提交) | 确认允许结束本轮行程。核对两半场、`station_cleared` 和退站画面 |

`start --check-only` 检查启动权限。`start` 可能启动服务，`lane` 和 `submit` 不带 `--execute` 时仍会检查在线实例并预热截图。以上都属于实机流程。每轮只交给一人提交一次，保存 ID，超时按[原 ID 续查](references/workflow.md#2-按-id-续查)。确认终态、空闲和画面后再[收尾](references/workflow.md#焦点监测与收尾)。

严格测轴请用 [workflow.py 预检和单次提交](references/workflow.md#1-预检和单次提交)，带上原回执的 plan_id、pid、latest_id。请勿直接提交入口脚本。独立离线测试可在本技能目录运行 `python -B -m unittest discover -s tests -v`，模拟通过不能证明实际通关。
