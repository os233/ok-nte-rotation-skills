---
name: ok-nte-rotation-authoring
description: Write, review, port, or debug ok-nte combat rotations (轴/出招表/轮转) and external character packages. Use when asked to create a team rotation, add or modify a character's combat_plan, explain how to write 轴, adapt a Workshop community plan, or diagnose a rotation that drops actions or fights the planner. Covers the current no-context planner API, role profiles, action registration, routes, reservations, windows, fixed-axis scripts, classification of downloaded plans, and verification.
---

# ok-nte 轮转开发

## 外置包编写（默认）

查角色技能、增益、循环与命座时，可参考社区 Wiki（[哔哩哔哩 Wiki](https://wiki.biligame.com/yh/)、[Fandom](https://neverness-to-everness.fandom.com/)、[nte.hq1.pro](https://nte.hq1.pro/)、[everness.info](https://everness.info/zh-Hans)）。数值、时长和判定需对照游戏内说明、实机表现与上游 [ok-nte](https://github.com/BnanZ0/ok-nte) 的实际实现核实。工坊社区角色与出招表代码见 [ok-nte-char-code](https://github.com/BnanZ0/ok-nte-char-code)。

无需完整宿主源码或 Git 提交。以 Skill 目录为工作目录，将 [清单](assets/team.json) 与 [角色模板](assets/rotation_template.py) 复制到空包目录，按游戏顺序填写槽位、类名、作者和版本。先按[学习路线](references/learning-map.md)实现单角色，再按 [API 速查](references/api_reference.md) 与[合轴清单](references/synergy-checklist.md)设计全队。

```powershell
python scripts/validate_package.py $PackageDir
python scripts/validate_package.py $PackageZip --json
```

两次检查之间只把清单和声明的源码放在 ZIP 根目录。检查器仅验证结构、语法和顶层类，无法确认运行时兼容性或代码安全。交付时列出宿主版本假设、槽位、动作顺序、失败分支、验证结果和未实测项。实机另按[测轴流程](../ok-nte-rotation-benchmark/SKILL.md)取得授权。

## 既有包审查与迁移

运行 `python scripts/classify_plan.py $ArchiveOrDirectory --json`，同时检查新旧 API、内部访问和固定轴标记。`manifest_status` 记录对象清单是否可读，`decode_errors` 给出解码失败的成员，`parse_error` 表示语法错误后退回文本扫描，可能误报。分类退出码 0 表示全部读出，1 表示没有成功项，2 表示参数错误，3 表示部分失败。按[迁移对照](references/legacy-and-fixed-axis.md)逐步替换，再运行严格校验。陌生源码只做静态阅读，重点检查模块顶层副作用、文件和网络操作。

## ok-nte 源码贡献

仅当目标是修改宿主时，核对目标版本的 BaseChar、Planner 公开接口和工坊加载规则。遵循宿主贡献说明，执行相关测试并说明兼容性变化。提交和发布按用户授权处理。
