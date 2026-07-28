"""PII controls applied before knowledge and connector boundaries."""

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RedactionResult:
    value: Any
    categories: tuple[str, ...]


class PrivacyGuard:
    """Small deterministic guard; production deployments should add a DLP service."""

    _patterns = (
        (
            "email",
            re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
        ),
        ("government_id", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
        ("payment_card", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")),
        (
            "phone",
            re.compile(r"(?<!\w)(?:\+?\d{1,3}[ .-]?)?(?:\(\d{2,3}\)[ .-]?)?\d{3}[ .-]\d{4}(?!\w)"),
        ),
    )
    _sensitive_keys = {
        "email",
        "email_address",
        "phone",
        "phone_number",
        "employee_name",
        "customer_name",
        "full_name",
        "government_id",
        "tax_id",
        "card_number",
    }

    def redact_text(self, text: str) -> RedactionResult:
        redacted = text
        found: set[str] = set()
        for category, pattern in self._patterns:
            redacted, count = pattern.subn(f"[REDACTED:{category.upper()}]", redacted)
            if count:
                found.add(category)
        return RedactionResult(redacted, tuple(sorted(found)))

    def redact_mapping(self, payload: dict[str, Any]) -> RedactionResult:
        categories: set[str] = set()

        def visit(value: Any, key: str | None = None) -> Any:
            normalized_key = key.lower().strip() if key else None
            if normalized_key in self._sensitive_keys and value not in (None, ""):
                categories.add(normalized_key)
                return f"[REDACTED:{normalized_key.upper()}]"
            if isinstance(value, str):
                result = self.redact_text(value)
                categories.update(result.categories)
                return result.value
            if isinstance(value, dict):
                return {item_key: visit(item, item_key) for item_key, item in value.items()}
            if isinstance(value, list):
                return [visit(item) for item in value]
            return value

        return RedactionResult(visit(payload), tuple(sorted(categories)))
