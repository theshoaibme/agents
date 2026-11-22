from config import settings
from core.base_agent import BaseAgent


class OrderAddressAgent(BaseAgent):
    """
    Agent 3: Conversational Order Taking & Address Parsing Agent.
    Powered by Tier 2 Standard Model (gpt-6-astra).
    Prompts loaded dynamically from separated prompts/role/order.md (key: order_address).
    """

    def __init__(self):
        super().__init__(
            name="order_agent",
            role_description="Conversational Order Taking & Address Normalization Agent",
            model_name=settings.MODEL_STANDARD,
            max_steps=3,
            prompt_name="order_address",
        )
