"""LLM gateway contracts: provider-neutral request/response types and errors."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.core.errors import DomainError


class LLMError(DomainError):
    status_code = 502


class ProviderNotConfigured(LLMError):
    status_code = 503

    def __init__(self, msg: str):
        super().__init__(msg, code="provider_not_configured")


class PolicyViolation(LLMError):
    status_code = 403

    def __init__(self, msg: str):
        super().__init__(msg, code="data_policy_violation")


class BudgetExceeded(LLMError):
    status_code = 402

    def __init__(self, msg: str):
        super().__init__(msg, code="budget_exceeded")


class ProviderCallFailed(LLMError):
    def __init__(self, msg: str, retryable: bool = True):
        super().__init__(msg, code="provider_call_failed")
        self.retryable = retryable


class LLMOutputInvalid(LLMError):
    def __init__(self, msg: str):
        super().__init__(msg, code="llm_output_invalid")


@dataclass
class LLMRequest:
    model: str
    system: str
    user: str
    json_schema: dict
    schema_name: str = "result"
    max_tokens: int = 16000
    effort: str | None = None  # low | medium | high (providers that support it)


@dataclass
class LLMResponse:
    text: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    stop_reason: str | None = None
    raw_meta: dict = field(default_factory=dict)


class Provider(Protocol):
    name: str

    def complete(self, req: LLMRequest) -> LLMResponse: ...
