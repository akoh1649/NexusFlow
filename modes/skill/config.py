"""modes/skill/config.py — Skill mode local model configuration.

Skill mode uses the same 3-tier structure as Agent mode
but with workers_system_prompt_skill as the worker prompt.
These are LOCAL copies — independent of agent mode's config.
"""

def _default() -> str:
    try:
        from config.provider import get_default_model
        return get_default_model("kimi-k2.5")
    except Exception:
        return "kimi-k2.5"

_dm = _default()
COORDINATOR_MODEL = _dm
MANAGER_MODEL     = _dm
WORKER_MODEL      = _dm
PLANNER_MODEL     = _dm
CRITIC_MODEL      = _dm

# SKILL_WORKER_MAX_TOKENS is the suggested generation length for skill-mode agents.
# Set to 6 000 so workers can write complete reports, full code files, and detailed
# multi-section analyses without being cut off. Coordinator/Manager use the same
# budget so their orchestration responses are equally thorough.
try:
    from config.app_settings import SKILL_WORKER_MAX_TOKENS as _swmt
except Exception:
    _swmt = 16_000

coordinator_parameter = {"temperature": 1.0, "max_tokens": _swmt}
manager_parameter     = {"temperature": 1.0, "max_tokens": _swmt}
worker_parameter      = {"temperature": 1.0, "max_tokens": _swmt}


def apply_model_config(model_config: dict) -> None:
    """Update local model names from a frontend model_config dict."""
    import sys
    from modes.shared.config_utils import apply_3tier_model_config
    apply_3tier_model_config(sys.modules[__name__], model_config)
