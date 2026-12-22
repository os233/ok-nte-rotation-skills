# ok-nte-inspect-loadout

运行采集脚本只需装有 ok-use 的 Python。先按 [操作说明](SKILL.md) 执行 `assert-idle --check-mcp` 并确认空闲。保持简中游戏在 1920×1080 大世界前台，从本目录运行。

```powershell
python scripts/inspect_loadout.py --out ./loadout
python scripts/inspect_loadout.py --out ./detail --slots 1,2 --tabs info,arc,drive,awakening
```

默认保存四个槽位的弧盘和空幕共 8 张 PNG 及 `manifest.json`，并尝试按 Esc 退出。用多模态读图核对实际配装。已打开角色页时加 `--already-open`，需保留页面时加 `--keep-open`。

离线 mock 测试只需 Python 3.12 标准库，在本目录执行 `python -m unittest discover -s tests -v`。

用 `--tabs skills --skill all --auto-scroll` 批量采集四项技能。先加 `--plan` 预览，采完加 `--audit` 离线复核。详情采集及复核需要 Pillow。详见[技能页操作](SKILL.md)。

[全页采集与离线档案](profile.md)支持 `--full`、`--panels`、本地 OCR、证据复核和检索。建档脚本不用游戏输入。
