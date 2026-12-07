"""Retry-hardened, budget-bounded LLM provider clients (AWS Bedrock and Gemini)."""

from __future__ import annotations

import json
import os
import random
import re
import time
from typing import Any, Protocol, runtime_checkable

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ConfigDict


class LLMError(RuntimeError):
    """Base error for LLM invocation and parsing failures."""


class LLMParseError(LLMError):
    """Raised when model output cannot be parsed into valid JSON."""


class BudgetExceededError(LLMError):
    """Raised when a single run exceeds its configured call safety ceiling."""


class LLMResponse(BaseModel):
    """Normalized LLM text response paired with exact API token counts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    provider: str
    model_id: str


@runtime_checkable
class LLMClient(Protocol):
    """Minimal protocol implemented by live and mock LLM providers."""

    provider: str
    model_id: str

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Generate a completion and return exact token telemetry."""
        ...


_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from model text, stripping markdown code fences or stray prose."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise LLMParseError("Empty response text from model")

    fence_match = _CODE_FENCE_RE.search(cleaned)
    candidate = fence_match.group(1).strip() if fence_match else cleaned

    brace_idx = candidate.find("{")
    if brace_idx == -1:
        raise LLMParseError(f"No JSON object start found in response: {cleaned[:160]}")

    decoder = json.JSONDecoder()
    try:
        parsed, _ = decoder.raw_decode(candidate, brace_idx)
    except json.JSONDecodeError as exc:
        raise LLMParseError(f"Malformed JSON object in model response: {exc}") from exc

    if not isinstance(parsed, dict):
        raise LLMParseError(f"Expected JSON object, got {type(parsed).__name__}")
    return parsed


_RETRYABLE_BEDROCK_CODES: frozenset[str] = frozenset(
    {
        "ThrottlingException",
        "ServiceUnavailableException",
        "ModelTimeoutException",
        "InternalServerException",
        "ProvisionedThroughputExceededException",
    }
)


class BedrockClient:
    """AWS Bedrock Converse API client with bounded retries and hard call budget."""

    def __init__(
        self,
        *,
        model_id: str | None = None,
        region: str | None = None,
        max_retries: int = 3,
        max_calls_budget: int = 60,
        timeout_seconds: int = 30,
    ) -> None:
        self.provider = "bedrock"
        self.model_id = model_id or os.getenv("BEDROCK_MODEL_ID") or "us.amazon.nova-micro-v1:0"
        self.region = region or os.getenv("AWS_REGION") or "us-east-1"
        self.max_retries = max_retries
        self.max_calls_budget = max_calls_budget
        self.calls_made = 0
        self._client = boto3.client(
            "bedrock-runtime",
            region_name=self.region,
            config=BotoConfig(
                connect_timeout=10,
                read_timeout=timeout_seconds,
                retries={"max_attempts": 1, "mode": "standard"},
            ),
        )

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if self.calls_made >= self.max_calls_budget:
            raise BudgetExceededError(
                f"Bedrock call safety budget reached ({self.max_calls_budget} calls)"
            )

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.calls_made += 1
            t0 = time.perf_counter()
            try:
                resp = self._client.converse(
                    modelId=self.model_id,
                    system=[{"text": system_prompt}],
                    messages=[{"role": "user", "content": [{"text": user_prompt}]}],
                    inferenceConfig={"maxTokens": max_tokens, "temperature": temperature},
                )
            except ClientError as exc:
                last_err = exc
                code = exc.response.get("Error", {}).get("Code", "")
                if code in _RETRYABLE_BEDROCK_CODES and attempt < self.max_retries:
                    delay = (0.6 * (2**attempt)) + random.uniform(0.0, 0.25)
                    time.sleep(delay)
                    continue
                raise LLMError(f"Bedrock ClientError ({code}): {exc}") from exc
            except BotoCoreError as exc:
                last_err = exc
                if attempt < self.max_retries:
                    delay = (0.6 * (2**attempt)) + random.uniform(0.0, 0.25)
                    time.sleep(delay)
                    continue
                raise LLMError(f"Bedrock BotoCoreError: {exc}") from exc

            latency_ms = (time.perf_counter() - t0) * 1000.0
            stop_reason = resp.get("stopReason", "")
            if stop_reason == "max_tokens":
                raise LLMError(
                    f"Bedrock response truncated at maxTokens={max_tokens}; raise budget or shrink batch"
                )
            blocks = resp.get("output", {}).get("message", {}).get("content", [])
            text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict)).strip()
            if not text:
                raise LLMError(f"Bedrock returned empty content (stopReason={stop_reason})")
            usage = resp.get("usage", {})
            return LLMResponse(
                text=text,
                input_tokens=int(usage.get("inputTokens", 0)),
                output_tokens=int(usage.get("outputTokens", 0)),
                latency_ms=round(latency_ms, 2),
                provider=self.provider,
                model_id=self.model_id,
            )

        raise LLMError(f"Bedrock failed after retries: {last_err}")


class GeminiClient:
    """Portable Google Gemini API client using GEMINI_API_KEY."""

    def __init__(
        self,
        *,
        model_id: str | None = None,
        api_key: str | None = None,
        max_retries: int = 3,
        max_calls_budget: int = 60,
    ) -> None:
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise LLMError("GEMINI_API_KEY is required when using provider='gemini'")
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMError(
                "google-genai is not installed. Run: pip install -e '.[gemini]'"
            ) from exc

        self.provider = "gemini"
        self.model_id = model_id or os.getenv("GEMINI_MODEL_ID") or "gemini-2.5-flash"
        self.max_retries = max_retries
        self.max_calls_budget = max_calls_budget
        self.calls_made = 0
        self._genai_types = types
        self._client = genai.Client(api_key=key)

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if self.calls_made >= self.max_calls_budget:
            raise BudgetExceededError(
                f"Gemini call safety budget reached ({self.max_calls_budget} calls)"
            )

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.calls_made += 1
            t0 = time.perf_counter()
            try:
                cfg = self._genai_types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    response_mime_type="application/json",
                )
                resp = self._client.models.generate_content(
                    model=self.model_id,
                    contents=user_prompt,
                    config=cfg,
                )
            except Exception as exc:
                last_err = exc
                msg = str(exc)
                transient = any(
                    tok in msg for tok in ("429", "503", "RESOURCE_EXHAUSTED", "timeout")
                )
                if transient and attempt < self.max_retries:
                    delay = (1.0 * (2**attempt)) + random.uniform(0.0, 0.4)
                    time.sleep(delay)
                    continue
                raise LLMError(f"Gemini error: {exc}") from exc

            latency_ms = (time.perf_counter() - t0) * 1000.0
            text = (getattr(resp, "text", None) or "").strip()
            if not text:
                raise LLMError("Gemini returned empty response text")
            um = getattr(resp, "usage_metadata", None)
            in_tok = int(getattr(um, "prompt_token_count", 0) or 0)
            out_tok = int(getattr(um, "candidates_token_count", 0) or 0)
            return LLMResponse(
                text=text,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=round(latency_ms, 2),
                provider=self.provider,
                model_id=self.model_id,
            )

        raise LLMError(f"Gemini failed after retries: {last_err}")


def create_llm_client(
    provider: str = "bedrock",
    *,
    model_id: str | None = None,
    max_calls_budget: int = 60,
) -> LLMClient:
    """Instantiate configured provider client."""
    normalized = provider.strip().lower()
    if normalized == "bedrock":
        return BedrockClient(model_id=model_id, max_calls_budget=max_calls_budget)
    if normalized == "gemini":
        return GeminiClient(model_id=model_id, max_calls_budget=max_calls_budget)
    raise ValueError(f"Unsupported provider '{provider}'; expected 'bedrock' or 'gemini'")
