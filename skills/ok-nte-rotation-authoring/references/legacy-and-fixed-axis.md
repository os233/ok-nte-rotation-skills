# 旧写法迁移与固定轴风险

## 识别废弃 API

出现下列任一模式，把该方案判为旧写法；可读取其流程意图，但不作为新代码模板：

- `combat_plan(self, context)`、`combat_policies(self, context)`、`describe_role(self, context)` 等带 context 的 hook。
- `combat_intents(context)`、`ActionIntent`、`FollowupStep`、`ActionReservation`。
- `click_skill_action()`、`click_ultimate_action()`、`click_arc_action()`、`planner_action(...)`。
- `self.plan(skill, ultimate, entry=generator)` 这种把动作对象和 generator entry 一起传入的写法。
- 直接调用 `task._switch_to_char(...)`、`decide_switch()` 等内部方法，或 monkeypatch 声音触发回调。

兼容层仍支持旧写法，但文档已标记为 deprecated；旧语义里 `None` 算失败，新语义里只有 `False` 算失败，移植时要显式返回布尔值。

## 迁移对照

| 旧写法 | 新写法 |
| --- | --- |
| `combat_intents(context)` | `combat_plan()` + `plan.register(...)` |
| `click_skill_action()` / `click_ultimate_action()` | `register_skill(plan)` / `register_ultimate(plan)` |
| `self.plan(a, b, entry=generator)` | `plan = self.plan()` → 注册动作 → `plan.entry = self.perform_entry` |
| generator 的 `yield` 返回值判断 | 普通方法调用 + 显式 `if self.click_skill():` 分支 |
| `planner_action(...)` | `plan.register(..., slot=..., tags=..., can_execute=..., priority_ready=...)` |
| 手写队友切人和步骤记账 | `combat_context.request_route([...])` |
| 手写保留标记 | `combat_context.reserve_actions([...], until=...)` |
| 手写窗口状态 | `combat_context.open_window(until=..., reason=...)` |
| `time.sleep()` / `time.time()` | `self.sleep()` / `self.clock.timer()` / `self.clock.now()` |

移植示例（旧）：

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

移植后：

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

普通轴把切人决策交给 planner；固定轴把整场战斗写在一次 `perform()` 里，切人、按键、等待全部自控，直到脱战才把控制权还给框架。这样 planner 没有机会在中途按评分换人。

成本很高，通常伴随：

- 整段跳过 `switch_next_char()`，并把 `has_intro` 压成 `False`，避免环合反应抢切。
- 注意 `decide_switch()` 还把"协奏值满"算作入场资源，只清 `has_intro` 不够。
- 交人走带 `has_intro=False, retry_intro=False` 的内部切人方法；`retry_intro=True` 会重新触发切人决策。
- 角色外壳通过相对导入共享同一个"执行器"类，只继承内置角色补上按键 helper。
- 依赖具体框架版本的行为细节；升级后可能失效。

只在普通 route / reserve / window 确实无法表达目标顺序时才考虑固定轴，并在交付说明中写明版本绑定风险。

## 固定轴踩坑清单

内部切人和替换声音回调都是版本绑定的高风险方案。优先保留宿主调度与恢复机制，以下仅用于审查旧包。

### 按键与图标

- 按宿主映射区分 `click_ultimate()` 终结技、`click_skill()` 技能、`click_arc()` 弧盘。
- 角色没有弧盘技能时设置 `planner_handles_arc = True`，否则上场时默认入口会先按一次弧盘键，顶掉轴的第一步。
- 使用当前在场角色的 `click_skill()`。轮询可能在技能不可用、队伍 UI 消失或超时时退出，不能保证自动补到命中。队友在场时要先取当前角色。
- 大招是否真的放出要查图标从亮变不可用，不要按完就等动画。没放出却等动画会让角色站着发呆。
- 强化技能看对应图标或资源状态；图标没亮就补打普攻，不要提前放普通技能，否则技能进 CD 会把强化形态吃掉。
- 当前 `click_skill()` 与 `click_ultimate()` 尝试超时都会抛 `NotInCombatException`，异常文案可能相同。记录当前动作后让宿主处理脱战，禁止按文案吞异常并继续发键。
- 按技能前先确认队伍 UI 已恢复；过场动画期间按键会被直接丢弃。

### 等待与动画

- 大招后的等待用条件驱动：先见过战斗 UI 消失、再看到它回来才提前结束，固定上限只作兜底。
- 大招动画期间让 `skip_combat_check()` 返回 True。变身动画会盖住血条和锁定 UI，框架会误判断脱战并重新 load_chars，导致轴从头开始。
- 连点普攻用短间隔配合图标轮询，以便资源一亮就停手；长固定等待会明显拖慢响应。

### 调度与时序

- 开战首切用 `combat_start_priority` 指定主角，否则上一场停留的角色会先上场，再交回来时多一次乱切。
- 插入式角色用"能量上升沿"触发，避免技能放完能量仍满时立刻重复插入。
- 闪避/反击触发会暂停主线程执行闪避动作，可能打断连点循环；是否替换触发回调属于高风险改动，必须说明并保留原路径。
- 中途脱战或被击杀应让轴结束，下次开战从开局动作重新开始；异常时记录并停止，避免一处错误带崩整场。

源码贡献时另行核对宿主的注释和文档约定。
