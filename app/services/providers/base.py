"""Common types, error classes, and secret-safe helpers for external providers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

DataSource = Literal["live", "mock", "simulated", "cached", "unavailable"]


class ProviderError(Exception):
    """Structured error raised by external provider adapters."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "status_code": self.status_code,
            "retryable": self.retryable,
        }


@dataclass(frozen=True)
class ProviderResult:
    """Standardized envelope returned by M1 provider adapters."""

    data: Any
    data_source: DataSource
    provider: str
    model: str | None = None
    attempts: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    error: str | None = None


def mask_secret(value: str | None) -> str:
    """Return a redacted representation of a secret for safe logging."""
    if not value or not value.strip():
        return "<not-set>"
    stripped = value.strip()
    if len(stripped) <= 6:
        return "***"
    return f"{stripped[:3]}***{stripped[-2:]}"
