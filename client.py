import json
import logging
from typing import Any, Dict, List, Optional
import httpx
from config import settings

logger = logging.getLogger(__name__)


class AgentRouterClient:
    """
    Production-grade client for AgentRouter gateway.
    Handles client fingerprint headers, Anthropic / Responses formatting,
    and automatic structured JSON responses.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: Optional[float] = None,
    ):
        self.base_url = (base_url or settings.AGENTROUTER_BASE_URL).rstrip("/")
        self.api_key = api_key or settings.AGENTROUTER_API_KEY
        self.timeout = timeout or settings.REQUEST_TIMEOUT_SECONDS

        # Required headers to pass AgentRouter client fingerprint checks
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "x-api-key": self.api_key,
            "User-Agent": settings.AGENTROUTER_USER_AGENT,
            "x-app": settings.AGENTROUTER_APP_HEADER,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def generate_message(
        self,
        model: str,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: float = 0.7,
        provider: Optional[str] = None,
    ) -> str:
        """
        Generates a completion using the multi-model provider router (AgentRouter, OpenAI-compatible, Groq, Gemini, Ollama).
        """
        from providers.router import model_router

        return await model_router.generate_message(
            model=model,
            messages=messages,
            system=system,
            max_tokens=max_tokens,
            temperature=temperature,
            provider=provider,
        )

    async def stream_message(
        self,
        model: str,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: float = 0.7,
        provider: Optional[str] = None,
    ):
        from providers.router import model_router

        async for chunk in model_router.stream_message(
            model=model,
            messages=messages,
            system=system,
            max_tokens=max_tokens,
            temperature=temperature,
            provider=provider,
        ):
            yield chunk

    async def generate_json(
        self,
        model: str,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Forces valid JSON output from the model and parses it into a Python dict.
        """
        json_instruction = (
            "\n\nIMPORTANT: You must respond ONLY with valid, parseable JSON conforming "
            "to the schema or instructions provided. Do NOT include markdown codeblocks or explanation."
        )
        effective_system = (system or "") + json_instruction

        raw_output = await self.generate_message(
            model=model,
            messages=messages,
            system=effective_system,
            max_tokens=max_tokens,
            temperature=0.1,  # Lower temperature for deterministic structured output
        )

        cleaned = raw_output.strip()
        # Handle cases where model wraps in ```json ... ```
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as err:
            logger.error("Failed to parse JSON response: %s\nRaw output: %s", err, raw_output)
            raise ValueError(f"Model output is not valid JSON: {cleaned}") from err


# Shared client instance
llm_client = AgentRouterClient()
