# 预设队伍的头像与练度准备

`prepare` 只读本地文件，输出由执行者逐步核实的清单。它不会启动服务、切队、建档或提交挑战。适用于 **10 / 11 / 12 层所有按指定游戏预设测轴的场景**（不再跳过第 12 层终点站）：

- 12 层单路默认：`prepare --preset 2 --roster 零 九原 浔 娜娜莉`（也可显式传 `--lane upper|middle|lower`）；
- 12 层全站三路：`prepare --scope all --upper 2 --upper-roster ... --middle 4 --middle-roster ... --lower 3 --lower-roster ...`；
- 10 / 11 层单路或全站：沿用下面的 `--mode upper` / `--mode full`，或使用 `--station 11 --scope single|all`。

## 先查缺项

在测轴技能目录运行，`$ProjectRoot` 指向实际运行的 ok-nte 目录。`$upper` 是本轮上行预设编号，`$upperRoster` 是按游戏槽序确认的四个角色名或已有角色 ID。不要从历史队号、上次轴包或全局固定推断阵容。

```powershell
$flow = Join-Path (Get-Location) 'scripts/workflow.py'
$plan = @('--mode', 'upper', '--upper', $upper, '--upper-roster') + $upperRoster
& $ProjectPython -B -X utf8 $flow --project $ProjectRoot prepare @plan
```

全站改用以下数组。单上行即使带了用于防止空队的下行编号，也不采集下行。

```powershell
$plan = @('--mode', 'full', '--upper', $upper, '--upper-roster') + $upperRoster +
        @('--lower', $lower, '--lower-roster') + $lowerRoster
```

**只验现成轴**时不传练度参数。**写轴需要本人实装**时，先查[本地档案](../../ok-nte-inspect-loadout/profile.md)。例如仅查某位角色的 E 等级，把下列选项加到同一次准备中。没有档案目录就省略 `--profiles`，不要假设档案存在。

```powershell
$needs = @('--profiles', $library, '--field', 'skills.e.level', '--for-character', $characterName)
& $ProjectPython -B -X utf8 $flow --project $ProjectRoot prepare @plan @needs
```

`--field` 可重复，按档案中的实际字段名填写。`--for-character` 可重复，使用角色名，省略时检查全部目标。只有同一份档案的 `verified` 覆盖所需字段、证据页存在才列为候选。OCR 候选不算。不同角色要查不同字段时先分别查档，再按队号合并实际缺项，避免反复切队。

| 输出 | 下一步 |
|---|---|
| 退出码 2 | 参数、角色重名、固定队或文件异常。先核实原因，不自动补写损坏的记录。 |
| 退出码 3，`review_profiles` | 核实候选页、角色、形态、时间和装备有没有变化。确认仍有效才逐份追加 `--current-profile 文件名.json`。过期、存疑或指定重查用 `--refresh 角色名`。重新运行准备。 |
| 退出码 3，`record_active` | `teams` 列出 `scan_slots` 和 `inspect_slots`。先按下文核实大世界原出战队，追加 `--active` 和原队编号重跑相同命令。 |
| 退出码 3，`prepare_teams` | 依次执行 `visits`。已在目标队就省略启用。同一队的头像、练度在一次访问内处理。 |
| 退出码 0，`preflight` | 本地资料齐全，无需为采集切队。只写轴到此使用核实值。实际测轴仍需独立预检。 |

## Skyreach 原生窗口核实

仅用本轮获准的原生工具核对游戏窗口与编队页。手机菜单上的「编队」只是入口。确认实际页面有「快速编队」与「启用」或「已启用」，再记录原队高亮编号、「已启用」和四槽。缺一项就停，不能按当前浏览编号推断活动队。用实际编号传 `--active` 重做清单，按返回的 `visits` 预览目标，确认四人再按需启用。须在新页面复核编号与「已启用」。

头像缺项按下方流程取得独立角色名小图与真实头像。首次保存另获本人明确确认，等待时恢复原队并释放窗口。保存后换新帧复扫四槽，核实 verified.json 和原队还原，重跑 prepare。禁止把原生工具操作记成 `open_team.py --background` 通过。

## 实机准备命令

按本轮授权与工具范围执行。只读 prepare 保持原行为。实机命令需要独占窗口。若当前只允许其他桌面工具，不调用 ok-use。没有启动、登录或写入授权的步骤保持停止。

- 已在大世界直接核实 HUD。需要冷启动且允许启动器切换焦点时，先用下方 game。服务 PID 取本轮已授权在线的 ok-use，记录目录必须尚不存在。沿用编排技能的「game 单次启动」处理回执。按需接 login，核实 HUD。不要把启动成功当登录成功。
- 记录原队时，优先用[后台打开编队页](../../ok-nte-open-team/SKILL.md)。动态预设取自 visit.preset。入口只打开并核实页面。确认实际高亮、已启用和四人后才进入头像采集。需切队时按下方规则执行。
- 恰好缺一名头像且其他三人已独立匹配时，优先使用下方 portrait。缺多名、服务不适用时保留「角色中心」路径。无缺项直接跳过。不能在同一窗口同时运行后台编队和 MCP 任务。

```powershell
$base = @('-B', '-X', 'utf8', $flow, '--project', $ProjectRoot, '--cli', $cli)
& $ProjectPython @base game --launch-dir $newFolder --ok-use-pid $server --allow-launch-focus
```

### 首次头像关联

1. 核实目标队已启用。单独查看游戏角色名，留本地角色名小图。这里只核身份，不采练度。参数 `$observedName` 取自实际界面，`$activeNow` 取自当前已启用编号。脚本要求与计划一致，校验图片并绑定摘要，**不会自动判读角色名字**。原队恢复编号另留，不得覆写。
2. 启动独占且关闭常驻自动战斗的开发版 MCP，核对同一个角色库、PID 和游戏。服务空闲预检得到 `$servicePid` 和 `$latest`，无历史时后者为 `.`。预览不写角色库。只提交一个扫描任务，不提交挑战。

```powershell
$scan = @('portrait', '--preset', $visit.preset, '--active', $activeNow, '--roster') +
        $visit.roster + @('--slot', $visit.scan_slots[0], '--observed-name', $observedName,
        '--name-crop', $nameCrop, '--game-pid', $gamePid, '--expected-pid', $servicePid)
& $ProjectPython @base @scan --expected-latest $latest
```

3. 用回传的原运行 ID 查终态。成功后展示 `logs/mcp/<ID>/portrait.png` 与角色名小图，说明目标角色与槽位。首次保存单独征求本人同意。等待时释放窗口、按原队恢复规则收尾。拒绝或未确认不得执行下面命令。**review_id 只绑定证据，不能代表授权**。
4. 获准后核实原服务、游戏、角色库、同一队和身份仍有效。用预览运行 ID 作为 `$preview`，`$review` 取该次成功结果的 review_id，等于 portrait.json 的小写 SHA-256。预览必须仍是最新运行。服务变化、证据变化或中途有其他任务时，重新预览并核对，不复用旧确认。

```powershell
& $ProjectPython @base @scan --expected-latest $preview --preview $preview --confirm-save $review
```

5. 保存前复核三名同伴及未知槽头像，备份为保存任务目录的 `db.before.json`，经宿主角色管理器关联，换帧复扫。只在保存任务成功且 `verified.json` 的四人顺序正确时算通过。复扫失败且无并发改动时回滚。写入异常、超时、冲突先检查原任务和备份，不重复提交。完成后恢复原队，重跑 prepare，再单独做测轴预检。

## 一次切队完成两项采集

1. 先核实当前授权和窗口独占，按[编队说明](../../ok-nte-open-team/SKILL.md)与 MCP 串行交接。**切队前记录**原队编号、四槽和「已启用」，留作异常恢复依据。活动队不是左侧当前浏览的队。原队不明先停。只允许后台时，不调用前台脚本。工具受限时只用获准的界面操作方式，无法核实则保留缺项。
2. 对每个 `visit`，核对目标预设编号与四人。获准使用前台编队脚本时，参数取自 `$visit.preset`，先用 `--team` 预览，确认高亮和阵容后才用 `--team` 加 `--enable`。重新查看左侧高亮编号、底部「已启用」和四人，缺一项都不采集。回到大世界，核对实际槽序。不要把按钮亮度或脚本退出码当作队号证据。
3. 有 `scan_slots` 时，在开发版「角色中心 → 队伍管理 → 扫描队伍」取当前四槽。按实际头像、角色页名字核对身份。陌生头像首次关联前向用户展示并确认，获准保存才用「关联特征」关联已有角色或新建角色。不得按计划槽位自动贴名字、用配装截图冒充战斗头像，或点击「固定」「填入扫描」。回大世界换新帧再点「扫描队伍」，逐槽独立匹配目标四人。刚关联时显示的满分不算复扫。错误匹配、重复、未知或顺序不符就停止。
4. 有 `inspect_slots` 时，保持同一队，按[角色页采集](../../ok-nte-inspect-loadout/SKILL.md)只查需要的槽位与页签。脚本参数 `--slots` 取 `($visit.inspect_slots -join ',')`。先核实角色名和形态，再读等级、冷却或增益。结束确认回大世界。截图和档案只留本机，保存到新目录。未确认数值不得用来写轴。
5. 成功、取消或失败都先按 `finish` 收尾。切过队才切回 `restore_to`，复核高亮、已启用和原四槽。没有切队也要检查原队未变。若用户接管、现场不明或已进入战斗，停止输入，报告原队、当前队及未恢复项。等待用户确认时不要长期占用窗口。
6. 复核新采集的档案并按需建档。沿用原计划重新运行 `prepare`，用已核实的新档替换 `--refresh`。回到[测轴预检](workflow.md)前核对恢复结果。资料或绑定变化后重取 `plan_id`，执行时沿用同一队号、槽序及版本，保留原 PID、最近记录和四槽实装核验。资料补齐不会自动开战。
