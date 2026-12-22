# ok-nte-rotation-authoring

编写、审查、迁移和调试 `ok-nte` 战斗轮转（轴/出招表/轮转）与工坊外置角色包。当前 API 基线为无参 `Planner` 写法；完整流程、交付说明与授权边界见 [SKILL.md](SKILL.md)。

## 三种工作模式

| 模式 | 适用场景 | 做法 |
| --- | --- | --- |
| 外置包编写（默认） | 新建或修改角色轮转，无需完整宿主源码或 Git 提交 | 以本 Skill 目录为工作目录，将 [assets/team.json](assets/team.json) 与 [assets/rotation_template.py](assets/rotation_template.py) 复制到空包目录，按游戏顺序填写槽位、类名、作者和版本；按参考文档实现单角色与全队，最后做目录与 ZIP 校验 |
| 既有包审查与迁移 | 收到下载的工坊 ZIP、旧写法包或需要排查的轴 | 先用 `classify_plan.py` 静态分类，识别旧 API、内部访问和固定轴；按 [references/legacy-and-fixed-axis.md](references/legacy-and-fixed-axis.md) 逐步替换为公开接口，再运行严格校验 |
| `ok-nte` 源码贡献 | 目标明确是修改宿主而非仅写外置包 | 核对目标版本的 `BaseChar`、`Planner` 公开接口和工坊加载规则，遵循宿主贡献说明，执行相关测试并说明兼容性变化；提交与发布按用户授权处理 |

## 写轴参考

按 [research-sources.md](references/research-sources.md) 先查工坊，再按用途查角色机制、配队攻略和实战视频；完整八站清单、优先级和公开页面抽查记录见该文件。用 [fetch_workshop_refs.py](scripts/fetch_workshop_refs.py) 联网列出或下载只读参考文件（Python 3.12 标准库）。在本 Skill 目录执行 `python scripts/fetch_workshop_refs.py --list --query Zero`，确认范围后将 `--list` 换为 `--dest "$env:TEMP/workshop-zero"`；目标目录必须尚不存在，且应位于宿主、自动加载目录和 Python 搜索路径之外。文件设为只读，只做静态审阅，严禁导入或执行未审查代码。

## classify_plan.py 与 validate_package.py

两者都只做静态分析，不导入或执行包内代码，但用途不同。

### classify_plan.py：分类与风险识别

面向已有工坊 ZIP 或包含 ZIP 的目录，批量输出写法与风险标记，不判断包能否安装：

```powershell
# 在本 Skill 目录执行
python scripts/classify_plan.py $ArchiveOrDirectory --json
```

- 输入为目录时，只收集顶层 `*.zip` 并按文件名排序，不递归子目录；也可传入多个 ZIP 路径。已解压的单个包目录请用 `validate_package.py` 校验。
- `new_api` / `legacy_api`：是否出现当前无参 Planner 写法或旧兼容 API。
- `internal_access`：是否访问 `task._*`、调用 `_switch_to_char()` / `decide_switch()`，或使用 `sys.path`、`import time` 等。
- `fixed_axis`：是否出现 `skip_combat_check`、`has_intro=False`、`def perform(` 等固定轴特征。
- `manifest_status`：`team.json` 状态（`ok`/`missing`/`invalid`）；`decode_errors` 列出 UTF-8 解码失败成员；`parse_error` 表示语法错误后退回文本扫描，可能误报。
- 退出码：`0` 全部读出，`1` 没有成功项或未找到归档，`2` 参数错误，`3` 部分失败。

陌生源码只做静态阅读，重点检查模块顶层副作用、文件与网络操作。

### validate_package.py：严格工坊归档校验

用于交付前检查外置包目录或 ZIP 是否符合工坊归档规则：

```powershell
# 在本 Skill 目录执行
python scripts/validate_package.py $PackageDir
python scripts/validate_package.py $PackageZip --against $PackageDir --check-hooks --json
```

校验内容：

- 扁平根目录、最多 5 个普通文件；ZIP 与解压总量各不超过 2 MiB，无目录、分隔符、`..`、加密成员、符号链接或重复成员。
- `team.json` 为 UTF-8、最多 64 KiB，`format_version` 为 `1`，含非空 `author`、`name` 与 `major.minor.patch` 版本。
- `slots` 为 1–4 项，`index` 为互异的 `0–3`；`builtin` 使用 `builtin:` 开头的 `impl_id`，`external` 声明唯一 `.py` 文件与合法顶层类名。
- 实际文件集合与声明完全一致；外部 `.py` 文件不超过 512 KiB 且能通过语法解析并包含声明的顶层类。

检查器无法确认运行时兼容性或代码安全。交付时需列出宿主版本假设、槽位、动作顺序、失败分支、验证结果与未实测项；实机测轴另按[测轴流程](../ok-nte-rotation-benchmark/SKILL.md)取得授权。

交付前用 `--check-hooks` 检查声明类直接定义的同步实例方法。`describe_role`、`combat_plan`、`combat_policies` 只接收 self，`switch_in_guard` 共三个位置参数。允许继承缺省实现。`--against` 逐字节核对两边清单和源码，换行差异也会失败。静态编译在内存中完成，不执行包内代码。验包通过后记录版本、预设、唯一改动和基线 ID，再进入[测轴与验轴](../ok-nte-rotation-benchmark/SKILL.md)。

## 模板资源

- [assets/team.json](assets/team.json)：`format_version` 为 `1` 的示例清单，含一个 `external` 槽位，指向 `rotation_template.py` 中的 `ExampleRotation`。
- [assets/rotation_template.py](assets/rotation_template.py)：当前无参 Planner API 的角色模板，演示 `BaseChar` 子类、`describe_role()` 返回 `RoleProfile`、`combat_plan()` 创建 `plan` 并注册技能/终结技、`plan.entry` 编排与显式动作结果判断。

只把清单和声明的源码放入包目录，不要加入 `__pycache__`、`.pyc` 或未声明的辅助文件。归档校验要求实际文件集合与声明严格一致。

## 参考文档索引

- [references/learning-map.md](references/learning-map.md)：单角色到整队的五步学习路线。
- [references/api_reference.md](references/api_reference.md)：无参 Planner API 速查，包括导入边界、四个 hook 签名、`RoleProfile`、动作注册、路线/保留/窗口、计时与工坊包规则。
- [references/synergy-checklist.md](references/synergy-checklist.md)：多角色合轴检查清单，覆盖增益窗口、资源、站场预算、保留与路线释放。
- [references/legacy-and-fixed-axis.md](references/legacy-and-fixed-axis.md)：旧写法识别与迁移对照、固定轴定义及风险/踩坑清单。

## 独立单测

在仓库根目录执行：

```powershell
python -m unittest discover -s skills/ok-nte-rotation-authoring/tests -v
```

单测覆盖分类器、归档校验器和下载器。下载器使用 mock, 不访问外网、不导入工坊包、不连接宿主。

## 角色技能和队伍经验

查[技能名称、机制和分级倍率](references/skill-lookup.md)，查[队伍与历史版本](../ok-nte-rotation-library/SKILL.md)。

[角色技能检索](references/skill-lookup.md)需联网只读，支持整套主动与被动、逐技能等级和同名形态确认。运行 `python scripts/skill_lookup.py 早雾 --levels "a=7,e=8,q=9,support=6"`。要求本人实装等级时先用[角色页采集与复核](../ok-nte-inspect-loadout/SKILL.md)取得游戏内当前值。
