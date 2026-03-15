"""
core/litellm_client.py — LiteLLM integration for NexusFlow

Single source of truth for all LiteLLM configuration.
Provides a thin wrapper over litellm.acompletion() so the rest of
NexusFlow never imports litellm directly — upgrading or swapping is a
1-file change.

NexusFlow config is still authoritative:
  • api_config.json → resolve_provider() → (base_url, api_key)
  • These are forwarded as api_base/api_key kwargs, overriding LiteLLM's
    default endpoint for every model, including native providers (Claude,
    Gemini).  This means a user's proxy or custom endpoint is always
    honoured.

LiteLLM adds:
  • Unified exception surface (wraps all provider HTTP errors)
  • Automatic drop of unsupported parameters (drop_params=True)
  • Token usage & cost tracking (logged to stdout in dev, Langfuse later)
  • No manual client lifecycle — no open/close dance
"""

from __future__ import annotations

import logging
import os

import litellm
from litellm import ModelResponse

logger = logging.getLogger("nexusflow.litellm")

# ── Global LiteLLM settings (applied once at import time) ─────────────────────

# Disable LiteLLM's own telemetry — NexusFlow does not send usage data.
litellm.telemetry = False

# Disable remote model cost map fetch — avoids GitHub timeout warnings in
# environments where raw.githubusercontent.com is slow or blocked (e.g. CN).
# LiteLLM falls back to its bundled local copy automatically; this just
# skips the network attempt entirely so no WARNING is logged.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

# Automatically drop parameters that a specific model doesn't support
# (e.g. temperature for o1/o3, response_format for deepseek-reasoner).
# Belt-and-suspenders alongside NexusFlow's _is_thinking_model() checks.
litellm.drop_params = True

# Suppress LiteLLM's per-request SUCCESS/FAILURE logs — they are noisy.
# NexusFlow's own logger captures what matters.
os.environ.setdefault("LITELLM_LOG", "ERROR")

# ── Optional callbacks (uncomment to enable) ──────────────────────────────────
# litellm.success_callback = ["langfuse"]   # add Langfuse tracing
# litellm.failure_callback = ["langfuse"]


# ── Public API ────────────────────────────────────────────────────────────────

def _to_litellm_model(model: str, api_base: str = "") -> str:
    """
    Normalise a NexusFlow model name to the litellm routing format.

    LiteLLM requires a provider prefix (e.g. ``openai/``, ``anthropic/``,
    ``deepseek/``) to know which wire format to use.  NexusFlow stores bare
    model names like ``deepseek-chat`` or ``gpt-4o``, so we add the prefix
    here rather than burdening every caller.

    Rules (first match wins):
      1. Already prefixed (contains ``/``) → pass through unchanged.
      2. Claude model name → ``anthropic/<model>``  (Anthropic Messages API)
      3. Gemini model name → ``gemini/<model>``      (Google Gen AI API)
      4. DeepSeek model name + their official api_base → ``deepseek/<model>``
      5. api_base is set (custom / proxy endpoint) → ``openai/<model>``
         Forces OpenAI-compatible routing through the custom endpoint.
      6. Fallback: return bare model name (litellm auto-detect — may fail
         for unknown models, but we've handled the common cases above).
    """
    # 1. Already prefixed
    if "/" in model:
        return model

    ml = model.lower()

    # 2. Anthropic
    if "claude" in ml:
        return f"anthropic/{model}"

    # 3. Google Gemini
    if "gemini" in ml:
        return f"gemini/{model}"

    # 4. DeepSeek via their native endpoint
    if "deepseek" in ml and "deepseek.com" in (api_base or "").lower():
        return f"deepseek/{model}"

    # 5. Any custom / proxy api_base → OpenAI-compatible routing
    if api_base:
        return f"openai/{model}"

    # 6. Bare fallback (litellm may auto-detect well-known models like gpt-4o)
    return model

async def acompletion(
    *,
    model: str,
    messages: list[dict],
    api_base: str,
    api_key: str,
    max_tokens: int = 4096,
    timeout: float = 120.0,
    temperature: float | None = None,
    response_format: dict | None = None,
    **extra,
) -> ModelResponse:
    """
    Async LLM completion via LiteLLM.

    All parameters mirror openai.AsyncOpenAI usage so callers need no
    LiteLLM-specific knowledge.  api_base and api_key always override
    LiteLLM's default routing — NexusFlow's api_config.json stays the
    single source of truth for credentials and endpoints.

    LiteLLM translates the request to the correct wire format for each
    provider (OpenAI chat, Anthropic Messages API, Gemini, etc.) and
    normalises the response to a unified ModelResponse.
    """
    kwargs: dict = dict(
        model=_to_litellm_model(model, api_base),
        messages=messages,
        max_tokens=max_tokens,
        api_base=api_base,
        api_key=api_key or "sk-placeholder",
        timeout=timeout,
        **extra,
    )
    if temperature is not None:
        kwargs["temperature"] = temperature
    if response_format is not None:
        kwargs["response_format"] = response_format

    try:
        response: ModelResponse = await litellm.acompletion(**kwargs)
        _log_usage(model, response)
        return response
    except Exception:
        # Re-raise as-is; caller handles litellm.exceptions.* which
        # inherits from openai.* so existing except clauses still work.
        raise


# ── Internal helpers ──────────────────────────────────────────────────────────

def _log_usage(model: str, response: ModelResponse) -> None:
    """Log token counts at DEBUG level — useful during development."""
    try:
        usage = response.usage
        if usage:
            logger.debug(
                "LiteLLM %-40s  in=%d out=%d total=%d",
                model,
                getattr(usage, "prompt_tokens", 0),
                getattr(usage, "completion_tokens", 0),
                getattr(usage, "total_tokens", 0),
            )
    except Exception:
        pass
