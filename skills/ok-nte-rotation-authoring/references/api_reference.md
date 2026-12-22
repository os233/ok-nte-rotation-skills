# 当前 Planner API 速查

权威来源是 `docs/zh-CN/development/combat-planner.md` 和 `src/char/BaseChar.py`。本文件只做快速索引；出现冲突时以权威来源为准。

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

`describe_role()`、`combat_plan()`、评分条件、`switch_in_guard()` 和到期条件都不发布请求或发送输入。`combat_plan(context)` 这类带 context 的签名是旧兼容写法。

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
    self.register_arc(plan)               # 弧盘, 默认不主动切人
    plan.add(FieldClaim.high(reason="burst window"))
    plan.entry = self.perform_entry
    return plan

def perform_entry(self):
    if self.click_ultimate():
        self.continues_normal_attack(0.8)
        return
    self.click_skill()
```

`register_skill` / `register_ultimate` / `register_arc` 支持 `name`、`tags`、`add_tags`、`reason`、`can_execute`、`priority_ready`。终结技和技能 helper 自带槽位与冷却检查；`priority_ready=False` 只取消切人评分资格，`can_execute=False` 才是硬禁止。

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

`click_ultimate()`、`click_skill()`、`click_arc()` 分别执行终结技、角色技能、弧盘，实际按键取决于宿主映射。`register_arc()` 不会自动设置 `planner_handles_arc = True`，需要接管默认弧盘行为时显式设置并检查是否重复触发。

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
- `return_to_source=True` 让路线完成后优先切回发布者。

保留与窗口：

```python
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

其他请求：`context.request_switch(char)`、`context.request_role(role)`、`context.request_tags(tags, count=2)`。路线和请求返回 handle，可用 `on_fulfilled` / `on_failed` / `on_expired` 订阅回调。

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

[示例](../assets/team.json)使用 `format_version` 1、非空 name 和 author、无多余前导零的 major.minor.patch 版本。slots 有 1–4 项，index 为互异的 0–3。builtin 使用 `builtin:` 开头的 impl_id。external 独占一个根目录 .py，class_name 为合法标识符且对应顶层类。用 [validate_package.py](../scripts/validate_package.py) 校验后仍需审查源码，导入会执行代码。
