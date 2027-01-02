---
name: ok-nte-rotation-authoring
description: 批量查询异环角色主动与被动技能、各技能不同等级的倍率、技能名、技能机制、分段倍率、等级成长和冷却，回答某角色 E/Q 怎么用。工坊投稿、发布轴包、改方案名、自动附写轴链接、离线验包与校验 Planner 签名。Write, review, port, or debug ok-nte combat rotations (轴/出招表/轮转) and external character packages. Use when asked to create a team rotation, add or modify a character's combat_plan, explain how to write 轴, adapt a Workshop community plan, or diagnose a rotation that drops actions or fights the planner. Covers the current no-context planner API, role profiles, action registration, routes, reservations, windows, fixed-axis scripts, classification of downloaded plans, and verification.
---

# ok-nte 轮转开发

## 按需依赖

静态验包与分类只需 Python 3.12 标准库，公开检索脚本需要联网，包括 `--list`。离线时只读已有资料。按队号查历史时使用 ok-nte-rotation-library，实装采集用 ok-nte-inspect-loadout，实测才需要 ok-nte-rotation-benchmark 和编排环境。缺配套技能时从[轮转库](https://github.com/os233/ok-nte-rotation-skills)安装对应完整目录，静态任务可独立完成。

## 从需求开始

依赖实装的写轴请求先查[本地角色档案](../ok-nte-inspect-loadout/profile.md)，确认阵容、形态与时效。只用逐图确认的字段约束机制和等级，实战命中、动画与切人窗口另验。

写轴并计划按预设测轴时，使用[头像与练度准备](../ok-nte-rotation-benchmark/references/prepare.md)一次核对角色库和所需档案字段。同队缺头像和练度时合并采集，核实恢复原队后再据实装数据调整出招。单纯查公开技能或离线编写不要求切队。

用户只给队名、编号或“继续上次”时，先查[队伍经验库](../ok-nte-rotation-library/SKILL.md)，核实当前槽位、父版和上一次失败原因。只问技能直接走[技能检索](references/skill-lookup.md)，不启动游戏。只要求写轴时交付独立包，保留原安装。用户给了截图先读图，要求核对本人当前值时再走[游戏异能页](../ok-nte-inspect-loadout/SKILL.md)。

## 继续迭代或解释现有手法

先按[队伍加载与战斗入口](references/api_reference.md#队伍加载与战斗入口)确认本场槽位实际绑定的 `impl_id`，固定预设与自动匹配分别核对。仅有包名、队号或相同角色名时，保留绑定待核实。

有宿主源码时先读目标版本 `src/char/BaseChar.py` 与 `docs/zh-CN/development/combat-planner.md` 的相关段落，再对照内置角色和实际绑定的外置实现，按[出招核查](references/api_reference.md#出招核查)走一遍成功与失败路径。只读过摘要或没有源码时标明未核实的部分。解释现有手法先给实际动作顺序和触发条件，再区分设计意图、日志证据和画面结算。仅复盘本地实现无需重新检索外部攻略。

## 第 0 步：写轴前调研

按[调研清单](references/research-sources.md)先查工坊和本地参考包，再按用途选择 Wiki 和攻略站，结合官方公告核对版本，参考社区图文与实战视频。按实际穿戴核查空幕、驱动块套装和弧盘被动与主动技（R）的触发条件及增益窗口。未审查代码严禁导入或执行。外部结论标为 `UNVERIFIED`，写前核对宿主输入语义，写后经授权单变量 A/B 实测。

## 选择轴类型

| 需求 | 首选实现 |
| --- | --- |
| 普通 Q/E 角色 | `describe_role()` 配合 `register_skill` / `register_ultimate` |
| 带站场输出 | `plan.entry` 编排爆发，`RoleProfile.max_field_time` 控制普攻兜底预算 |
| 协作角色 | `request_route` 排序、`reserve_actions` 留技能、`open_window` 标记窗口 |
| 固定轴 | 前三种无法保证顺序时才考虑 `perform()` 自控，先读[固定轴风险](references/legacy-and-fixed-axis.md) |

有宿主源码时按[学习路线](references/learning-map.md)对照内置角色。

## 编写规则

- 以目标版本 BaseChar 和 `src.combat.planner` 公开导出为准。勿照抄 `combat-planner-dx-audit` 中已废弃的 `combat_intents(context)`、`ActionIntent`。
- `describe_role()`、`combat_plan()`、`combat_policies()` 无额外参数。`switch_in_guard(self, from_char, has_intro)` 保留参数。`combat_plan()` 内只声明动作、入场诉求和 entry，不发送输入或一次性请求。
- 供分支判断的动作显式返回 `bool`，组合动作逐步判断失败。`plan.entry` 负责编排，可以直接返回。用 `self.clock.timer(timeout=...)` 和 `expired()` 计时，用 `self.sleep()` 等待。
- 路线与保留交接爆发时，接收方复合动作的 `can_execute` 只读判断爆发窗口。切入首帧图标未亮时，核对实际调度和门槛。E/Q 注册助手仍会检查技能就绪，窗口过期走失败分支。
- Python 源码、字符串和注释用 ASCII 逗号与分号。注释只写行为契约，背景与实测数据放设计说明。

## 外置包编写（默认）

无需完整宿主源码或 Git 提交。以 Skill 目录为工作目录，将 [清单](assets/team.json) 与 [角色模板](assets/rotation_template.py) 复制到空包目录，按游戏顺序填写槽位、类名、作者和版本。先按[学习路线](references/learning-map.md)实现单角色，再按 [API 速查](references/api_reference.md) 与[合轴清单](references/synergy-checklist.md)设计全队。

可直接演练[从模板到 ZIP](README.md#从模板到-zip)。已有产物时，`$PackageDir` 指向包目录，`$PackageZip` 指向归档文件。

```powershell
python -B scripts/validate_package.py $PackageDir --check-hooks
python -B scripts/validate_package.py $PackageZip --against $PackageDir --check-hooks --json
```

两次检查之间只把清单和声明的源码放在 ZIP 根目录。检查器只做静态检查，无法确认运行时兼容性或代码安全。交付时列出宿主版本假设、槽位、动作顺序、失败分支、验证结果和未实测项。实机另按[测轴流程](../ok-nte-rotation-benchmark/SKILL.md)取得授权。

交付前用 `--check-hooks` 检查声明类直接定义的同步实例方法。`describe_role`、`combat_plan`、`combat_policies` 只接收 self，`switch_in_guard` 共三个位置参数。允许继承缺省实现。另按工厂调用核对 `__init__` 能否接收两个位置参数及 `char_id`、`confidence` 关键字，并检查 `perform()` 和直接绑定的 `entry` 方法能否同步无参调用。`--against` 逐字节核对两边清单和源码，换行差异也会失败。静态编译在内存中完成，不执行包内代码。准备实测时记录版本、预设、唯一改动和基线 ID。

## 工坊投稿与改名

按[工坊投稿](README.md#工坊投稿)运行 `scripts/prepare_workshop.py`，先预览再写入新目录。首发把测试名和临时作者改为公开名称与确认的作者，去掉私人队号和路径。迭代保留作者与方案名，提升版本。只改 ZIP 名用 `--filename`。变更归组前核对原方案，禁止覆盖旧包。

默认在包内描述和 PR 正文附写轴 Skill 与教程链接。核对实际槽序、源码、公开说明、目录冲突和未合并投稿。发布须有本次授权，只提目标 ZIP 到工坊 `main`，回读远端文件和检查结果。分开报告 PR、合并和客户端可见状态。

## 既有包审查与迁移

`$ArchiveOrDirectory` 指向 ZIP 或存放 ZIP 的目录，只扫描顶层。运行 `python -B scripts/classify_plan.py $ArchiveOrDirectory --json`，同时检查新旧 API、内部访问和固定轴标记。`manifest_status` 记录对象清单是否可读，`decode_errors` 给出解码失败的成员，`parse_error` 表示语法错误后退回文本扫描，可能误报。分类退出码 0 表示全部读出，1 表示没有成功项，2 表示参数错误，3 表示部分失败。按[迁移对照](references/legacy-and-fixed-axis.md)逐步替换，再运行严格校验。陌生源码只做静态阅读，重点检查模块顶层副作用、文件和网络操作。

## ok-nte 源码贡献

修改宿主时另核对工坊加载规则。遵循宿主贡献说明，执行相关测试并说明兼容性变化。提交和发布按用户授权处理。
