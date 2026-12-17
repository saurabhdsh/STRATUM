"""Agent contracts. Every agent declares typed input/output schemas, a version, whether it needs an LLM, execution
limits and validation. Agents return proposed structured output; domain services enforce invariants before persistence."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.llm.gateway import Gateway
from app.services.authz import AccountGrant


class AgentSkipped(Exception):
    """Raised when an agent cannot run honestly (e.g. no LLM provider, no sources). The step is recorded as 'skipped'."""


class AgentInput(BaseModel):
    model_config = ConfigDict(extra="allow")
    business_unit_id: str | None = None
    practice_id: str | None = None
    hypothesis_id: str | None = None
    urls: list[str] = []
    query: str | None = None
    top_n: int = 10


@dataclass
class AgentContext:
    db: Session
    account_id: str
    run_id: str
    step_id: str
    grant: AccountGrant
    gateway: Gateway
    params: AgentInput
    upstream: dict[str, dict]
    trace_fn: Callable[[str, dict], None]
    cancelled: Callable[[], bool]

    def trace(self, event: str, **data):
        self.trace_fn(event, data)


@dataclass
class AgentSpec:
    name: str
    version: str
    description: str
    output_model: type[BaseModel]
    fn: Callable[[AgentContext], BaseModel]
    uses_llm: bool = False
    deterministic: bool = True
    max_attempts: int = 2
    timeout_seconds: int = 300
    tools: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": self.version, "description": self.description, "uses_llm": self.uses_llm,
                "deterministic": self.deterministic, "max_attempts": self.max_attempts, "timeout_seconds": self.timeout_seconds,
                "tools": self.tools, "input_schema": AgentInput.model_json_schema(), "output_schema": self.output_model.model_json_schema()}


REGISTRY: dict[str, AgentSpec] = {}


def agent(name: str, version: str, description: str, output_model: type[BaseModel], **kw):
    def deco(fn):
        REGISTRY[name] = AgentSpec(name=name, version=version, description=description, output_model=output_model, fn=fn, **kw)
        return fn
    return deco
