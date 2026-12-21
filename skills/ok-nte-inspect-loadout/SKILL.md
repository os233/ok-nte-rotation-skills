---
name: ok-nte-inspect-loadout
description: 写轴前需要核查异环当前队伍实际配装时，用 ok-use 前台截图采集 1–4 号位的弧盘、空幕、卡带、觉醒或信息面板，供多模态读图确认 Buff 与 R 冷却。
---

# 采集当前队伍配装

只对已授权的游戏窗口使用可见 UI、前台键鼠和截图。零 OCR，零内存读取。脚本不切换预设队伍，不解析文字。

## 串行交接

先确认游戏处于大世界、简中、1920×1080 客户区（16:9），窗口可见、未最小化且可控。若已在角色界面，加 `--already-open`。战斗、其他菜单或弹窗中停止。脚本无法识别当前页面。

在本 Skill 目录运行。将 `$ProjectPython`、`$McpCli`、`$ProjectRoot` 分别指向宿主解释器、编排工具 mcp_cli.py 和 ok-nte 根目录，`$OkUsePython` 指向装有 ok-use 的解释器。

```powershell
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp
if ($LASTEXITCODE -ne 0) { throw 'MCP idle check failed' }
& $OkUsePython scripts/inspect_loadout.py --out ./loadout --slots 1,2,3,4 --tabs arc,drive,awakening
```

必须确认无活跃 MCP 任务后才可截图和输入。排队、运行、停止中或状态未知时停止。采集期间保持独占前台，不并发启动 MCP 任务。结束后确认已回到大世界再交回输入。

## 参数与坐标

- `--out` 必填，自动创建目录。用新目录避免覆盖同名文件或混入上轮截图。
- `--window` 按标题子串匹配，默认 `异环`。多窗口用十进制 `--hwnd` 指定唯一句柄，优先于标题。
- `--slots` 默认 `1,2,3,4`，`--tabs` 默认 `arc,drive`，均按传入顺序采集，逗号分隔且不重复。可加 `info`（信息）、`awakening`（觉醒）。
- 默认按 `c` 打开角色界面，`--already-open` 跳过。默认结束或采集中途出错时尝试按 `Esc` 退出，`--keep-open` 保留页面。
- `--delay` 为打开或点击后的等待秒数，默认 0.6，须为有限正数。转场慢时调大。`--save-max-size` 为保存长边上限，默认 1600，可设为 1100。

2026-12-21 标定。每次点击前以 `max_size=1100` 重建 1100×619 坐标帧。先点右侧槽位（x=1055，1–4 号 y=118、196、276、356），再点左侧页签（x=55，info、arc、drive、awakening 的 y=145、197、250、300）。弧盘和空幕无需点子按钮。

## 读图核查

按 `manifest.json` 数组顺序查看 `slot{n}_{tab}.png`。每项仅含相对文件名 `file`、槽位 `slot`、页签 `tab`、保存帧像素尺寸 `width` 和 `height`、UTC 时间 `captured_at`。截图可能包含账号信息，保留在本地。

先确认角色与页签高亮，再读弧盘名称、等级、混频阶数、被动与 R 调弧冷却，核对空幕基础属性、卡带套装名和 [2] / [4] Buff 的触发条件与持续时间。需要时核对觉醒。错页或文字不清时标记未确认并重采，勿据文件名推断实际穿戴。
