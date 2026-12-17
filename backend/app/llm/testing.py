"""TEST-ONLY scripted provider. Responses are fixtures, never presented as real model output
(the gateway refuses to install it outside STRATUM_ENVIRONMENT=test)."""
from __future__ import annotations

import json
from collections.abc import Callable

from app.llm.base import LLMRequest, LLMResponse, ProviderCallFailed


class ScriptedProvider:
    name = "scripted-test"
    is_test = True

    def __init__(self, responder: Callable[[LLMRequest], dict | str | Exception]):
        self.responder = responder
        self.requests: list[LLMRequest] = []

    def model_for(self, tier: str) -> str:
        return f"scripted-{tier}"

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        out = self.responder(req)
        if isinstance(out, Exception):
            raise out
        if out is None:
            raise ProviderCallFailed("scripted failure", retryable=False)
        text = out if isinstance(out, str) else json.dumps(out)
        return LLMResponse(text=text, model=req.model, tokens_in=len(req.user) // 4, tokens_out=len(text) // 4, stop_reason="end_turn")
