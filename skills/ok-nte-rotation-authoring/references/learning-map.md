# 轮转学习路线

先完成[写轴前调研](research-sources.md), 把待测参数写入假设表。有宿主源码时按复杂度依次阅读 `src/char/` 下的 Zero → Iroi → Shinku → Nitsa → Akane → Blackbird → Hotori → Baicang。每次对照前一个实现, 找出新增的动作条件、站场预算或协作依赖。

1. 从[角色模板](../assets/rotation_template.py)开始，说明技能可用、大招可用、两者都不可用时各走哪条路径。
2. 对照 [API](api_reference.md) 注册复合动作，分别测试不能执行和不参与切人评分的情况。
3. 给一名队友添加可选铺垫，观察路线成功、失败、过期时是否释放保留。
4. 用[合轴清单](synergy-checklist.md)核对整队预算，再用同站基线复测一次单变量修改。
5. 阅读[旧轴迁移](legacy-and-fixed-axis.md)，把旧包的行为拆成公开接口可表达的步骤，记录仍依赖宿主版本的部分。
