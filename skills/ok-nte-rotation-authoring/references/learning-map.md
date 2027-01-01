# 从单角色到整队

先用[随附模板](../README.md#先验随附模板)做离线练习。准备写实际角色时按[调研清单](research-sources.md)核实机制，把没有证据的部分列为假设。

1. **读入口。** 对照[模板源码](../assets/rotation_template.py)，分别推演 Q 成功、Q 失败但 E 成功、两者都失败时的动作。区分入口写出的普攻与 Planner 的站场兜底。
2. **加一个动作。** 按[注册规则](api_reference.md#创建-plan-与注册动作)写复合动作。分别推演 `can_execute` 返回假值和仅 `priority_ready` 返回假值时，当前角色能否执行、队友是否会切入。
3. **加一名队友。** 给[路线](api_reference.md#队友协作)加可选铺垫，明确必需步骤、超时、保留释放条件。检查未就绪、失败和过期分支。
4. **核对整队。** 用[合轴清单](synergy-checklist.md)检查增益覆盖和站场预算，再[验目录和 ZIP](../README.md#从模板到-zip)。获实机授权后才做同条件、单变量对照。
5. **迁移旧轴。** 按[迁移对照](legacy-and-fixed-axis.md)拆分旧包行为，标注仍依赖宿主内部实现的部分。

有宿主源码时可按复杂度阅读 `src/char/` 下的 Zero → Iroi → Shinku → Nitsa → Akane → Blackbird → Hotori → Baicang。每次只比较新增的动作条件、站场预算或协作依赖。
