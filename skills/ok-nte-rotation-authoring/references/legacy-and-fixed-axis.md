# 旧写法迁移与固定轴风险

已有 ZIP 先按[审包步骤](../README.md#审包与迁移)静态检查。分类器命中 `fixed_axis` 后，沿 `perform()` 读到切人位置，核实是否接管了整场调度。

## 识别旧接口与内部访问

以下模式需要逐项审查。读出流程意图后，再决定如何迁移。

- `combat_plan(self, context)`、`combat_policies(self, context)`、`describe_role(self, context)` 等带 context 的 hook。
- `combat_intents(context)`、`ActionIntent`、`FollowupStep`、`ActionReservation`。
- `click_skill_action()`、`click_ultimate_action()`、`click_arc_action()`、`planner_action(...)`。
- `self.plan(skill, ultimate, entry=generator)` 这种把动作对象和 generator entry 一起传入的写法。
- 直接调用 `task._switch_to_char(...)`、`decide_switch()` 等内部方法，或 monkeypatch 声音触发回调。

兼容层只给 `combat_plan`、`combat_policies` 和 `switch_in_guard` 适配旧 `context` 参数。`describe_role(self, context)` 不在其中，当前调度也不会调用 `combat_intents`。新包按[当前签名](api_reference.md#四个-hook-的当前签名)编写。

旧 `ActionIntent` 把 `None` 算作失败。新注册动作返回 `None` 时按成功记账，返回 `False` 或失败的 `ActionResult` 才表示失败。`plan.entry` 的返回值不代替动作结果。需要分支判断时显式返回布尔值。

## 迁移对照

| 旧写法 | 新写法 |
| --- | --- |
| `combat_intents(context)` | `combat_plan()` + `plan.register(...)` |
| `click_skill_action()` / `click_ultimate_action()` / `click_arc_action()` | `self.register_skill(plan)` / `self.register_ultimate(plan)` / `self.register_arc(plan)` |
| `self.plan(a, b, entry=generator)` | `plan = self.plan()` → 注册动作 → `plan.entry = self.perform_entry` |
| generator 的 `yield` 返回值判断 | 普通方法调用 + 显式 `if self.click_skill():` 分支 |
| `planner_action(...)` | `plan.register(..., slot=..., tags=..., can_execute=..., priority_ready=...)` |
| 手写队友切人和步骤记账 | `self.combat_context.request_route([...])` |
| 手写保留标记 | `self.combat_context.reserve_actions([...], until=...)` |
| 手写窗口状态 | `self.combat_context.open_window(until=..., reason=...)` |
| `time.sleep()` / `time.time()` | `self.sleep()` / `self.clock.timer()` / `self.clock.now()` |

下面是一个先 E 后 Q 的旧包片段。这里只对照流程，和随附模板的 Q 优先策略不同。

```python
def combat_plan(self, context):
    skill = self.click_skill_action()
    ultimate = self.click_ultimate_action()

    def entry():
        yield skill
        result = yield ultimate
        if result:
            self.perform_in_ult(context)

    return self.plan(skill, ultimate, entry=entry)
```

迁移后，假设同一类的 `perform_in_ult` 也已改为无参调用。保留旧逻辑，即使 E 失败也尝试 Q，只有 Q 成功才进入后续动作。

```python
def combat_plan(self):
    plan = self.plan()
    self.register_skill(plan)
    self.register_ultimate(plan)
    plan.entry = self.perform_entry
    return plan

def perform_entry(self):
    self.click_skill()
    if self.click_ultimate():
        self.perform_in_ult()
```

## 固定轴是什么

普通轴把切人决策交给 Planner。固定轴把整场战斗写在一次 `perform()` 里，切人、按键、等待全部自控，直到脱战才把控制权还给框架。这样 Planner 没有机会在中途按评分换人。

审查旧包时留意以下版本依赖。

- 整段跳过 `switch_next_char()`，并把 `has_intro` 压成 `False`，避免环合反应抢切。
- 审查 `decide_switch()` 对环合资源的判断。只清 `has_intro` 可能仍会触发切人。
- 交人走带 `has_intro=False, retry_intro=False` 的内部切人方法；`retry_intro=True` 会重新触发切人决策。
- 角色外壳通过相对导入共享同一个执行器类，只继承内置角色补上按键 helper。
- 依赖具体框架版本的行为细节；升级后可能失效。

只在普通 route / reserve / window 确实无法表达目标顺序时才考虑固定轴，并在交付说明中写明版本绑定风险。

## 固定轴踩坑清单

内部切人和替换声音回调都是版本绑定的高风险方案。优先保留宿主调度与恢复机制，以下仅用于审查旧包。

### 按键与图标

- 按宿主映射区分 `click_ultimate()` 终结技、`click_skill()` 技能、`click_arc()` 弧盘。
- 继承默认 `perform` 时，入口会先尝试弧盘。需要自行接管时在基类初始化后设置 `self.planner_handles_arc = True`，仅写类属性会被实例默认值遮蔽。完全重写 `perform` 的包要按实际调用核对。
- 使用当前在场角色的 `click_skill()`。轮询可能在技能不可用、队伍 UI 消失或超时时退出，不能保证自动补到命中。队友在场时要先取当前角色。
- 大招是否真的放出要查图标从亮变不可用，不要按完就等动画。没放出却等动画会让角色站着发呆。
- 强化技能看对应图标或资源状态；图标没亮就补打普攻，不要提前放普通技能，否则技能进 CD 会把强化形态吃掉。
- 当前 `click_skill()` 与 `click_ultimate()` 尝试超时都会抛 `NotInCombatException`，异常文案可能相同。记录当前动作后让宿主处理脱战，禁止按文案吞异常并继续发键。
- 按技能前先确认队伍 UI 已恢复；过场动画期间按键会被直接丢弃。

### 等待与动画

- 大招后的等待用条件驱动：先见过战斗 UI 消失、再看到它回来才提前结束，固定上限只作兜底。
- 变身动画可能遮住血条和锁定 UI，导致误判脱战并重新加载角色。旧包若用 `skip_combat_check()` 跳过常规检查，核对生效条件、时限和恢复路径，避免掩盖真正的脱战。
- 连点普攻用短间隔配合图标轮询，以便资源一亮就停手；长固定等待会明显拖慢响应。

### 调度与时序

- 先确认宿主开启了开战首切，再看 `combat_start_priority` 排序。`AutoCombatTask` 可以关闭首切，不能只凭角色声明推断上场顺序。
- 插入式角色在能量首次达到阈值时触发，避免技能放完能量仍满时立刻重复插入。
- 闪避/反击触发会暂停主线程执行闪避动作，可能打断连点循环；是否替换触发回调属于高风险改动，必须说明并保留原路径。
- 中途脱战或被击杀应让轴结束，下次开战从开局动作重新开始；异常时记录并停止，避免一处错误带崩整场。

源码贡献时另行核对宿主的注释和文档约定。
