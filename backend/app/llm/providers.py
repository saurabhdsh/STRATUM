"""Provider adapters. Each implements Provider.complete(LLMRequest) -> LLMResponse with JSON-constrained output.

- anthropic: official Anthropic Python SDK, Messages API with `output_config.format` json_schema (structured outputs).
- openai / azure_openai / openai_compatible: Chat Completions REST contract with response_format json_schema.
- gemini: generateContent REST contract with JSON response mime type.
- bedrock: Anthropic SDK Bedrock (Mantle) client when AWS region/credentials are configured.
All adapters accept an injectable httpx client so contracts are testable without network access.
"""
from __future__ import annotations

import json
import os

import httpx

from app.core.config import get_settings
from app.llm.base import LLMRequest, LLMResponse, ProviderCallFailed, ProviderNotConfigured

# Default model routing (overridable via STRATUM_LLM_ECONOMICAL_MODEL / STRATUM_LLM_STRONG_MODEL).
# Only Anthropic defaults are shipped; other providers require explicit model configuration (no guessed model ids).
DEFAULT_MODELS = {"anthropic": {"economical": "claude-haiku-5-5", "strong": "claude-opus-5-5"}}

# USD per 1M tokens (input, output). Unknown models fall back to a conservative estimate flagged in usage records.
PRICING = {
    "claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00), "claude-haiku-5-5": (0.10, 0.50),
}
FALLBACK_PRICE = (5.00, 25.00)


def price(model: str) -> tuple[float, float, bool]:
    extra = os.environ.get("STRATUM_LLM_PRICING_JSON")
    table = dict(PRICING)
    if extra:
        try:
            table.update({k: tuple(v) for k, v in json.loads(extra).items()})
        except (ValueError, TypeError):
            pass
    if model in table:
        i, o = table[model]
        return i, o, True
    return FALLBACK_PRICE[0], FALLBACK_PRICE[1], False


def strict_schema(schema: dict) -> dict:
    """Make a JSON schema strict-mode compatible: closed objects, every property required (optionals are nullable)."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                node["additionalProperties"] = False
                if "properties" in node:
                    node["required"] = list(node["properties"].keys())
            for k in ("default", "title"):
                node.pop(k, None)
            for v in list(node.values()):
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    s = json.loads(json.dumps(schema))
    walk(s)
    return s


def _raise_http(e: httpx.HTTPStatusError, provider: str):
    code = e.response.status_code
    raise ProviderCallFailed(f"{provider} HTTP {code}", retryable=code in (408, 409, 429) or code >= 500)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str | None = None, http_client=None, client=None):  # http_client: httpx2.Client (SDK transport)
        import anthropic
        self._anthropic = anthropic
        if client is not None:
            self.client = client
        else:
            kw = {"timeout": get_settings().llm_timeout_seconds, "max_retries": 2}
            if http_client is not None:
                kw["http_client"] = http_client
            self.client = anthropic.Anthropic(api_key=api_key, **kw) if api_key else anthropic.Anthropic(**kw)

    def complete(self, req: LLMRequest) -> LLMResponse:
        a = self._anthropic
        output_config = {"format": {"type": "json_schema", "schema": strict_schema(req.json_schema)}}
        if req.effort:
            output_config["effort"] = req.effort
        kwargs = dict(model=req.model, max_tokens=req.max_tokens, system=req.system,
                      messages=[{"role": "user", "content": req.user}], output_config=output_config)
        try:
            if req.model in ("claude-opus-5-5", "claude-sonnet-5-5"):
                # server-side refusal fallback (routes by refusal category); see KNOWN_LIMITATIONS.md
                resp = self.client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
            else:
                resp = self.client.messages.create(**kwargs)
        except a.RateLimitError:
            raise ProviderCallFailed("anthropic rate limited", retryable=True)
        except a.APIStatusError as e:
            raise ProviderCallFailed(f"anthropic HTTP {e.status_code}", retryable=e.status_code >= 500)
        except a.APIConnectionError:
            raise ProviderCallFailed("anthropic connection error", retryable=True)
        if resp.stop_reason == "refusal":
            raise ProviderCallFailed("anthropic declined the request (refusal)", retryable=False)
        if resp.stop_reason == "max_tokens":
            raise ProviderCallFailed("anthropic output truncated at max_tokens", retryable=False)
        text = next((b.text for b in resp.content if b.type == "text"), "")
        return LLMResponse(text=text, model=resp.model, tokens_in=resp.usage.input_tokens, tokens_out=resp.usage.output_tokens,
                           stop_reason=resp.stop_reason)


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", http_client: httpx.Client | None = None,
                 json_schema_mode: bool = True):
        self.api_key, self.base_url = api_key, base_url.rstrip("/")
        self.http = http_client or httpx.Client(timeout=get_settings().llm_timeout_seconds)
        self.json_schema_mode = json_schema_mode

    def _url(self, req):
        return f"{self.base_url}/chat/completions"

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"}

    def _body(self, req: LLMRequest) -> dict:
        body = {"model": req.model, "max_completion_tokens": req.max_tokens,
                "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}]}
        if self.json_schema_mode:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": req.schema_name, "strict": True,
                                                                              "schema": strict_schema(req.json_schema)}}
        else:
            body["response_format"] = {"type": "json_object"}
        return body

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            r = self.http.post(self._url(req), headers=self._headers(), json=self._body(req))
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            _raise_http(e, self.name)
        except httpx.HTTPError as e:
            raise ProviderCallFailed(f"{self.name} transport error: {type(e).__name__}")
        d = r.json()
        choice = d["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ProviderCallFailed(f"{self.name} output truncated", retryable=False)
        msg = choice["message"]
        if msg.get("refusal"):
            raise ProviderCallFailed(f"{self.name} refusal", retryable=False)
        u = d.get("usage", {})
        return LLMResponse(text=msg.get("content") or "", model=d.get("model", req.model), tokens_in=u.get("prompt_tokens", 0),
                           tokens_out=u.get("completion_tokens", 0), stop_reason=choice.get("finish_reason"))


def is_azure_openai_url(url: str | None) -> bool:
    if not url:
        return False
    host = url.lower()
    return any(marker in host for marker in ("cognitiveservices.azure.com", "openai.azure.com", "services.ai.azure.com"))


def azure_uses_v1(endpoint: str) -> bool:
    return "/openai/v1" in endpoint.rstrip("/").lower()


class AzureOpenAIProvider(OpenAIProvider):
    name = "azure_openai"

    def __init__(self, api_key: str, endpoint: str, api_version: str = "2024-10-21", http_client: httpx.Client | None = None):
        super().__init__(api_key, endpoint, http_client, json_schema_mode=True)
        self.api_version = api_version

    def _url(self, req):  # model == deployment name on Azure
        if azure_uses_v1(self.base_url):
            base = self.base_url.rstrip("/")
            if not base.endswith("/openai/v1"):
                base = base[: base.lower().index("/openai/v1")] + "/openai/v1"
            return f"{base}/chat/completions"
        return f"{self.base_url}/openai/deployments/{req.model}/chat/completions?api-version={self.api_version}"

    def _headers(self):
        if azure_uses_v1(self.base_url):
            # SEAL's Cognitive Services v1 path accepts Bearer; api-key is kept for classic Azure clients.
            return {"Authorization": f"Bearer {self.api_key}", "api-key": self.api_key}
        return {"api-key": self.api_key}


class OpenAICompatibleProvider(OpenAIProvider):
    """Local/self-hosted OpenAI-compatible endpoints (vLLM, Ollama, LM Studio...). JSON-object mode by default.

    Azure Cognitive Services /openai/v1 (the SEAL VM path) uses JSON-schema mode and Bearer auth.
    """
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str | None = None, http_client: httpx.Client | None = None, json_schema_mode: bool | None = None):
        azure = is_azure_openai_url(base_url) or azure_uses_v1(base_url)
        super().__init__(api_key or "not-needed", base_url, http_client, json_schema_mode if json_schema_mode is not None else azure)

    def _headers(self):
        headers = super()._headers()
        if is_azure_openai_url(self.base_url) or azure_uses_v1(self.base_url):
            headers["api-key"] = self.api_key
        return headers


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, http_client: httpx.Client | None = None,
                 base_url: str = "https://generativelanguage.googleapis.com/v1beta"):
        self.api_key, self.base_url = api_key, base_url
        self.http = http_client or httpx.Client(timeout=get_settings().llm_timeout_seconds)

    def complete(self, req: LLMRequest) -> LLMResponse:
        body = {"systemInstruction": {"parts": [{"text": req.system}]},
                "contents": [{"role": "user", "parts": [{"text": req.user + "\n\nReturn JSON matching this schema:\n" + json.dumps(req.json_schema)}]}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": req.max_tokens}}
        try:
            r = self.http.post(f"{self.base_url}/models/{req.model}:generateContent", headers={"x-goog-api-key": self.api_key}, json=body)
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            _raise_http(e, self.name)
        except httpx.HTTPError as e:
            raise ProviderCallFailed(f"gemini transport error: {type(e).__name__}")
        d = r.json()
        cands = d.get("candidates") or []
        if not cands:
            raise ProviderCallFailed("gemini returned no candidates (possibly blocked)", retryable=False)
        text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
        u = d.get("usageMetadata", {})
        return LLMResponse(text=text, model=req.model, tokens_in=u.get("promptTokenCount", 0), tokens_out=u.get("candidatesTokenCount", 0),
                           stop_reason=cands[0].get("finishReason"))


class BedrockProvider(AnthropicProvider):
    """Claude on Amazon Bedrock via the Anthropic SDK's Bedrock (Mantle) client. Model ids take an 'anthropic.' prefix."""
    name = "bedrock"

    def __init__(self, region: str, client=None):
        import anthropic
        self._anthropic = anthropic
        if client is None:
            try:
                client = anthropic.AnthropicBedrockMantle(aws_region=region)
            except Exception as e:  # noqa: BLE001 - missing AWS deps/credentials
                raise ProviderNotConfigured(f"Bedrock client unavailable: {type(e).__name__}")
        self.client = client


def resolved_llm_provider() -> str | None:
    return get_settings().resolved_llm_provider()


def build_provider(name: str | None) -> object:
    s = get_settings()
    if not name:
        raise ProviderNotConfigured("No LLM provider configured (set STRATUM_LLM_DEFAULT_PROVIDER or OPENAI_BASE_URL)")
    if name == "anthropic":
        # SDK also resolves ANTHROPIC_AUTH_TOKEN / `ant auth login` profiles when no key is set.
        return AnthropicProvider(api_key=s.anthropic_api_key)
    if name == "openai":
        if not s.openai_api_key:
            raise ProviderNotConfigured("OPENAI_API_KEY is not set")
        return OpenAIProvider(s.openai_api_key)
    if name == "azure_openai":
        key = s.azure_openai_api_key or s.openai_api_key
        endpoint = s.azure_openai_endpoint or s.openai_compatible_base_url
        if not (key and endpoint):
            raise ProviderNotConfigured("AZURE_OPENAI_API_KEY / AZURE_OPENAI_ENDPOINT (or OPENAI_API_KEY / OPENAI_BASE_URL) are not set")
        return AzureOpenAIProvider(key, endpoint)
    if name == "gemini":
        if not s.gemini_api_key:
            raise ProviderNotConfigured("GEMINI_API_KEY is not set")
        return GeminiProvider(s.gemini_api_key)
    if name == "openai_compatible":
        base = s.openai_compatible_base_url or s.azure_openai_endpoint
        if not base:
            raise ProviderNotConfigured("STRATUM_OPENAI_COMPATIBLE_BASE_URL or OPENAI_BASE_URL is not set")
        key = s.openai_compatible_api_key or s.openai_api_key or s.azure_openai_api_key
        return OpenAICompatibleProvider(base, key)
    if name == "bedrock":
        region = os.environ.get("AWS_REGION")
        if not region:
            raise ProviderNotConfigured("AWS_REGION is not set for Bedrock")
        return BedrockProvider(region)
    raise ProviderNotConfigured(f"Unknown provider '{name}'")


def model_for(provider: str, tier: str) -> str:
    s = get_settings()
    explicit = s.llm_economical_model if tier == "economical" else s.llm_strong_model
    if explicit:
        return explicit
    if s.openai_model and provider in {"openai", "azure_openai", "openai_compatible"}:
        return s.openai_model
    default = DEFAULT_MODELS.get(provider, {}).get(tier)
    if not default:
        raise ProviderNotConfigured(f"No {tier} model configured for provider '{provider}' (set STRATUM_LLM_{tier.upper()}_MODEL or OPENAI_MODEL)")
    return default
