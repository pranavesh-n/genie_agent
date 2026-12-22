"""Helpers to keep external restaurant/dish text explicitly separated as untrusted data."""

from typing import Any


def wrap_untrusted_text(text: str | None) -> dict[str, Any]:
    """Preserve original external text while explicitly marking it untrusted data.

    Security never relies on this wrapper alone: authorization, safety, pricing,
    delivery address, and confirmation rules are enforced strictly in backend code.
    """
    return {
        "trust": "untrusted_external_data",
        "text": text,
    }
