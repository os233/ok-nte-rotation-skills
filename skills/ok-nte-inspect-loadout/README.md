# ok-nte-inspect-loadout

基础截图采集只需装有 ok-use 的 Python；技能详情、扩展面板、弧盘滚动与图片复核还需 Pillow。先按 [操作说明](SKILL.md) 执行 `assert-idle --check-mcp` 并确认没有活跃 MCP 任务。保持简中游戏在 1920×1080 大世界前台且窗口可见、可控制，从本目录运行。

```powershell
python scripts/inspect_loadout.py --out ./loadout
python scripts/inspect_loadout.py --out ./detail --slots 1,2 --tabs info,arc,drive,awakening
```

默认保存四个槽位的弧盘和空幕共 8 张 PNG 及 `manifest.json`，并尝试按 Esc 退出。用多模态读图核对实际配装。已打开角色页时加 `--already-open`，需保留页面时加 `--keep-open`；`--delay` 默认 0.6 秒，`--save-max-size` 默认 1600。截图可能含账号信息，保留在本机独立目录，不放入仓库或上传。

离线 mock 测试只需 Python 3.12 标准库，在本目录执行 `python -m unittest discover -s tests -v`。

用 `--tabs skills --skill all --auto-scroll` 批量采集四项主动技能。先加 `--plan` 预览范围，采完在相同参数下加 `--audit` 离线复核；两者都不连接游戏，详情采集与复核需要 Pillow。自动模式每栏默认最多 14 页（`--page-limit` 可设 3–24），遇到底部、连续两次近似画面或上限即停；退出码 3 表示有 `needs_review` 项。详见[技能页操作](SKILL.md)。

[全页采集与离线档案](profile.md)支持 `--full`、`--panels`、本地 OCR、证据复核和检索。`--full` 每栏默认最多 24 页；`--full`、`--panels` 不能与 `--tabs`、`--skill`、`--scrolls`、`--audit` 混用。建档脚本不用游戏输入，`--ocr` 需要宿主 OCR 环境。
