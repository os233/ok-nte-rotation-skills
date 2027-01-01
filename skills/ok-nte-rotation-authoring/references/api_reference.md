# 当前 Planner API 速查

以目标宿主的实际调用和签名为准，对照 `docs/zh-CN/development/combat-planner.md`。下列入口核于上游 `8cd46ec3` 与开发版 `8093f0aa`。

## 队伍加载与战斗入口

1. `BaseCombatTask.load_chars() → _load_chars() → _load_team(count)`。先读 `CustomCharManager.get_team_selection()` 的 `fixed_slots` 和 `auto_match`。固定预设与自动匹配互斥。槽位有 `char_id` 或 `impl_id` 就直接采用，空槽才从同一帧裁图，`identify_char(...)` 返回 `(char_id, confidence)`，未认出为 `("", 0.0)`。
2. 自动匹配用完整、无空值且不重复的角色 ID 集合比对预设，忽略顺序。只取一个有效实现覆盖数最多的预设，同分保留先遇到的方案。结果是 `{char_id: impl_id}`，没有覆盖时为 `{}`。勿拼接多个方案。
3. `src/char/core/CharFactory.py` 的 `get_char_by_id(task, index, char_id, confidence=1, impl_id=None)` 接收槽位实现或匹配覆盖。仅 `impl_id is None` 时查角色默认实现。注册类按 `cls(task, index, char_id=char_id, confidence=confidence)` 构造，自定义出招表走 `CustomChar`，未知实现回退 `BaseChar`。旧的 `get_char_by_pos` 和 `get_char_by_impl_id` 已移除。核对本场 `chars` 中的实际实现，再分析动作。
4. 队伍载入后 `combat_planner.reset(chars)` 调用长期策略，随后逐角色 `reset_state()`。`AutoCombatTask.run()` 与 `BaseCombatTask.combat_once()` 的循环均调用当前角色的 `perform()`。默认实现记录首次登场、处理入场与默认弧盘，再交给 `perform_current_char(self)`，正常返回后刷新冷却并切人。重写 `perform` 要单独核对这些行为。
5. 仅开发版的 `combat_once` 还接受 `empty_bar_guard_seconds=0, no_bar_timeout=0`。前者关闭时不检查血条，开启时后者为 0 表示采用前者的三倍，负值关闭从未见血条的超时检查。上游入口和角色方法不接收这两个参数。

## 出招核查

- 从 `BaseChar.perform` 跟到实际的 `plan.entry`。对比内置与外置角色覆盖的方法，列出普攻、技能、重击、弧盘和切人各自由谁调用。不要把已被替换的内置手法计入外置轴。
- 沿调用读到返回值。核对 `click_skill`、`_finish_skill_action`、`heavy_attack`、声音中断后的恢复和按键释放。发送次数无法独自证明强化形态、最后一段命中或伤害结算。需要形态或资源判定时列出可见信号。
- 对照 Planner 文档的动作注册、路线、保留与窗口。逐步记下“调用前状态 → 硬条件与保留 → 实际输入 → 返回值 → 下一次调度”。例如 Q1 设置 in_ult 后，检查补 E 的 can_execute 是否仍成立。疑问沿宿主的注册包装和调度实现核实。
- 角色对象路线执行普通回合，指定方法或动作步骤按对应返回值判定。核对路线兑现时真正放出了什么。保留 Q2 时推演首帧未亮、E/Q 都未亮、单 E、超时和死亡，检查是否反复切入却没有可用动作。区分评分条件 priority_ready 和执行硬条件 can_execute。
- 选变量前先统计目标分支次数。没触发时保留为对照，无法把快慢归给改动。区分未就绪、点击失败和总时限时需要分别记录退出原因，仅有 casts=0 时保留未知。

## 导入边界

```python
from src.char.BaseChar import BaseChar
from src.combat.planner import (
    FieldClaim, Planner, RoleProfile, SwitchInGuard,
)
```

仅从 `src.combat.planner` 导入。不要导入 `src.combat.planner.core`、`types`、`context`、`requests`、`state`，不要操作 `CombatContext` 内部字段。

## 四个 hook 的当前签名

```python
def describe_role(self):                     # 返回 RoleProfile, 只做查询
def combat_plan(self):                       # 返回 CombatPlan, 只创建 plan 与注册
def combat_policies(self):                   # 无参, reset 后调用, 发布长期策略
def switch_in_guard(self, from_char, has_intro):  # 返回 SwitchInGuard
```

`describe_role()`、`combat_plan()`、评分条件、`switch_in_guard()` 和到期条件都不发布请求或发送输入。`compatibility.adapt_character_hooks` 对 `combat_plan`、`combat_policies` 和 `switch_in_guard` 保留旧 context 适配。`describe_role` 不在该适配列表。新包一律按上面的签名写。

## RoleProfile 常用字段

| 字段 | 效果 |
| --- | --- |
| `role` | `Planner.Role.MAIN_DPS` / `SUB_DPS` / `SUPPORT`，默认 `SUB_DPS`。 |
| `field_preference` | 站场倾向，例如 `Planner.FieldPreference.SETUP_ONLY`，默认按 role 推导。 |
| `max_field_time` | 内建普攻兜底的站场预算，默认 1.5 秒；`0` 关闭兜底。 |
| `combat_start_priority` | 大于 0 时参与开战首切，数值高者优先。 |

## 创建 plan 与注册动作

```python
def combat_plan(self):
    plan = self.plan()
    self.register_ultimate(plan)          # 终结技, ActionSlot.ULTIMATE
    self.register_skill(plan)             # 技能, ActionSlot.SKILL
    plan.add(FieldClaim.high(reason="burst window"))
    plan.entry = self.perform_entry
    return plan

def perform_entry(self):
    if self.click_ultimate():
        self.continues_normal_attack(0.8)
        return
    self.click_skill()
```

示例与[模板](../assets/rotation_template.py)的普通入口相同。Q 成功后普攻并返回，只有 Q 返回假值才尝试 E。若没有成功的注册动作，也没有让出回合或被协作请求阻断，Planner 才可能用剩余站场预算补普攻。不要把 `max_field_time` 当成整个 entry 的硬超时。

`register_skill`、`register_ultimate`、`register_arc` 和 `plan.register` 都写入计划并返回 `None`。首个参数之后仅用关键字。`can_execute` 和 `priority_ready` 传无参函数或 `None`，勿直接传布尔值。前者返回假值会阻止执行和评分，后者返回假值仅排除切人评分。E/Q 的注册 helper 还会先检查技能是否就绪，额外条件无法放宽此门槛。弧盘默认 `priority_ready=lambda: False`。

复合动作使用 `plan.register()`，并显式给出 `slot`、`tags`、条件：

```python
plan.register(
    self.perform_burst,
    slot=Planner.ActionSlot.CUSTOM,
    tags={Planner.ActionTag.DAMAGE},
    reason="burst available",
    can_execute=lambda: self.ultimate_available(),
    priority_ready=lambda: self.ultimate_available(),
)
```

- 同一计划内每个方法只注册一次；同一 slot 可注册多个不同方法，按注册顺序选首个可执行动作。
- `slot` 除 `Planner.ActionSlot` 枚举外，在 `plan.register()`、`Planner.Route.action()`、`Planner.Reserve.action()`、`ExpectedEntry`、`combat_context.strict_route_wants_action()` 和 `combat_context.is_slot_available()` 中均支持非空自定义字符串（空字符串会抛 `ValueError`），用于把角色特定动作与普通槽位隔离（示例：`Blackbird.END_ULT_SLOT = "blackbird_end_ult"` 配合 `Nitsa` 保留）。
- 未注册方法仍可直接调用，但不参与评分、route 匹配或记账；其内部调用的已注册动作仍会检查许可。
- 注册动作返回 `True` / `False` / `None` / `ActionResult`。`False` 表示失败；需要判断时显式返回布尔值。
- 参数写在调用处，方法参数需有默认值；同一技能两种形态写成两个方法。

- `click_ultimate(send_click=True, wait_if_no_cd=0)` 受本场 `use_ultimate` 控制。开发版在已就绪但战斗状态不确定时最多等待 8 秒，守卫超时只退出等待，调用者仍继续尝试。上游没有这段 8 秒上限。
- `click_skill(down_time=0.05, post_sleep=0, send_click=True, time_out=0)` 的 0 使用宿主默认 15 秒。E/Q 的尝试超时会走 `raise_not_in_combat`。正常布尔返回描述 helper 判定，命中与伤害另验。
- `click_arc()` 转发 `send_arc_key()` 的结果。`register_arc(plan)` 不会设置 `planner_handles_arc = True`。接管弧盘时显式设置该标志，并把动作放进实际执行的入口。

`plan.entry` 指向编排函数，可以自然结束或提前返回，不能用它的返回值判断每一步是否成功。注册动作的 `None` 按新接口视为成功，`ActionResult` 携带显式结果。供 `if` 判断的辅助函数应在所有分支返回明确的布尔值。

## 队友协作

放在 entry、动作方法或回调中，通过 `self.combat_context` 发布：

```python
self.combat_context.request_route(
    [
        Planner.Route.optional(a.click_ultimate),
        Planner.Route.action(a, slot=Planner.ActionSlot.SKILL),
        Planner.Route.reaction(a, b, optional=True),
        b,
    ],
    reason="team setup",
    timeout=8,
)
```

- `a.click_skill` 表示切到 A 后按默认参数调用该方法；传角色对象表示完整一轮 entry。
- `action` / `reaction` 默认必需；`optional=True` 时不可用或失败则跳过整步。
- 新路线在当前 entry 返回后才启用，不打断发布者后续代码；后发布的路线替换前面的路线。
- `request_route` 默认 `until=None, return_to_source=False, timeout=None`。`timeout` 是非负秒数，只能按关键字传，与 `until` 互斥。`return_to_source=True` 在完成后给发布者普通切人评分加分，仍需满足切入条件。

保留与窗口：

```python
context = self.combat_context
context.reserve_actions(
    [Planner.Reserve.action(teammate, slot=Planner.ActionSlot.SKILL)],
    until=self.is_record_expire,
    reason="hold teammate skill",
)

timer = self.clock.timer(timeout=6)
window = context.open_window(until=timer.expired, reason="record window")
window.reserve_actions([Planner.Reserve.action(teammate, slot=Planner.ActionSlot.ULTIMATE)])
self.record_window = window
```

- 保留用于队友，限制该角色该 slot 的动作（`slot` 支持 `Planner.ActionSlot` 枚举或非空自定义字符串）；当前路线明确要求的动作可消费保留。
- `until` 必填，可用 `Planner.NEVER_EXPIRES`；永久保留不接受 `on_finish`。
- 窗口到期会结束尚未完成的子路线和保留；到期后追加非空请求会报错。

其他请求：`context.request_switch(char)`、`context.request_role(role)`、`context.request_tags(tags, count=2)`。`request_tags` 的 `count` 默认 1。空路线或空保留返回 `None`。发布后取得 handle 才可用 `on_fulfilled` / `on_failed` / `on_expired` 订阅回调。

入场诉求用 `plan.add(FieldClaim.high(...))`；严格诉求用 `FieldClaim.strict(...)` 要求下一次调度优先切入。`FieldClaim` 可带 `expected_entry=ExpectedEntry(slot=...)` 指定优先动作。Planner 也会自动为本场最久未登场且可切入的单一队友按时长升级普通 `FieldClaim`（以 `last_switch_time` 或开战时间为基准：10 秒 `low`、20 秒 `normal`、30 秒 `high`）；仅具备可参与切人评分的动作、站场兜底或显式 `FieldClaim` 的队友才参与该加分。

延迟普通切入用 `SwitchInGuard.delay_until_ready(condition=..., timeout=...)`；条件满足或超时都会继续切人。

## 计时与等待

追短暂信号时，先画出宿主每段等待实际调用的函数。冷却确认可能在 task.wait_until 内调用可用性查询，单靠角色 sleep 无法覆盖。只在已发键的执行窗口观察原查询帧，保留原返回值，退出时清除跟踪。评分与排程仍须只读。不要用伪造冷却或强制终止技能循环换取提前出手。

复盘时分开记录单次 helper 耗时、发键次数、冻结、资源和实际命中。先用同一批裁剪帧覆盖早返回、晚返回、闪避、点阵、遮挡和单帧误报，再决定是否实测。切人要区分动作完成、交回控制与目标角色实际出现。

- 用 `self.clock.timer(timeout=...)` 和 `expired()`；高精度用 `precise=True`。
- 用 `self.clock.now()` 读统一单调时间；不用 `time.time()` / `time.monotonic()` / `time.perf_counter()`。
- 蓄力/长按等待若需在声音触发闪避/反击打断后自动恢复（如重击重按鼠标），使用 `self.sleep_with_sound_recovery(duration, on_resume=..., compensate=True)`（`heavy_attack()` 内部已接入）。
- 长等待期间需要时调用 `check_combat`，避免与脱战检测脱节。
- 首次登场逻辑用 `self.is_first_engage()` 或全场只消费一次的 `self.consume_first_engage()`。

## 工坊外置包

目录索引的 `archive` 指向 `codes/` 下的 ZIP，路径不得含 `..`。ZIP 内部是扁平根目录，禁止 `codes/` 前缀、目录、分隔符、`..`、符号链接、加密和重复成员。

ZIP 和解压总量各最多 2 MiB，最多 5 个文件。仅包含 UTF-8 的 `team.json`（最多 64 KiB）和每个 external 槽位声明的 UTF-8 Python 文件（每个最多 512 KiB）。额外的 `common.py` 或缓存会导致实际集合与声明不一致。

[示例](../assets/team.json)使用 `format_version` 1、非空 name 和 author、无多余前导零的 major.minor.patch 版本。slots 有 1–4 项，index 为互异的 0–3。builtin 使用 `builtin:` 开头的 impl_id。external 独占一个根目录 .py。按 `WorkshopInstallation.from_dict`，文件名不得以 `_` 或点开头，不含 Windows 禁用字符，忽略大小写后仍唯一。运行时 `CharRegistry` 要求每个文件恰有一个本模块定义的 `BaseChar` 子类，类名要与 `class_name` 完全一致。安装后按目录和文件主名的小写形式生成 `external:目录/文件主名`，映射槽位的 `char_id` 初始为空，不能据此推定已自动匹配。

`--check-hooks` 只核对声明类直接定义的方法。对 `plan.entry = self.method` 和 `self.plan(entry=self.method)` 检查同步无参调用，对构造器按工厂实参绑定，不求值默认表达式。继承、动态绑定、实际注册和返回值仍需另核。用 [validate_package.py](../scripts/validate_package.py) 校验后仍需审查源码，导入会执行代码。
