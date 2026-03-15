"""
modes/agent/config.py — Agent mode local model configuration.

All model names and parameters are LOCAL to this module.
The bridge patches these at session start from the frontend model_config dict.
No other module should import from here — use the bridge's local state.
"""

# ── Model assignments ─────────────────────────────────────────────────────────
# Resolved at import time from the routing table — picks any model whose
# provider has an API key configured. Falls back to the hardcoded name if
# nothing is configured yet (the runtime error will guide the user).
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

# ── Planner / Critic (used by PlanningAgent before execution) ─────────────────
PLANNER_MODEL = _dm
CRITIC_MODEL  = _dm

# ── Model parameters ──────────────────────────────────────────────────────────
coordinator_parameter = {"temperature": 1.0, "max_tokens": 32768}
manager_parameter     = {"temperature": 1.0, "max_tokens": 32768}
worker_parameter      = {"temperature": 1.0, "max_tokens": 32768}


def apply_model_config(model_config: dict) -> None:
    """Update local model names from a frontend model_config dict."""
    import sys
    from modes.shared.config_utils import apply_3tier_model_config
    apply_3tier_model_config(sys.modules[__name__], model_config)
