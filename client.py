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
    ) -> str:
        """
        Generates a completion using AgentRouter's /v1/messages endpoint (compatible with gpt-6.1-sol, gpt-6-astra, gpt-5.6-sol).
        """
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens or settings.MAX_TOKENS_DEFAULT,
        }
        # Only attach temperature if model allows it (Sol & Astra models reject custom temperature)
        if temperature is not None and not any(k in model.lower() for k in ["sol", "astra", "reason", "6.1"]):
            payload["temperature"] = temperature
        if system:
            payload["system"] = system

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            url = f"{self.base_url}/messages"
            response = await client.post(url, headers=self.headers, json=payload)

            if response.status_code != 200:
                logger.error(
                    "AgentRouter error [%s]: %s", response.status_code, response.text
                )
                raise RuntimeError(
                    f"AgentRouter request failed ({response.status_code}): {response.text}"
                )

            data = response.json()
            content_blocks = data.get("content", [])
            if not content_blocks:
                return ""
            texts = [
                b.get("text", "")
                for b in content_blocks
                if isinstance(b, dict) and b.get("text")
            ]
            return "".join(texts) if texts else ""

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
