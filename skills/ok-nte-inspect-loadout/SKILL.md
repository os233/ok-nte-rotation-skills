---
name: ok-nte-inspect-loadout
description: 建立或检索异环角色档案、读取卡带词条、被动技能、角色特性与觉醒效果，批量采集本人游戏角色技能页、离线复核分页截图、异能详情、实装技能等级、描述、分段倍率、冷却和资源，或写轴前需要核查异环当前队伍实际配装时，用 ok-use 前台截图采集 1–4 号位的弧盘、空幕、卡带、觉醒或信息面板，供多模态读图确认 Buff 与 R 冷却。
---

# 采集当前队伍配装

## 首次使用与环境变更

桌面采集或操作前由 Agent 自动用 ok-use 独立解释器检查所需模块。完整桌面环境用 `& $OkUsePython -c "import ok_use.client, PIL.Image"`。缺项先切换到已有工具环境。新环境可用 `uv tool install --with Pillow ok-use`，再按 [ok-use](https://github.com/ok-oldking/ok-use) 说明配置服务。未经授权不安装。检查通过后仍需确认窗口可控。

仅基础截图时只检查 `import ok_use.client`，详情采集和图片复核使用 Pillow。纯图片复核只查 `PIL`，可将 `$OkUsePython` 指向装有 Pillow 的解释器。本地 OCR 建档改用项目解释器，运行测轴技能 `workflow.py --project . doctor ocr` 或检查 `cv2`、`numpy`、`onnxocr` 和 `openvino`。缺项按 ok-nte 锁文件恢复，已有匹配 uv.lock 时用 `uv sync --locked`。只查已保存档案无需 OCR 环境。

## 操作范围

只对已授权的游戏窗口使用可见 UI、前台键鼠和截图。采集脚本不切预设、不读内存。建档脚本可选用宿主已有的 OCR 在本地离线读图。

## 先判断用户意图

- “查角色档案”优先 `character_profile.py find`，不发游戏输入。只查公开倍率走[写轴检索](../ok-nte-rotation-authoring/references/skill-lookup.md)。
- “采集完整角色页”按下文串行交接，走[全页采集与建档](profile.md)。自动读取的名字和数值一律先按候选处理。用户已提供截图时先用现有证据。
- “实机验证采集”只验证页面、滚动和建档，不提交测轴任务。委派后前台只交给一个操作员，收回前核实窗口和任务状态。

配合预设测轴时使用[头像与练度准备](../ok-nte-rotation-benchmark/references/prepare.md)。只采集已核对身份的 `inspect_slots`。缺头像时先在角色中心确认关联并换帧复扫。已有可用档案就跳过角色页，练度数据不能代替头像匹配。

## 串行交接

先确认游戏处于大世界、简中、1920×1080 客户区（16:9），窗口可见、未最小化且可控。若已在角色界面，加 `--already-open`。战斗、其他菜单或弹窗中停止。脚本无法判定初始页面。

以下命令在本技能目录运行。`$run` 指向仓库和技能目录之外的新采集目录，`$detailDir` 指向另一份仓外技能详情目录。将 `$ProjectPython`、`$McpCli`、`$ProjectRoot` 分别指向宿主解释器、编排工具 mcp_cli.py 和 ok-nte 根目录，`$OkUsePython` 指向装有 ok-use 的解释器。

```powershell
& $ProjectPython $McpCli --project $ProjectRoot assert-idle --check-mcp
if ($LASTEXITCODE -ne 0) { throw 'MCP idle check failed' }
& $OkUsePython scripts/inspect_loadout.py --out $run --slots 1,2,3,4 --tabs arc,drive,awakening
```

必须确认无活跃 MCP 任务后才可截图和输入。排队、运行、停止中或状态未知时停止。采集期间保持独占前台，不并发启动 MCP 任务。结束后确认已回到大世界再交回输入。

## 参数与坐标

- `--out` 必填，实机采集时自动创建目录。用新目录避免覆盖同名文件或混入上轮截图。
- `--window` 按标题子串匹配，默认 `异环`。多窗口用十进制 `--hwnd` 指定唯一句柄，优先于标题。
- `--slots` 默认 `1,2,3,4`，`--tabs` 默认 `arc,drive`，均按传入顺序采集，逗号分隔且不重复。可加 `info`（信息）、`awakening`（觉醒）。
- 默认按 `c` 打开角色界面，`--already-open` 跳过。默认结束或采集中途出错时尝试按 `Esc` 退出，`--keep-open` 保留页面。
- `--delay` 为打开或点击后的等待秒数，默认 0.6，须为有限正数。转场慢时调大。`--save-max-size` 为保存长边上限，默认 1600，可设为 1100。

2026-12-21 标定。每次点击前以 `max_size=1100` 重建 1100×619 坐标帧。先点右侧槽位（x=1055，1–4 号 y=118、196、276、356），再点左侧页签（x=55，info、arc、drive、awakening 的 y=145、197、250、300）。弧盘和空幕无需点子按钮。

## 读图核查

按 `manifest.json` 数组顺序查看 `slot{n}_{tab}.png`。每项仅含相对文件名 `file`、槽位 `slot`、页签 `tab`、保存帧像素尺寸 `width` 和 `height`、UTC 时间 `captured_at`。截图可能包含账号信息，保留在本地。

先确认角色与页签高亮，再读弧盘名称、等级、混频阶数、被动与 R 调弧冷却，核对空幕基础属性、卡带套装名和 [2] / [4] Buff 的触发条件与持续时间。需要时核对觉醒。错页或文字不清时标记未确认并重采，勿据文件名推断实际穿戴。

## 核对游戏技能页

只问机制走[公开检索](../ok-nte-rotation-authoring/references/skill-lookup.md)。用户提供了截图就先读图。要求核对实装时，显式指定槽位，先在信息页核对角色和形态，角色列表还包括非队伍成员。不要切换预设。详情采集与离线复核使用带 Pillow 的解释器。

先预览范围和保存上限。`--plan` 只需 Python 3.12 标准库。已有截图时把 `$detailDir` 指向原目录，按原范围设置 `$detail`，直接跳到复核。预览和复核都不连接游戏。

```powershell
$detail = @('--out',$detailDir,'--slots','1','--tabs','skills','--skill','all')
python -B scripts/inspect_loadout.py @detail --auto-scroll --page-limit 14 --plan
```

实机仅在已授权、上文窗口和空闲检查通过后执行。使用新空目录。若在角色总览已打开的状态开始，加 `--already-open`。遇到弹窗、布局不符或高亮错误立即停，确认实际页面后再恢复。禁止点击下一级、升级、材料或突破。

```powershell
& $OkUsePython scripts/inspect_loadout.py @detail --auto-scroll --page-limit 14
```

- `--tabs skills` 单独采总览。加 `--skill all` 依次采普攻、变轨、极轨、援护技的描述和属性，也可选 `--skill "普攻,E,援护"`。被动、特性需另行看图。`--keep-open` 成功后保留总览，否则结束时复核已回大世界。
- 换栏先检查滚动位置，发现停在中间或底部时有限回滚。自动模式每栏默认最多 14 页（含首屏，可设 3–24），到底、连续两次画面近似或达上限即停。旧用法 `--skill e --scrolls 2` 固定追加两页，不能同时开自动模式。
- 每页通过画面检查后更新 `manifest.json`。中断后保留成功页，未列入清单的图片不得当作已核验证据。重采缺栏所在技能用新目录。

### 离线复核

```powershell
& $OkUsePython scripts/inspect_loadout.py @detail --audit
```

按原槽位、技能范围复核文件、顺序、技能高亮、分栏和首尾位置。退出码 3 表示 `needs_review` 非零，逐项看 `sections`。`unchanged`、`limit` 和 `fixed` 都不能单独证明到底。无滚动条时检查首屏末行和留白。实机抽查中，普攻、E、Q 六栏可确认首尾，援护两栏需人工确认。退出码 0 也只覆盖画面检查，仍需核对是否跨页漏行。

按清单读图，确认角色、技能名、当前 Lv. 与形态，排除下一级预览。分别记录分段倍率、强化条件、资源、心灵伤害、环合值和冷却，重叠行去重，遮挡项标未知。与公开表按同等级同效果对照。只在本机保留原图，不上传 UID、截图或本机路径。
