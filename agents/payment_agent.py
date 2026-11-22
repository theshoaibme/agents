from config import settings
from core.base_agent import BaseAgent


class PaymentAgent(BaseAgent):
    """
    Agent 5: Payment Reconciliation & MFS Fraud Defense Agent.
    Powered by Tier 2 Standard Model (gpt-6-astra).
    Prompts loaded dynamically from separated prompts/role/pay.md (key: payment).
    """

    def __init__(self):
        super().__init__(
            name="payment_agent",
            role_description="MFS Payment Reconciliation & Fraud Detection Agent",
            model_name=settings.MODEL_STANDARD,
            max_steps=3,
            prompt_name="payment",
        )
