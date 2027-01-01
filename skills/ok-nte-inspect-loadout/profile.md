# 角色档案

在本技能目录运行。截图与 JSON 放在用户本机的独立目录，避免放入仓库。示例只处理已核实身份的 1 号位，批量用 `--slots 1,2,3,4`，建档仍按槽位分别生成。角色列表可能包含队外成员。对照角色名、形态和本次队伍，禁止按历史队号猜身份。

## 采集

只读已有档案可直接跳到[建档与复用](#建档与复用)。新采集先看计划，再按 [SKILL.md](SKILL.md) 检查窗口、授权和 MCP 空闲。`$OkUsePython` 需要 ok-use 与 Pillow。`$ProjectPython` 为 ok-nte 虚拟环境。`$run` 指向新的空目录，`$library` 指向档案目录。

```powershell
python -B scripts/inspect_loadout.py --out $run --slots 1 --full --plan
```

确认简中 1920×1080、大世界、前台独占后才运行以下命令。`--full` 每栏默认最多 24 页。黑羽等角色的满级普攻属性可能超过 14 页，若达到上限请核对末行。仅需总览和扩展面板时把 `--full` 改为 `--panels`。`--full` 与 `--panels` 二选一，不能与 `--tabs`、`--skill`、`--scrolls` 或 `--audit` 混用。

```powershell
& $OkUsePython scripts/inspect_loadout.py --out $run --slots 1 --full --delay 0.8
```

核对返回大世界。中断时先看当前页面和已保存的清单，禁止在未知页面盲目重跑。不要点击激活、切换效果、升级、替换、卸下或自动配装。仅核验预览，禁止把未激活效果算进实装收益。

| 证据 | 复核重点 |
|---|---|
| `info`、`attributes_1` | 名称、等级、生命、攻击、防御、暴击、暴伤与通伤。区分总面板和空幕加成 |
| `arc`、`drive`、`bonus_1` | 弧盘等级、混频、被动和可见冷却，空幕属性与套装触发条件 |
| `cartridge_1` | 当前卡带名、强化等级、主副词条及“装备中”角色名 |
| `modules_1…8` | 驱动块逐件保留类型、等级、主副词条及装备归属 |
| `trait_1`、`city_1/2`、`passive_1/2` | 角色特性、都市特技、两项被动，核实是否激活，空位和锁定状态不能推断 |
| `node_1…6`、`effect_1…6` | 左侧节点等级和状态，右侧效果名称与机制。两种序号独立，按选中标记分别读图 |
| `skills_*` | 逐项读当前等级、形态、伤害分段、资源、冷却和持续时间。检查跨页重叠和缺行 |

### 装配只读浏览

空幕页右下角的“装配”只用于进入浏览页。采集脚本检查空幕高亮、按钮位置和卡带页签，保留当前选中卡带，转到驱动块列表。用已选卡带上的人物头像匹配前两行共八个位置，仅浏览匹配项，每次核对选中框。完成后按 Esc 返回并核对空幕高亮。禁止点击智能装配、卸下、强化、锁定、回收和装备确认。若页签或选中框不符，先检查截图和实际页面。

`modules_N` 的编号表示列表位置。目标角色可能未装满，排序和筛选也可能使装备移出前两行。缺失时查是否为空位或被筛掉，不能把背包装备当作实装。逐项核对底部“角色名装备中”，记录 `name`、`main`、`sub`、`equipped`。禁止按套装图标数量推算卡带数量。卡带、驱动块、总加成和角色最终面板分开存档。

## 建档与复用

`$library` 指向本机档案目录。只查已有记录时用 Python 3.12 即可，`find` 未命中返回 3。

```powershell
python -B -X utf8 scripts/character_profile.py find $library 妮夏 --section skills_e
python -B -X utf8 scripts/character_profile.py find $library 暴击
```

建新档时，`$run` 指向原采集目录。以下示例使用完整采集后的主动技能截图，另行复核，再建立带 OCR 的索引。`build` 和 `verify` 都要求 `--out` 指向尚不存在的文件。

```powershell
& $OkUsePython scripts/inspect_loadout.py --out $run --slots 1 --tabs skills --skill all --audit
& $ProjectPython scripts/character_profile.py build $run --slot 1 --character 妮夏 --ocr --cache "$run/.ocr-cache" --out "$library/nitsa-01.json"
```

`--audit` 只检查四项主动技能。`build` 使用清单内同槽位文件。`--ocr` 调用宿主已有的 onnxocr、OpenVINO、NumPy 和 OpenCV。只建证据索引时同时去掉 `--ocr` 和 `--cache` 及缓存路径，随后可逐图核实。`attributes` 为面板候选，`drive_bonus` 为额外加成，`details` 保留各页文字与数值，`skills` 按技能汇集等级、机制和属性，`pages` 记录截图文件名、时间、文字位置和置信度。按字符检索含已核实值。保留每次运行的原目录及其对应档案，换配装或版本后新建快照。

`--cache` 在本机按页面和图片内容逐页保存识别行。识别进程停滞时仅停止对应的离线进程，保留缓存，用原命令续跑。文件内容或页签变化会重新识别。升级识别模型后改用新缓存目录。缓存与档案均为私人数据，勿提交或上传。

`missing` 指缺少的页面，`review` 指低置信度、身份不符或翻页等需检查的项目。退出码 3 表示存在缺项、需复核或检索未命中。0 也不代表文字全部准确。信息详情页遇动态背景时按左侧属性名的变化判断是否继续滚动。达到页数上限时查看最后两张的末行。重复分页、图标误读、未展示的高级属性或无法确认的状态保留未知。不得相加同一倍率的重复行。遇到不支持的布局暂停，按截图核实后再继续。

读图核实后，把字段写入采集目录中独立的 `readings.json`，示意如下。每项必须引用同一档案中存在的页面标签，值用实际读图结果替换。

```json
{"skills.e.level":{"value":8,"evidence":["skills_e_attributes_0"]}}
```

```powershell
& $ProjectPython scripts/character_profile.py verify "$library/nitsa-01.json" "$run/readings.json" --out "$library/nitsa-01-checked.json"
```

`verify` 导入人工或 Agent 逐图核实值，检查证据引用，保留原稿。只复用 `verified` 内已确认字段。核实角色和形态后再以对应等级查[公开资料](../ok-nte-rotation-authoring/references/skill-lookup.md)。第三方值单独列出差异，不覆盖游戏值。不要把截图、账号信息、本地路径或档案发到公开网站。

### 采集中途无法替换清单

Windows 上若预览器或进度查询持有 `manifest.json`，将 `manifest.partial` 替换为正式清单可能报 WinError 5 或 32。按文件数量查看进度，等采集结束再读取清单。脚本短暂重试替换，持续失败会保留上次清单并报错。确认游戏页面后，在新目录补采受影响的槽位。

### 满级技能与空位

满级技能底部出现青色满级标识，说明区延伸至底部。按实际布局复核滚动条与 OCR 范围，短栏的下边界不能用来判断满级页已到底。异能总览有些特性或都市特技显示 N/A。扩展采集跳过暗色空图标，档案将其列为 `inactive_icons`，须看总览确认 N/A 后再归为不适用。不能将缺页默认为未解锁。

已激活觉醒的多个效果可能带有粉色光晕。采集只认唯一的明亮实线选中圈。预览时不点击底部解除或更换按钮，按“当前”和已激活标识确认实装状态。

切换觉醒预览时若高亮不明确，短暂等待并复查画面，不重复点击。仍不明确时保留本机 `review_effect_*.png`，仅作现场诊断，不列入已采集清单。需要补采时使用新目录和 `--panels`。

### 弧盘长说明

部分弧盘首屏会截断调弧效果。全页模式识别右边滚动条并补拍。单独复核可用 `--slots 2 --tabs info,arc --auto-scroll`，先确认信息页与原档案一致。`arc` 和 `arc_1` 等续页合并为一组。未识别到滚动条时仍要看末行，`limit` 或 `unconfirmed` 需复核。
