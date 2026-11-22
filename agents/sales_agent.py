from config import settings
from core.base_agent import BaseAgent


class SalesAgent(BaseAgent):
    """
    Agent 2: Consultative Sales & High-Ticket B2B Qualification Agent.
    Powered by Tier 2 Standard Model (gpt-6-astra).
    Prompts loaded dynamically from separated prompts/role/sales.md (key: sales).
    """

    def __init__(self):
        super().__init__(
            name="sales_agent",
            role_description="Consultative Sales & Lead Qualification Agent",
            model_name=settings.MODEL_STANDARD,
            max_steps=3,
            prompt_name="sales",
        )
