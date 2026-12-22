---
name: ok-nte-inspect-loadout
description: 查询本人游戏角色技能页、异能详情、实装技能等级、描述、分段倍率、冷却和资源，或写轴前需要核查异环当前队伍实际配装时，用 ok-use 前台截图采集 1–4 号位的弧盘、空幕、卡带、觉醒或信息面板，供多模态读图确认 Buff 与 R 冷却。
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

## 核对游戏技能页

用户只问公开机制时用[写轴检索](../ok-nte-rotation-authoring/references/skill-lookup.md)。需要实装证据时先按上文核实授权、窗口、任务空闲、当前阵容和槽位。不要为查技能切换预设。角色列表包含非队伍成员，须读头像或信息页确认身份。

```powershell
& $OkUsePython scripts/inspect_loadout.py --out ./overview --slots 1 --tabs info,skills
& $OkUsePython scripts/inspect_loadout.py --out ./detail --slots 1 --tabs skills --skill e --scrolls 2 --delay 1
```

每次新建空目录。`skills` 打开异能总览。`--skill a/e/q/support` 四选一，须单独使用 `--tabs skills`。每个槽先存总览，再分别保存描述和属性首屏。`--scrolls` 为每栏向下滚动的额外次数（0–8），多页有重叠，未见末尾就注明局部。每页读图确认高亮、技能名、当前 Lv.、形态和效果名。`--keep-open` 停留在总览。被动与角色特性用已授权的逐步看图方式核查。

1100×619 坐标帧下，异能页签位于 (55,353)，A/E/Q/援护图标依次为 (560,275)、(664,275)、(767,275)、(570,454)。详情会改变布局，描述和属性位于 (835,140)、(988,140)，只在说明区域滚动。禁止点击下一级、材料、升级和突破。遇到弹窗或布局不符立即停。当前标定已实测妮夏 E，其他角色及满级布局需先看图确认。

按 `manifest.json` 顺序读 `slot1_skills_e_description_0.png` 和 `slot1_skills_e_attributes_0.png` 等。上方当前等级与下方升级目标分开。普通段、强化段、资源、心灵伤害、环合值和冷却分行。部分遮挡不补猜。仅在本机读图，禁止上传原图、UID 或本机路径。完成后复核返回大世界。
