"""Host adapter for the benchmark portrait step. Generated with a bound plan."""
from portrait import PLAN, execute
from src.combat.BaseCombatTask import BaseCombatTask


class Task(BaseCombatTask):
    def reset_to_start(self):
        return True

    def verify_start_state(self):
        self.next_frame()
        return self.in_team_and_world()

    def run(self):
        return execute(self, PLAN)
