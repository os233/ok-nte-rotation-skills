"""外置角色轮转模板：使用当前无参 planner API。"""

from src.char.BaseChar import BaseChar
from src.combat.planner import Planner, RoleProfile


class ExampleRotation(BaseChar):
    """进场优先终结技, 随后技能与普通攻击。"""

    cn_name = "示例角色（轮转）"
    en_name = "Example (Rotation)"

    def describe_role(self):
        return RoleProfile(
            role=Planner.Role.SUB_DPS,
            max_field_time=1.5,
        )

    def combat_plan(self):
        plan = self.plan()
        self.register_ultimate(plan)
        self.register_skill(plan)
        plan.entry = self.perform_entry
        return plan

    def perform_entry(self):
        if self.click_ultimate():
            self.continues_normal_attack(0.8)
            return
        self.click_skill()
