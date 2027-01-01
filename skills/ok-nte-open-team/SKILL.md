---
name: ok-nte-open-team
description: Use ok-use to open the in-game team (编队) screen in 异环/NTE, select a preset team by number, and optionally enable it as the active team. Use when asked to open the team, switch to team 2/3/4, enable a team, or verify the active team through the visible UI.
---

# 大世界编队

## 首次使用与环境变更

桌面采集或操作前由 Agent 自动用 ok-use 独立解释器检查所需模块。完整桌面环境用 `& $OkUsePython -c "import ok_use.client, PIL.Image"`。缺项先切换到已有工具环境。新环境可用 `uv tool install --with Pillow ok-use`，再按 [ok-use](https://github.com/ok-oldking/ok-use) 说明配置服务。未经授权不安装。检查通过后仍需确认窗口可控。

## 配合测轴

按[准备清单](../ok-nte-rotation-benchmark/references/prepare.md)操作时，记录并核实原活动队号，目标取自本轮 `visit.preset`。启用前后分别核实高亮编号与阵容。已启用目标队时不重复切队。头像和练度共用一次访问，结束后检查原队恢复。

## 后台打开编队页

仅本轮允许 ok-use 后台操作、已确认普通大世界且空闲独占时使用。先按下面的交接规则核实 MCP。传入已核实的游戏句柄、现有 ok-use 服务 PID 和可信宿主路径。若已经在手机页或编队页，去掉 `--from-world`。此选项允许从已确认的大世界按一次 Esc。

```powershell
& $OkUsePython -B scripts/open_team.py --background --hwnd $gameHwnd --ok-use-pid $server --project $ProjectRoot --from-world
```

脚本按 16:9 截图调用宿主已有的 OnnxOCR 和 OpenVINO。两帧核对「编队」与手机页其他文字，再检查按钮区域是否变化。后台按下、松开各一次，必须同时读到「快速编队」和「启用」或「已启用」才报告已打开。不抢焦点、不自动转前台、不改队。未切页时检查现状，不重复点。下一步按准备清单核对高亮、四槽与已启用状态。只允许后台时禁止改用下面的前台预设脚本。

## 操作范围

若与 MCP 共用窗口，按 [ok-use-ok-mcp-orchestration](https://github.com/os233/ok-use-ok-mcp-orchestration) 串行交接。确认相关任务终态并通过 `assert-idle --check-mcp`（已知 ID 时加 `--run-id $run`）后才接管。排队、运行、停止中或状态未知时禁止输入和抢焦点。

只在用户授权的可控窗口上操作。确认当前是大世界或编队页，战斗、副本或其他菜单中先停止并报告，未经授权不得退出挑战。`$OkUsePython` 指向已安装 [ok-use](https://github.com/ok-oldking/ok-use) 与 Pillow 的解释器。以下命令在 `skills/ok-nte-open-team` 或对应安装目录运行，均会操作前台。只看参数用 `python -B scripts/open_team.py --help`。

```powershell
& $OkUsePython scripts/open_team.py
& $OkUsePython scripts/open_team.py --team 2
& $OkUsePython scripts/open_team.py --team 2 --enable
```

三条命令依次为仅打开、预览预设、选择并启用。只执行符合请求的一条。预设范围 1–6，启用会改变当前队伍。预览已生效的预设时看到“已启用”也正常。

大世界路径为 J、Esc、Esc、手机编队按钮。脚本按 16:9 客户区缩放至宽 1100 的坐标操作，使用前台输入并向 ok-use 传递 `keep_focus=True`，焦点表现取决于运行环境。多窗口时先核对目标，再用 `--hwnd` 指定十进制句柄。`--max-wait` 指定正秒数，默认 30。`--debug` 会暴露句柄和堆栈，只用于本地排查。

运行结束后重新截图核对标题、左侧高亮和底部按钮。亮度只能推断按钮状态，无法验证高亮编号。启用后应显示“已启用”。遇到超时、遮挡或布局变化，先核实现场再决定是否重试。遇到瞬态 `Team screen lost, check the game`，确认游戏画面稳定后重试一次。
