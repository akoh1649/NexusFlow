"""modes/swarm/config.py — Swarm mode local model configuration."""

def _default() -> str:
    try:
        from config.provider import get_default_model
        return get_default_model("kimi-k2.5")
    except Exception:
        return "kimi-k2.5"

_dm = _default()

# ── Planning phase ────────────────────────────────────────────────────────────
PLANNER_MODEL = _dm
CRITIC_MODEL  = _dm

# ── Execution phase ───────────────────────────────────────────────────────────
WORKER_MODEL  = _dm

# ── Parameters ────────────────────────────────────────────────────────────────
planner_parameter = {"temperature": 0.3, "max_tokens": 4096}
worker_parameter  = {"temperature": 1.0, "max_tokens": 32768}

# ── Concurrency limits ────────────────────────────────────────────────────────
MAX_PARALLEL           = 5
TASK_TIMEOUT           = 300   # seconds
STALL_TIMEOUT          = 90
MAX_RESCUE_ATTEMPTS    = 2
MAX_CONCURRENT_LLM     = 5     # on-time semaphore
SPAWN_THRESHOLD        = 2
SPAWN_BATCH            = 4
RESCUE_AGENT_TIMEOUT   = 240
SUPERVISOR_POLL        = 5     # seconds


def apply_model_config(model_config: dict) -> None:
    global PLANNER_MODEL, CRITIC_MODEL, WORKER_MODEL
    if not model_config:
        return
    if model_config.get("coordinator"):
        PLANNER_MODEL = model_config["coordinator"]
    if model_config.get("manager"):
        CRITIC_MODEL = model_config["manager"]
    if model_config.get("worker"):
        WORKER_MODEL = model_config["worker"]
