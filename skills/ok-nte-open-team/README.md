# ok-nte-open-team

通过 [ok-use](https://github.com/ok-oldking/ok-use) 在当前可控的游戏窗口中打开《异环》/NTE 的大世界编队页，按编号选择预设队伍，并可按需点击启用。只使用可见 UI、截图与普通前台键鼠输入。

本 Skill 收录于 [ok-nte-rotation-skills](https://github.com/os233/ok-nte-rotation-skills)。完整操作约定、路径与核验要求见 [SKILL.md](SKILL.md)，实现位于 [scripts/open_team.py](scripts/open_team.py)。

## 三种模式

`$OkUsePython` 指向已安装 `ok-use` 与 Pillow 的解释器，`<skill-dir>` 指向本 Skill 目录。按实际请求只执行其中一条：

```powershell
& $OkUsePython "<skill-dir>/scripts/open_team.py"
& $OkUsePython "<skill-dir>/scripts/open_team.py" --team 2
& $OkUsePython "<skill-dir>/scripts/open_team.py" --team 2 --enable
```

| 模式 | 参数 | 行为 |
| --- | --- | --- |
| 仅打开编队 | 无 | 打开编队页，不选择预设 |
| 预览预设 | `--team N` | 选中编号 1–6 的预设并留在编队页，不点击启用；预览已生效的预设时看到“已启用”也正常 |
| 选择并启用 | `--team N --enable` | 选中预设并点击启用，直到确认按钮已启用；启用会改变当前队伍 |

`--enable` 必须与 `--team` 同时使用。

## 常用参数

- `--team 1..6`：目标大世界编队预设编号。
- `--hwnd <十进制句柄>`：多窗口或进程/标题匹配不唯一时，指定唯一目标窗口。默认按进程 `HTGame.exe` 或窗口标题匹配；匹配数不为 1 时脚本报错停止。
- `--window <标题片段>`：默认 `异环`，用于标题匹配。
- `--max-wait <秒>`：有限正数，默认 30；超时会报错并提示先核实现场。
- `--debug`：输出窗口句柄（HWND）和异常堆栈，仅用于本地排查，可能暴露句柄与本机信息。

脚本按 16:9 客户区缩放至宽 1100 的坐标操作，并使用前台输入向 ok-use 传递 `keep_focus=True`，焦点表现取决于运行环境。

## 前置条件

- 使用已安装 `ok-use` 与 Pillow 的 Python 解释器（`$OkUsePython`）；脚本通过 `ok_use.client.connect()` 连接当前会话。
- 运行前确认 MCP 没有排队、运行、停止中或状态未知的任务；等终态确认并执行 `assert-idle --check-mcp` 成功后，再进行截图或前台键鼠输入，避免抢焦点。
- 游戏窗口为 `1920x1080`、16:9 客户区，简中客户端窗口，位于前台并允许前台输入。
- 从大世界开始，或编队页已打开；战斗、副本或其他菜单中应先停止并报告。
- 大世界路径为 J、Esc、Esc、手机编队按钮；多窗口时先核对目标，再用 `--hwnd` 指定。

运行结束后需重新截图核对标题、左侧高亮与底部按钮。亮度只能推断按钮状态，无法验证高亮编号；启用后应显示“已启用”。遇到超时、遮挡或布局变化，先核实现场再决定是否重试。

## 独立单测

在仓库根目录执行：

```powershell
python -m unittest discover -s skills/ok-nte-open-team/tests -v
```

单测使用 mock，不连接 `ok-use` 或游戏；通过仅表示脚本逻辑正确，不代表实机窗口操作已验证。
