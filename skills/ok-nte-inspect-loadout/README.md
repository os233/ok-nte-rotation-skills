# 核对角色配装与技能

在 `skills/ok-nte-inspect-loadout` 目录运行。已有截图时先读图，已有档案时直接[按角色或字段检索](profile.md#建档与复用)。只问公开技能倍率可转到[联网检索](../ok-nte-rotation-authoring/references/skill-lookup.md)。

## 先看采集范围

用 Python 3.12 预览 1 号位四项主动技能的采集计划。`--out` 必填。`--plan` 只打印计划，不建目录、不截图、不发送输入，也无需 ok-use 或 Pillow。

```powershell
$run = Join-Path $env:TEMP ('nte-detail-' + [guid]::NewGuid().ToString('N'))
python -B scripts/inspect_loadout.py --out $run --slots 1 --tabs skills --skill all --auto-scroll --plan
```

看 `slots`、`skills` 和 `input_sent=false`。`max_images` 是文件数量上限。实采前把 `$run` 设为仓外独立的新目录，原图、清单和档案只留本机。

## 按需求选下一步

| 需求 | 入口与条件 |
| --- | --- |
| 核对已保存的技能截图 | 需要 Pillow。按原目录、槽位和技能范围[离线复核](SKILL.md#离线复核)。退出码 3 时逐项看 `sections` |
| 看弧盘、空幕或觉醒 | 需要前台操作授权和 ok-use。先按[串行交接](SKILL.md#串行交接)确认窗口可控、MCP 空闲 |
| 采集技能等级、描述和属性 | 另需 Pillow。按[技能页操作](SKILL.md#核对游戏技能页)采集，每栏默认最多 14 页，停滚后仍需检查末行 |
| 建完整档案 | 参照[全页采集与离线建档](profile.md)。`--full` 默认每栏最多 24 页，`--panels` 只采总览和扩展面板。仅 `--ocr` 需要宿主 OCR 环境 |

## 获准采集基础配装

确认简中 1920×1080 大世界前台、输入独占且空闲检查通过后，再执行下方命令。`$OkUsePython` 指向装有 ok-use 的解释器。默认保存四个槽位的弧盘、空幕共 8 张 PNG 和 `manifest.json`，结束时尝试按 Esc 退出。

```powershell
& $OkUsePython scripts/inspect_loadout.py --out $run
```

只采前两位的信息、弧盘、空幕和觉醒时，在同一条命令末尾加 `--slots 1,2 --tabs info,arc,drive,awakening`。角色页已打开时加 `--already-open`。核实角色、页签高亮和可见字段，文件名不能证明实际穿戴。

独立离线测试可在本技能目录运行 `python -B -m unittest discover -s tests -v`。
