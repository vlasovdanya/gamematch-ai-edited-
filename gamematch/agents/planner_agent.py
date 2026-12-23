"""Planner Agent — Алексей: intent, preferences, constraints and clarification."""
class PlannerAgent:
    name = "planner"
    owner = "Алексей"
    responsibility = "intent, preferences, constraints and clarification routing"

    def __init__(self, service):
        self.service = service

    def run(self, state):
        return self.service.n_understand(state)
