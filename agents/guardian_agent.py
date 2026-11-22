from config import settings
from core.base_agent import BaseAgent


class GuardianAgent(BaseAgent):
    """
    Agent 8: Platform Guardian, Compliance & Safety Supervisor Agent.
    Powered by Tier 1 Fast Model (gpt-5.6-sol).
    Prompts loaded dynamically from separated prompts/role/guard.md (key: guardian).
    """

    def __init__(self):
        super().__init__(
            name="guardian_agent",
            role_description="Safety Guardian & Compliance Supervisor Agent",
            model_name=settings.MODEL_FAST,
            max_steps=2,
            prompt_name="guardian",
        )
