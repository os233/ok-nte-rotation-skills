# ok-nte-rotation-skills

用这五个技能为《异环》写 [ok-nte](https://github.com/BnanZ0/ok-nte) 外置轮转（轴）、检查工坊包、复盘测轴记录。第一次写轴，从[单角色模板和打包示例](skills/ok-nte-rotation-authoring/README.md)开始。

## 先在本地试两条命令

在仓库根目录打开 PowerShell，使用 Python 3.12。两条命令可以单独运行，只读随仓文件，无需安装技能、启动游戏或连接 MCP。

```powershell
python -B skills/ok-nte-rotation-authoring/scripts/validate_package.py skills/ok-nte-rotation-authoring/assets --check-hooks
python -B -X utf8 skills/ok-nte-rotation-library/scripts/wish.py --brief '只读复盘队伍五'
```

- 第一条输出 `OK`，说明示例清单、源码和可静态识别的签名通过检查。它不会导入角色，也不能确认伤害或运行时兼容性。
- 第二条返回 JSON。看 `teams` 中的队号和 `routes` 中的建议入口。`mode=plan_only`、`submitted=false` 表示只生成计划。真正复盘还需要原运行 ID 和本机日志。

## 直接说想做什么

安装后可以用下列说法向助手提要求。`wish.py` 只按关键词查队和建议步骤，表中任务也可以直接交给相应技能。只查队、写包或复盘时，保留现有安装和游戏状态。

| 你可以这样说 | 对应入口 | 交付或边界 |
| --- | --- | --- |
| “查黯星队，列出可能的阵容。” | [队伍经验库](skills/ok-nte-rotation-library/SKILL.md) | 查本地历史卡片。多队命中时先核对槽序 |
| “给队伍五离线写轴，只交 ZIP，不安装。” | [写轴与验包](skills/ok-nte-rotation-authoring/README.md) | 确认角色和形态，写出动作与失败分支，校验目录和 ZIP |
| “给测试包改名，附上写轴链接，准备工坊投稿。” | [改名、预览和发布](skills/ok-nte-rotation-authoring/README.md#工坊投稿) | 预览归组、版本和槽序，生成 ZIP 与 PR 正文。仅显式授权后对外投稿 |
| “只审这个工坊包，找出旧接口和固定轴。” | [审包与迁移](skills/ok-nte-rotation-authoring/references/legacy-and-fixed-axis.md) | 静态阅读。未经审查的第三方 Python 不导入、不运行 |
| “查早雾 E 的各级倍率。” | [技能检索](skills/ok-nte-rotation-authoring/references/skill-lookup.md) | 查公开页面需联网。实装等级以本人已核实的角色页为准 |
| “按原 ID 看上次哪里慢，别动游戏。” | [日志复盘](skills/ok-nte-rotation-benchmark/README.md) | 先分站型，再看采样、动作与告警。缺证据就标未知 |
| “用已有截图核对 1 号位的弧盘。” | [配装与档案](skills/ok-nte-inspect-loadout/README.md) | 先读已有材料。重新采集会操作游戏，须单独获准 |
| “打开编队，预览 2 队，不启用。” | [大世界编队](skills/ok-nte-open-team/README.md) | 需要前台操作授权。预览和启用分开 |
| “第 12 站只测中行一次，保留已有成绩。” | [单路测轴](skills/ok-nte-rotation-benchmark/references/workflow.md#单路测轴) | 实机操作。已有成绩默认跳过，重置另需明确授权 |

历史队号、游戏预设、角色位置、工坊 `index` 是不同的编号。比如第 1 个角色在 `team.json` 中是 `index: 0`。要解释某场实际跑了哪份轴，先查[角色与实现的绑定](skills/ok-nte-rotation-authoring/references/api_reference.md#队伍加载与战斗入口)。

## 获取与安装

已有源码可跳过下载。只有克隆仓库需要联网，复制本地技能目录可以离线完成。

```powershell
git clone https://github.com/os233/ok-nte-rotation-skills.git
Set-Location ok-nte-rotation-skills
```

1. 从 [skills/](skills/) 中按需选择完整目录。只写轴可单装 `ok-nte-rotation-authoring`，按队号接手再加 `ok-nte-rotation-library`。测轴、编队和采集分别用 `ok-nte-rotation-benchmark`、`ok-nte-open-team`、`ok-nte-inspect-loadout`。
2. 复制到助手支持的一个技能根目录，如项目的 `.agents/skills/`，或客户端使用的 `~/.codex/skills/`、`~/.codebuddy/skills/`、`~/.claude/skills/`。安装后应能直接找到 `<技能根>/ok-nte-rotation-authoring/SKILL.md`。保留同级 `scripts/` 和随附的 `assets/`、`references/`、`teams/`，避免再套一层 `skills/`。
3. 按客户端方式重新加载并检查技能列表。更新前保留本地修改，核对实际加载位置，避免同名旧副本。**安装技能不会把外置包安装到游戏宿主。**

`SKILL.md` 说明助手的执行步骤。提供 README 的技能还附有面向使用者的示例。下文所说的宿主是 ok-nte。技能内示例默认从对应技能目录运行，测轴实机命令按指南切到宿主根目录。

## 写完第一份轴

1. 参照[学习路线](skills/ok-nte-rotation-authoring/references/learning-map.md)，先在独立目录改一名角色。模板的普通入口先试 Q，成功后普攻并返回，失败才尝试 E。
2. 查[当前接口](skills/ok-nte-rotation-authoring/references/api_reference.md)与[合轴清单](skills/ok-nte-rotation-authoring/references/synergy-checklist.md)，为每个动作写明条件、保留、超时和失败出口。可按[调研清单](skills/ok-nte-rotation-authoring/references/research-sources.md)查[社区出招表](https://github.com/BnanZ0/ok-nte-char-code)，外部结论先标 `UNVERIFIED`。
3. [验目录、打包、核对 ZIP](skills/ok-nte-rotation-authoring/README.md#从模板到-zip)。交付时列出支持的宿主接口、槽序、动作、验证结果和未测项。只要求写轴时到此为止。

## 实机前再看

- **依赖按任务准备。** 编队和采集使用 [ok-use](https://github.com/ok-oldking/ok-use)，编队、详情采集和图片复核还需 Pillow。离线 OCR 另见[角色建档](skills/ok-nte-inspect-loadout/profile.md)。实机测轴还需支持当前 Planner 的宿主、[轨外之境插件](https://github.com/os233/ok-nte-trackless-realm)和 [MCP 编排技能](https://github.com/os233/ok-use-ok-mcp-orchestration)。按[依赖自检](skills/ok-nte-rotation-benchmark/SKILL.md#按场景检查依赖)核对目标环境，版本约束以目标宿主为准。
- **先分站型。** 新版限时第 12 站用[三路终点站](skills/ok-nte-rotation-benchmark/references/workflow.md#三路终点站)。`upper` / `full` 模式仅用于已确认的双半场站。旧第 12 站双半场数据可查[历史记录](skills/ok-nte-rotation-benchmark/references/history.md)。
- **一次只交给一个操作者。** 只使用获准窗口的可见界面、截图、OCR 和普通键鼠，不读写游戏内存。编队和采集需要前台，测轴按[操作指南](skills/ok-nte-rotation-benchmark/references/workflow.md)保持后台。MCP 排队、运行、停止中或状态未知时不接管输入。超时查原 ID，确认终态和空闲后再交接。
- **保护现场和隐私。** 安装、改队、退出已有挑战、重置、消费与发布须核对各自授权。截图、档案、日志和本机配置留在仓外。对外分享前复查摘录，去掉账号、令牌和本机路径。

## 离线单元测试

在仓库根目录可分组运行以下测试。

```powershell
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s skills/ok-nte-rotation-library/tests -v
python -B -m unittest discover -s skills/ok-nte-open-team/tests -v
python -B -m unittest discover -s skills/ok-nte-inspect-loadout/tests -v
python -B -m unittest discover -s skills/ok-nte-rotation-authoring/tests -v
python -B -m unittest discover -s skills/ok-nte-rotation-benchmark/tests -v
```

测试使用模拟对象和临时目录，不连接游戏、ok-use 或 MCP 服务。实际出招、编队和通关结果仍需实机验证。

## 项目记录

[变更记录](CHANGELOG.md) · [MIT 许可证](LICENSE)
