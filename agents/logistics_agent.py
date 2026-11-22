from config import settings
from core.base_agent import BaseAgent


class LogisticsAgent(BaseAgent):
    """
    Agent 4: Logistics, Courier Tracking & Proactive NDR Agent.
    Powered by Tier 1 Fast Model (gpt-5.6-sol).
    Prompts loaded dynamically from separated prompts/role/ship.md (key: logistics).
    """

    def __init__(self):
        super().__init__(
            name="logistics_agent",
            role_description="Courier Tracking & Real-Time Logistics Agent",
            model_name=settings.MODEL_FAST,
            max_steps=3,
            prompt_name="logistics",
        )
