"""
config/provider.py — Model factory and API provider resolution.

Single source of truth for:
  • Reading api_config.json
  • Resolving which provider handles a given model name (6-level cascade)
  • Building pydantic_ai model instances (Anthropic / Google / OpenAI-compatible)

Nothing here depends on any mode-specific config — it is pure infrastructure.
"""

from __future__ import annotations

import json
import os
import warnings
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic_ai import Agent, ModelSettings, ModelProfile
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIJsonSchemaTransformer, OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.profiles.deepseek import deepseek_model_profile
from pydantic_ai.messages import ModelResponse, ToolCallPart
# AnthropicModel, AnthropicProvider, GoogleModel, GoogleProvider are imported lazily
# inside create_model() to avoid crashing if those SDK packages are not installed.
import json_repair
import json as _json_stdlib

load_dotenv(encoding="utf-8")

# ── Project root ──────────────────────────────────────────────────────────────
# config/provider.py lives in <root>/config/, so parent.parent = root
_ROOT = Path(__file__).resolve().parent.parent
_API_CONFIG_PATH = _ROOT / "api_config.json"


# ── Helpers: JSON-repair OpenAI model ────────────────────────────────────────

class JsonRepairOpenAIChatModel(OpenAIChatModel):
    """OpenAIChatModel that auto-repairs truncated JSON tool-call args."""

    async def request(self, *args, **kwargs) -> ModelResponse:
        response = await super().request(*args, **kwargs)
        return self._repair_tool_calls_json(response)

    def _truncate_long_content(self, json_str: str, max_len: int = 8000) -> str:
        try:
            data = json_repair.loads(json_str)
            if isinstance(data, dict) and "content" in data:
                c = data["content"]
                if isinstance(c, str) and len(c) > max_len:
                    data["content"] = (
                        c[:max_len]
                        + f"\n\n... [内容被截断，原长度: {len(c)} 字符] ..."
                    )
            return _json_stdlib.dumps(data)
        except Exception:
            return json_str

    def _repair_truncated_json(self, json_str: str, tool_name: str) -> str:
        if not json_str or not isinstance(json_str, str):
            return json_str
        try:
            return _json_stdlib.dumps(json_repair.loads(json_str))
        except Exception:
            pass
        json_str = json_str.strip()
        if tool_name == "write_file":
            try:
                import re
                m = re.search(r'"name"\s*:\s*"([^"]*)"', json_str)
                if m:
                    return _json_stdlib.dumps({
                        "name": m.group(1),
                        "content": "[ERROR: Content truncated — use append_to_file() for large content.]",
                    })
            except Exception:
                pass
        try:
            ob = json_str.count("{") - json_str.count("}")
            oq = json_str.count("[") - json_str.count("]")
            in_str = esc = False
            for ch in json_str:
                if esc:
                    esc = False; continue
                if ch == "\\": esc = True; continue
                if ch == '"': in_str = not in_str
            if in_str:
                json_str += '"'
            json_str += "]" * oq + "}" * ob
            return _json_stdlib.dumps(json_repair.loads(json_str))
        except Exception:
            return json_str

    def _repair_tool_calls_json(self, response: ModelResponse) -> ModelResponse:
        parts = []
        for part in response.parts:
            if isinstance(part, ToolCallPart):
                try:
                    args = part.args
                    if isinstance(args, str):
                        args = self._repair_truncated_json(args, part.tool_name)
                        if part.tool_name == "write_file":
                            args = self._truncate_long_content(args)
                    elif isinstance(args, dict):
                        args = _json_stdlib.dumps(args)
                    part = ToolCallPart(
                        tool_name=part.tool_name, args=args,
                        tool_call_id=part.tool_call_id, id=part.id,
                        provider_details=part.provider_details,
                    )
                except Exception:
                    pass
            parts.append(part)
        return ModelResponse(
            parts=parts, usage=response.usage, model_name=response.model_name,
            timestamp=response.timestamp, provider_name=response.provider_name,
            provider_details=response.provider_details,
            provider_response_id=response.provider_response_id,
            finish_reason=response.finish_reason, run_id=response.run_id,
            metadata=response.metadata,
        )


class ThinkingProvider(OpenAIProvider):
    """OpenAIProvider variant that exposes deepseek reasoning_content field."""

    def model_profile(self, model_name: str) -> ModelProfile | None:
        profile = deepseek_model_profile(model_name)
        return OpenAIModelProfile(
            json_schema_transformer=OpenAIJsonSchemaTransformer,
            supports_json_object_output=True,
            openai_chat_thinking_field="reasoning_content",
            openai_chat_send_back_thinking_parts="field",
        ).update(profile)


class KimiThinkingProvider(OpenAIProvider):
    """OpenAIProvider for Kimi / Moonshot models that return reasoning_content.

    Unlike ThinkingProvider (which applies deepseek_model_profile), this class
    uses a plain OpenAIModelProfile so Kimi-specific endpoints are not polluted
    with DeepSeek profile quirks.  The critical flags are identical:
      • openai_chat_thinking_field       — where to read/write thinking text
      • openai_chat_send_back_thinking_parts — send it back as a field, not text
    Without these, pydantic-ai omits reasoning_content when replaying history,
    causing Kimi's 400 "thinking is enabled but reasoning_content is missing".
    """

    def model_profile(self, model_name: str) -> ModelProfile | None:
        return OpenAIModelProfile(
            json_schema_transformer=OpenAIJsonSchemaTransformer,
            supports_json_object_output=True,
            openai_chat_thinking_field="reasoning_content",
            openai_chat_send_back_thinking_parts="field",
        )


# ── API config I/O ────────────────────────────────────────────────────────────


# ── Per-provider env var names (loaded from .env or shell environment) ────────
# If api_config.json has empty keys but env vars are set, they are merged
# IN MEMORY ONLY — env vars are never written back to api_config.json.
_PROVIDER_ENV_KEYS: dict[str, list[str]] = {
    "openai":    ["OPENAI_API_KEY"],
    "anthropic": ["ANTHROPIC_API_KEY"],
    "deepseek":  ["DEEPSEEK_API_KEY"],
    "moonshot":  ["MOONSHOT_API_KEY",  "KIMI_API_KEY"],
    "glm":       ["GLM_API_KEY", "ZAI_API_KEY", "ZHIPU_API_KEY", "BIGMODEL_API_KEY"],  # Z.ai (formerly Zhipu)
    "google":    ["GOOGLE_API_KEY",    "GEMINI_API_KEY"],
    "proxy":     ["PROXY_API_KEY",     "API_KEY"],
}
_PROVIDER_ENV_URLS: dict[str, str] = {
    "openai":    "OPENAI_BASE_URL",
    "anthropic": "ANTHROPIC_BASE_URL",
    "deepseek":  "DEEPSEEK_BASE_URL",
    "moonshot":  "MOONSHOT_BASE_URL",
    "glm":       "GLM_BASE_URL",
    "google":    "GOOGLE_BASE_URL",
    "proxy":     "PROXY_BASE_URL",
}
# Primary backup lives in the USER'S HOME DIRECTORY — outside the project folder
# so it SURVIVES zip re-extractions / git pulls that would overwrite the project copy.
# Secondary fallback: legacy .bak inside the project root (kept for backwards compat).
_BACKUP_DIR   = Path.home() / ".nexusflow"
_BACKUP_PATH  = _BACKUP_DIR / "api_config.json.bak"
_BACKUP_PATH_LEGACY = _ROOT / "api_config.json.bak"   # secondary fallback


def _merge_env_into_cfg(cfg: dict) -> dict:
    """
    Merge provider-specific env vars into the config dict (in-memory only).
    If a provider has an empty api_key in the file but an env var is set,
    the env var value is used for this session without touching the file.
    Also merges BASE_URL env vars.
    """
    import copy
    cfg = copy.deepcopy(cfg)
    providers = cfg.setdefault("providers", {})
    for pname, env_keys in _PROVIDER_ENV_KEYS.items():
        prov = providers.get(pname, {})
        if not prov.get("api_key"):
            for ek in env_keys:
                val = os.environ.get(ek, "")
                if val:
                    providers.setdefault(pname, {})["api_key"] = val
                    break
        url_env = _PROVIDER_ENV_URLS.get(pname, "")
        if url_env and not prov.get("base_url"):
            val = os.environ.get(url_env, "")
            if val:
                providers.setdefault(pname, {})["base_url"] = val
    return cfg


def load_api_config() -> dict:
    """
    Read api_config.json and merge env vars (in-memory only).

    Recovery logic:
      1. If api_config.json exists and has at least one api_key set → use it.
      2. If api_config.json exists but all keys are empty:
         a. Check if api_config.json.bak exists and has keys → restore backup.
         b. Otherwise merge from env vars.
      3. If api_config.json is missing → try .bak, then return empty dict.
    After loading, always merge env vars into the returned config.
    """
    cfg = {}
    if _API_CONFIG_PATH.exists():
        try:
            cfg = json.loads(_API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}

    # Check if any key is set in the loaded config
    providers = cfg.get("providers", {})
    has_key = any(p.get("api_key") for p in providers.values())

    if not has_key:
        # Try to restore from backup — check ~/.nexusflow/ FIRST (survives zip updates),
        # then fall back to legacy project-level .bak for backwards compatibility.
        for bak_path in [_BACKUP_PATH, _BACKUP_PATH_LEGACY]:
            if not bak_path.exists():
                continue
            try:
                bak = json.loads(bak_path.read_text(encoding="utf-8"))
                bak_providers = bak.get("providers", {})
                bak_has_key = any(p.get("api_key") for p in bak_providers.values())
                if bak_has_key:
                    warnings.warn(
                        f"[NexusFlow] Loaded saved API keys from backup ({bak_path}).\n"
                        "  If you see 401 errors, your saved key may be expired — "
                        "update it in Settings → API Providers.",
                        stacklevel=2,
                    )
                    cfg = bak
                    # Write the restored config back to the main file
                    _API_CONFIG_PATH.write_text(
                        json.dumps(cfg, indent=2, ensure_ascii=False),
                        encoding="utf-8"
                    )
                    break   # ← stop after first successful restore
            except Exception:
                continue

    # Always overlay env vars (in-memory, no file write)
    cfg = _merge_env_into_cfg(cfg)

    # Defensive: strip any accidental whitespace from stored keys/URLs so that
    # a pasted key with a trailing newline/space never causes a silent 401.
    for p in cfg.get("providers", {}).values():
        if p.get("api_key"):
            p["api_key"] = p["api_key"].strip()
        if p.get("base_url"):
            p["base_url"] = p["base_url"].strip().rstrip("/")
    return cfg


def save_api_config(cfg: dict) -> None:
    """
    Write api_config.json.
    If the new config has at least one api_key, also write a .bak to
    ~/.nexusflow/ (primary) AND the project directory (secondary legacy).
    The ~/.nexusflow/ copy SURVIVES zip re-extractions and git pulls.
    """
    data = json.dumps(cfg, indent=2, ensure_ascii=False)
    _API_CONFIG_PATH.write_text(data, encoding="utf-8")
    # Update backup whenever we have at least one real key
    providers = cfg.get("providers", {})
    if any(p.get("api_key") for p in providers.values()):
        # Primary: user home dir — persists across project updates
        try:
            _BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            _BACKUP_PATH.write_text(data, encoding="utf-8")
        except Exception:
            pass
        # Secondary: keep project-level .bak for legacy tooling
        try:
            _BACKUP_PATH_LEGACY.write_text(data, encoding="utf-8")
        except Exception:
            pass


# ── Provider resolution (6-level cascade) ────────────────────────────────────

def resolve_provider(model_name: str, cfg: Optional[dict] = None) -> tuple[str, str, dict]:
    """
    Return (base_url, api_key, model_settings) for model_name.

    Resolution order:
      1. Exact match in model_routing → named provider entry
      2. Provider-name substring in model_name
      3. Only one active provider → use it
      4. Multiple active: host-in-model-name heuristic
      5. First active provider (last resort)
      6. Pure .env fallback
    """
    if cfg is None:
        cfg = load_api_config()

    providers = cfg.get("providers", {})
    routing   = cfg.get("model_routing", {})
    env_key   = os.environ.get("API_KEY", "")
    env_url   = os.environ.get("BASE_URL", "https://api.openai.com/v1")

    def _use(p: dict):
        return (
            (p.get("base_url") or env_url).strip().rstrip("/"),
            (p.get("api_key")  or env_key).strip(),
            dict(p.get("model_settings") or {}),
        )

    # 1. Explicit routing — only commit when the provider has an api_key set.
    # If the routed provider has no key we MUST NOT blindly return here, because
    # _use() would mix the routed base_url with an unrelated env_key (e.g. a proxy
    # key sent to the official DeepSeek endpoint), producing silent 401 errors.
    pname = routing.get(model_name)
    if not pname:
        # Also check if model name contains a known provider name
        for n in providers:
            if n.lower() in model_name.lower():
                pname = n
                break
    if pname and pname in providers:
        routed = providers[pname]
        if routed.get("api_key"):
            # Provider has its own key — use it directly.
            return _use(routed)
        elif env_key:
            # No provider key but .env has one.  Honour the routed base_url.
            warnings.warn(
                f"[NexusFlow] Provider '{pname}' has no api_key in api_config.json; "
                f"falling back to API_KEY from .env for model '{model_name}'. "
                "Set the api_key in Settings -> API Providers to silence this warning.",
                stacklevel=3,
            )
            return (
                (routed.get("base_url") or env_url).strip().rstrip("/"),
                env_key.strip(),
                dict(routed.get("model_settings") or {}),
            )
        # Routed provider has no key and no env key.
        # Return the correct base_url with empty key so assert_provider_ready
        # can show a meaningful error (rather than falling through to OpenAI URL).
        return (
            (routed.get("base_url") or env_url).strip().rstrip("/"),
            "",
            dict(routed.get("model_settings") or {}),
        )

    # 2. Provider name substring
    ml = model_name.lower()
    active = [(n, p) for n, p in providers.items() if p.get("api_key")]
    for n, p in active:
        if n.lower() in ml:
            return _use(p)

    # 3. Single active provider
    if len(active) == 1:
        return _use(active[0][1])

    # 4. Host heuristic
    for _, p in active:
        base = p.get("base_url", "")
        try:
            host = base.split("//")[-1].split("/")[0]
            for part in host.split("."):
                if len(part) > 3 and part.lower() in ml:
                    return _use(p)
        except Exception:
            pass

    # 5. First active
    if active:
        return _use(active[0][1])

    # 6. .env fallback
    return env_url.strip().rstrip("/"), env_key.strip(), {}



# ── Provider health validator ──────────────────────────────────────────────────

# Known correct base URLs — used to detect common misconfigurations
_KNOWN_BASE_URLS: dict[str, str] = {
    "openai":    "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "deepseek":  "https://api.deepseek.com/v1",
    "moonshot":  "https://api.moonshot.cn/v1",
    "glm":       "https://open.bigmodel.cn/api/paas/v4",
    "google":    "https://generativelanguage.googleapis.com",
}

def validate_provider_config(cfg: Optional[dict] = None) -> list[str]:
    """
    Check all providers for common misconfigurations.
    Returns a list of warning strings (empty = all OK).

    Checks performed:
      - Provider has api_key set
      - DeepSeek / Moonshot base_url is not the OpenAI endpoint
      - base_url ends with /v1 (common mistake: missing /v1)
      - No leading/trailing whitespace in api_key or base_url
    """
    if cfg is None:
        cfg = load_api_config()
    issues = []
    providers = cfg.get("providers", {})

    for name, p in providers.items():
        key = p.get("api_key", "")
        url = p.get("base_url", "")

        # Whitespace in key or url
        if key and key != key.strip():
            issues.append(
                f"[{name}] api_key has leading/trailing whitespace — "
                "this will cause 401. Strip it in Settings."
            )
        if url and url != url.strip():
            issues.append(
                f"[{name}] base_url has leading/trailing whitespace — strip it."
            )

        key = key.strip(); url = url.strip()

        # Empty key = unconfigured provider — silently skipped at startup.
        # assert_provider_ready() gives a clear error when the provider is actually used.

        # DeepSeek-specific: wrong endpoint
        if name == "deepseek" and url and "openai.com" in url:
            issues.append(
                f"[deepseek] base_url points to OpenAI ({url}), not DeepSeek. "
                "Correct URL: https://api.deepseek.com/v1"
            )

        # GLM-specific: official endpoint uses /api/paas/v4 (no /v1 suffix)
        if name == "glm" and url and "openai.com" in url:
            issues.append(
                f"[glm] base_url points to OpenAI ({url}). "
                "Correct URL: https://open.bigmodel.cn/api/paas/v4"
            )

        # base_url should end in /v1 for OpenAI-compatible providers
        # GLM is an exception — its path is /api/paas/v4
        openai_compat = name not in ("anthropic", "google", "glm")
        if openai_compat and url and not url.endswith("/v1") and not url.endswith("/v1/"):
            issues.append(
                f"[{name}] base_url '{url}' does not end with /v1 — "
                "most OpenAI-compatible APIs require the /v1 suffix."
            )

    return issues


def get_default_model(preferred: str = "", cfg: Optional[dict] = None) -> str:
    """
    Return the best available model name for use as a default.

    Resolution order:
      1. preferred — if it's in model_routing AND its provider has an api_key → use it
      2. Any model in model_routing whose provider has an api_key (first found)
      3. preferred as-is (may fail at runtime, but gives a clear error message)
      4. "" — caller must handle

    This prevents mode configs from hard-coding model names that may not be
    in the user's routing table, causing silent 'No API key' failures.
    """
    if cfg is None:
        cfg = load_api_config()
    providers = cfg.get("providers", {})
    routing   = cfg.get("model_routing", {})
    active    = {n for n, p in providers.items() if p.get("api_key")}

    # 1. preferred is already valid
    if preferred and routing.get(preferred) in active:
        return preferred

    # 2. first routed model whose provider is active
    for model, pname in routing.items():
        if pname in active:
            return model

    # 3. fallback to preferred (will fail loudly at runtime with a clear error)
    return preferred or ""



def assert_provider_ready(model_name: str, cfg: Optional[dict] = None) -> None:
    """
    Raise a RuntimeError with a clear human-readable message if the provider
    for model_name is not properly configured.  Called by create_model() before
    making any API request so the user sees a helpful error rather than a raw 401.
    """
    # Test/mock models never need an API key
    if model_name in ("test", "mock", "testmodel"):
        return
    if cfg is None:
        cfg = load_api_config()
    url, key, _ = resolve_provider(model_name, cfg)
    if not key or not key.strip():
        # Determine which provider should serve this model
        providers = cfg.get("providers", {})
        routing   = cfg.get("model_routing", {})
        pname = routing.get(model_name, "")
        if not pname:
            for n in providers:
                if n.lower() in model_name.lower():
                    pname = n; break
        pname = pname or "unknown"
        raise RuntimeError(
            f"No API key configured for model '{model_name}' "
            f"(provider: '{pname}', endpoint: {url}). "
            f"Go to Settings -> API Providers and enter the key for '{pname}', "
            f"OR set the environment variable: "
            + ("DEEPSEEK_API_KEY" if "deepseek" in pname else
               "OPENAI_API_KEY"   if "openai"   in pname else
               f"{pname.upper()}_API_KEY")
        )


# ── Model factory ─────────────────────────────────────────────────────────────

def create_model(model_name: str, parameter: dict):
    """
    Build and return a pydantic_ai model instance for model_name.

    Priority (highest → lowest):
      1. caller-supplied parameter
      2. provider model_settings from api_config.json
    """
    # ── Test model shortcut (no network needed) ───────────────────────────────
    if model_name in ("test", "mock", "testmodel"):
        try:
            from pydantic_ai.models.test import TestModel
            return TestModel(custom_output_text="SUCCESS: mock task completed.", call_tools=[])
        except ImportError:
            pass  # fall through to normal path

    cfg = load_api_config()
    base_url, api_key, provider_settings = resolve_provider(model_name, cfg)
    merged = {**provider_settings, **parameter}

    # Guard: clear error before sending empty key (avoids raw 401)
    assert_provider_ready(model_name, cfg)

    # Anthropic (lazy import — anthropic SDK may not be installed)
    if "claude" in model_name:
        try:
            from pydantic_ai.models.anthropic import AnthropicModel
            from pydantic_ai.providers.anthropic import AnthropicProvider
        except ImportError as e:
            # Anthropic SDK not installed or incompatible — fall back to OpenAI-compat
            warnings.warn(
                f"[NexusFlow] Cannot load AnthropicModel ({e}). "
                "Falling back to OpenAI-compatible endpoint. "
                "Run: pip install anthropic>=0.52.0",
                stacklevel=2,
            )
        else:
            provider = AnthropicProvider(base_url=base_url, api_key=api_key)
            return AnthropicModel(model_name, provider=provider,
                                  settings=ModelSettings(**merged))

    # Google (lazy import — google SDK may not be installed)
    if "gemini" in model_name:
        try:
            from pydantic_ai.models.google import GoogleModel
            from pydantic_ai.providers.google import GoogleProvider
        except ImportError as e:
            warnings.warn(
                f"[NexusFlow] Cannot load GoogleModel ({e}). "
                "Falling back to OpenAI-compatible endpoint. "
                "Run: pip install google-generativeai",
                stacklevel=2,
            )
        else:
            provider = GoogleProvider(base_url=base_url, api_key=api_key)
            return GoogleModel(model_name, provider=provider,
                               settings=ModelSettings(**merged))

    # OpenAI-compatible
    if not api_key:
        warnings.warn(
            f"[NexusFlow] No API key for '{model_name}'. "
            "Set it in api_config.json or API_KEY= in .env.",
            stacklevel=2,
        )

    # ── Thinking-model detection ──────────────────────────────────────────────
    # DeepSeek official API only has two model IDs:
    #   deepseek-chat     — V3.2 non-thinking, max_output=8K
    #   deepseek-reasoner — V3.2 thinking (CoT), max_output=64K
    # All other deepseek-* names (v3, coder, r1, v2.5 …) return HTTP 410 Gone.
    ml_lower = model_name.lower()
    thinking_deepseek = "deepseek-reasoner" in ml_lower
    # Kimi thinking: kimi-k1.5, kimi-k2, kimi-k2.5, moonshot-v*-thinking
    # kimi-k2 / kimi-k2.5 use reasoning_content extended context protocol.
    # Match both hyphen and space variants ("kimi-k2.5" and "kimi k2.5").
    thinking_kimi = any(m in ml_lower for m in [
        "kimi-k1", "kimi-k2", "kimi k1", "kimi k2",
        "moonshot-v1-8k-thinking",
        "moonshot-v1-32k-thinking", "moonshot-v1-128k-thinking",
    ])
    # GLM Z1 series are reasoning/thinking models — strip temperature
    # glm-z1-* = reasoning; glm-5 also uses thinking mode natively
    thinking_glm = "glm-z1" in ml_lower or ml_lower == "glm-5"

    if thinking_deepseek:
        prov_cls = ThinkingProvider
        # deepseek-reasoner supports up to 64K output tokens
        if "max_tokens" not in merged or merged["max_tokens"] < 16384:
            merged["max_tokens"] = 32768
    elif thinking_kimi:
        prov_cls = KimiThinkingProvider
    else:
        prov_cls = OpenAIProvider

    # Thinking/reasoning models do NOT accept temperature — strip it.
    if thinking_kimi or thinking_deepseek or thinking_glm:
        merged.pop("temperature", None)
    # o1/o3 also reject temperature
    if any(ml_lower.startswith(p) for p in ("o1", "o3", "o1-", "o3-")):
        merged.pop("temperature", None)

    provider = prov_cls(base_url=base_url, api_key=api_key)
    return JsonRepairOpenAIChatModel(model_name, provider=provider,
                                     settings=ModelSettings(**merged))


def create_agent(model_name: str, parameter: dict,
                 tools: list, system_prompt: str) -> Agent:
    """Convenience wrapper: create_model -> Agent."""
    if parameter is None:
        parameter = {"temperature": 1.0, "max_tokens": 32768}
    return Agent(create_model(model_name, parameter),
                 tools=tools, system_prompt=system_prompt)


def wrap_api_errors(e: Exception, model_name: str) -> str:
    """
    Convert raw HTTP errors from LLM providers into actionable messages.
    Call this in mode bridges to replace unhelpful stack traces.
    """
    msg = str(e)
    # 410 Gone — retired model
    if "410" in msg or "Gone" in msg:
        if "deepseek" in model_name.lower():
            return (
                f"[DeepSeek 410 Gone] Model '{model_name}' has been retired. "
                "The DeepSeek API only supports two model IDs:\n"
                "  deepseek-chat      — DeepSeek-V3.2, general chat (max 8K output)\n"
                "  deepseek-reasoner  — DeepSeek-V3.2, chain-of-thought (max 64K output)\n"
                "Update your model selection in Settings -> Model Assignment."
            )
        return f"[410 Gone] Resource '{model_name}' no longer exists at this endpoint."
    # 401 Unauthorized
    if "401" in msg:
        # Try to extract the masked key from the error message for clarity
        import re as _re
        key_hint = ""
        m = _re.search(r"api key[:\s]+(\*+\w+)", msg, _re.IGNORECASE)
        if m:
            key_hint = f" (key shown as {m.group(1)})"
        provider = ""
        for p in ("deepseek", "openai", "anthropic", "moonshot", "glm", "google"):
            if p in model_name.lower():
                provider = p
                break
        platform_url = {
            "deepseek": "platform.deepseek.com/api_keys",
            "moonshot": "platform.moonshot.cn",
            "glm": "open.bigmodel.cn/usercenter/apikeys",
            "google": "aistudio.google.com/app/apikey",
            "openai": "platform.openai.com/api-keys",
            "anthropic": "console.anthropic.com/settings/keys",
        }.get(provider, "the provider's platform")
        return (
            f"[401 API Key Invalid]{key_hint} — The API key for '{model_name}' was rejected.\n"
            f"Steps to fix:\n"
            f"  1. Go to {platform_url} and verify the key is still active\n"
            f"  2. Copy the key exactly (no spaces), then open Settings → API Providers\n"
            f"  3. Paste the new key and click Save\n"
            f"  4. Use the \"Test\" button to verify connectivity before chatting"
        )
    # 402 Payment required
    if "402" in msg:
        if "deepseek" in model_name.lower():
            return f"[402 Insufficient Balance] Top up your DeepSeek account at platform.deepseek.com/top_up"
        if any(k in model_name.lower() for k in ("glm", "zhipu", "bigmodel")):
            return f"[402 Insufficient Balance] Top up your Zhipu/GLM account at open.bigmodel.cn"
        return f"[402 Insufficient Balance] Top up your account for model '{model_name}'."
    # 429 Rate limit
    if "429" in msg:
        return f"[429 Rate Limit] Too many requests to '{model_name}'. Wait a moment and retry."
    # 503 Overloaded
    if "503" in msg:
        return f"[503 Server Overloaded] '{model_name}' endpoint is busy. Retry in a few seconds."
    return f"[API Error] {msg}"


def security_notice() -> list[str]:
    """
    Return security notices for the current deployment configuration.
    Called at startup alongside validate_provider_config().

    These are informational notices, not errors — the server starts regardless.
    Operators should address them before exposing NexusFlow to a network.
    """
    notices = []
    cfg_path = _API_CONFIG_PATH

    # Notice 1: API keys stored as plaintext on disk
    if cfg_path.exists():
        try:
            _cfg = load_api_config()
            _has_keys = any(
                p.get("api_key", "").strip()
                for p in _cfg.get("providers", {}).values()
            )
            if _has_keys:
                notices.append(
                    "[Security] API keys are stored as plaintext in api_config.json. "
                    "For production deployments set keys via environment variables "
                    "(e.g. OPENAI_API_KEY) and leave api_config.json keys empty — "
                    "the server merges env vars in-memory without writing them to disk."
                )
        except Exception:
            pass

    # Notice 2: No authentication on HTTP/WebSocket endpoints
    notices.append(
        "[Security] NexusFlow has no built-in authentication. "
        "Bind to 127.0.0.1 only (the default) or place a reverse proxy with "
        "authentication in front before exposing to any network. "
        "Set NEXUS_CORS_ORIGINS to your domain to restrict cross-origin access."
    )

    # Notice 3: run_command executes shell commands with the server's OS privileges
    notices.append(
        "[Security] run_command() executes shell commands with the server process "
        "privileges. The _is_command_safe() filter provides defence-in-depth but "
        "is not a security sandbox. For production, run the backend in a container "
        "with a read-only root filesystem and restricted network egress."
    )

    return notices
