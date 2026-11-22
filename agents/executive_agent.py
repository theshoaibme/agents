from config import settings
from core.base_agent import BaseAgent


class ExecutiveBriefingAgent(BaseAgent):
    """
    Agent 7: Executive Morning Briefing & Proactive Insights Agent.
    Powered by Tier 3 Reasoning Model (gpt-6.1-sol).
    Prompts loaded dynamically from separated prompts/role/exec.md (key: executive).
    """

    def __init__(self):
        super().__init__(
            name="executive_agent",
            role_description="Executive Morning Briefing & Strategic Insights Agent",
            model_name=settings.MODEL_REASONING,
            max_steps=3,
            prompt_name="executive",
        )
