from config import settings
from core.base_agent import BaseAgent


class InventoryAgent(BaseAgent):
    """
    Agent 6: Autonomous Inventory & Supplier Reordering Agent.
    Powered by Tier 3 Reasoning Model (gpt-6.1-sol).
    Prompts loaded dynamically from separated prompts/role/stock.md (key: inventory).
    """

    def __init__(self):
        super().__init__(
            name="inventory_agent",
            role_description="Supply Chain Forecasting & Reorder Optimization Agent",
            model_name=settings.MODEL_REASONING,
            max_steps=3,
            prompt_name="inventory",
        )
