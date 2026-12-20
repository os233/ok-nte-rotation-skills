# 轮转学习路线

1. 从[角色模板](../assets/rotation_template.py)开始，说明技能可用、大招可用、两者都不可用时各走哪条路径。
2. 对照 [API](api_reference.md) 注册复合动作，分别测试不能执行和不参与切人评分的情况。
3. 给一名队友添加可选铺垫，观察路线成功、失败、过期时是否释放保留。
4. 用[合轴清单](synergy-checklist.md)核对整队预算，再用同站基线复测一次单变量修改。
5. 阅读[旧轴迁移](legacy-and-fixed-axis.md)，把旧包的行为拆成公开接口可表达的步骤，记录仍依赖宿主版本的部分。

查角色技能、增益、循环与命座时，可参考社区 Wiki（[哔哩哔哩 Wiki](https://wiki.biligame.com/yh/)、[Fandom](https://neverness-to-everness.fandom.com/)、[nte.hq1.pro](https://nte.hq1.pro/)、[everness.info](https://everness.info/zh-Hans)）。数值、时长和判定需对照游戏内说明、实机表现与上游 [ok-nte](https://github.com/BnanZ0/ok-nte) 的实际实现核实。工坊社区角色与出招表代码见 [ok-nte-char-code](https://github.com/BnanZ0/ok-nte-char-code)。
