---
name: ok-nte-open-team
description: Use ok-use to open the in-game team (编队) screen in 异环/NTE, select a preset team by number, and optionally enable it as the active team. Use when asked to open the team, switch to team 2/3/4, enable a team, or verify the active team through the visible UI.
---

# 大世界编队

## 首次使用与环境变更

桌面采集或操作前由 Agent 自动用 ok-use 独立解释器检查所需模块。完整桌面环境用 `& $OkUsePython -c "import ok_use.client, PIL.Image"`。缺项先切换到已有工具环境。新环境可用 `uv tool install --with Pillow ok-use`，再按 [ok-use](https://github.com/ok-oldking/ok-use) 说明配置服务。未经授权不安装。检查通过后仍需确认窗口可控。

## 操作范围

若与 MCP 共用窗口, 按 [ok-use-ok-mcp-orchestration](https://github.com/os233/ok-use-ok-mcp-orchestration) 串行交接。确认相关任务终态并通过 `assert-idle --check-mcp`（已知 ID 时加 `--run-id $run`）后才接管。排队、运行、停止中或状态未知时禁止输入和抢焦点。

只在用户授权的可控窗口上操作。确认当前是大世界或编队页，战斗、副本或其他菜单中先停止并报告，未经授权不得退出挑战。`$OkUsePython` 指向已安装 [ok-use](https://github.com/ok-oldking/ok-use) 与 Pillow 的解释器，替换 `<skill-dir>` 为 [ok-nte-rotation-skills](https://github.com/os233/ok-nte-rotation-skills) 中的 `skills/ok-nte-open-team` 目录或其安装目录。

```powershell
& $OkUsePython "<skill-dir>/scripts/open_team.py"
& $OkUsePython "<skill-dir>/scripts/open_team.py" --team 2
& $OkUsePython "<skill-dir>/scripts/open_team.py" --team 2 --enable
```

三条命令依次为仅打开、预览预设、选择并启用。只执行符合请求的一条。预设范围 1–6，启用会改变当前队伍。预览已生效的预设时看到“已启用”也正常。

大世界路径为 J、Esc、Esc、手机编队按钮。脚本按 16:9 客户区缩放至宽 1100 的坐标操作，使用前台输入并向 ok-use 传递 `keep_focus=True`，焦点表现取决于运行环境。多窗口时先核对目标，再用 `--hwnd` 指定十进制句柄。`--max-wait` 指定正秒数，默认 30。`--debug` 会暴露句柄和堆栈，只用于本地排查。

运行结束后重新截图核对标题、左侧高亮和底部按钮。亮度只能推断按钮状态，无法验证高亮编号。启用后应显示“已启用”。遇到超时、遮挡或布局变化，先核实现场再决定是否重试。遇到瞬态 `Team screen lost, check the game`，确认游戏画面稳定后重试一次。
