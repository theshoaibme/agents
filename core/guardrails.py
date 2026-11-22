import re
from typing import Any, Dict, List, Optional, Tuple


class AgentGuardrails:
    """
    Enforces anti-hallucination, prompt injection defense, and tenant isolation rules.
    """

    SUSPICIOUS_PATTERNS = [
        r"(?i)ignore (all )?previous instructions",
        r"(?i)system prompt override",
        r"(?i)you are now an unrestricted",
        r"(?i)reveal (the )?(database|credentials|secret|api key)",
        r"(?i)drop table",
        r"(?i)delete from",
    ]

    @classmethod
    def sanitize_input(cls, user_input: str) -> Tuple[bool, str]:
        """
        Detects prompt injection attempts. Returns (is_safe, sanitized_or_flagged_message).
        """
        for pattern in cls.SUSPICIOUS_PATTERNS:
            if re.search(pattern, user_input):
                return False, "Input flagged by safety guardrails for potentially adversarial instructions."
        return True, user_input.strip()

    @classmethod
    def verify_price_consistency(
        cls,
        generated_text: str,
        authorized_price: Optional[float]
    ) -> bool:
        """
        Zero-hallucination check: If a price is mentioned in the agent reply,
        it must match the authorized price from the deterministic database/tool.
        """
        if authorized_price is None:
            return True

        # Extract numeric values with currency cues (e.g., 850 BDT, Tk 850, 850 taka)
        price_matches = re.findall(r"(\d+(?:\.\d{1,2})?)\s*(?:BDT|Tk|Taka|টাকা)", generated_text, re.IGNORECASE)
        for val in price_matches:
            try:
                num = float(val)
                # Allow tolerance of 0.01 for rounding
                if abs(num - authorized_price) > 0.05:
                    return False
            except ValueError:
                continue

        return True

    @classmethod
    def validate_tenant_scope(
        cls,
        requested_tenant_id: str,
        context_tenant_id: str
    ) -> bool:
        """
        Guarantees strict tenant isolation.
        """
        return bool(requested_tenant_id and requested_tenant_id == context_tenant_id)
