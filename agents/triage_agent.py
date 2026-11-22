from config import settings
from core.base_agent import BaseAgent


class TriageAgent(BaseAgent):
    """
    Agent 1: Omnichannel Inquiries & First-Response Triage Agent.
    Powered by Tier 1 Fast Model (gpt-5.6-sol).
    Prompts loaded dynamically from separated prompts/role/triage.md (key: triage).
    """

    def __init__(self):
        super().__init__(
            name="triage_agent",
            role_description="Omnichannel Inquiries & First-Response Triage Agent",
            model_name=settings.MODEL_FAST,
            max_steps=2,
            prompt_name="triage",
        )
