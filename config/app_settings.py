"""
Application-level constants and resource limits.
All tuneable parameters live here — never scattered across modules.

Environment-variable overrides are supported for deployment-time tuning:
  NEXUS_ASK_USER_TIMEOUT      → ASK_USER_TIMEOUT_S
  NEXUS_PLAN_CONFIRM_TIMEOUT  → PLAN_CONFIRM_TIMEOUT_S
  NEXUS_SWARM_SILENCE_TIMEOUT → (on_time_bridge reads this directly)
"""
import os as _os

def _int_env(name: str, default: int) -> int:
    """Read an integer from the environment, falling back to *default*."""
    try:
        return int(_os.environ.get(name, default))
    except (TypeError, ValueError):
        return default

# ── Conversation limits ──────────────────────────────────────────────────────
MAX_CONVERSATIONS    = 300      # prune oldest when exceeded
MAX_HISTORY_MSGS     = 120      # max pydantic_ai messages per conv/mode
CONV_SAVE_DEBOUNCE   = 2.0      # seconds between conv-store writes

# ── WebSocket / event queue ──────────────────────────────────────────────────
EVENT_QUEUE_MAXSIZE  = 400      # bounded event queue

# ── Model list cache ─────────────────────────────────────────────────────────
MODELS_CACHE_TTL     = 60       # seconds between live provider probes

# ── Swarm cleanup ────────────────────────────────────────────────────────────
SWARM_DIR_MAX_AGE    = 86400    # seconds (24 h) — clean up old swarm dirs

# ── Interaction timeouts ─────────────────────────────────────────────────────
# Time the user has to answer an ask_user() question before the bridge
# returns an empty string and execution continues.
# Override: NEXUS_ASK_USER_TIMEOUT (seconds)
ASK_USER_TIMEOUT_S: int = _int_env("NEXUS_ASK_USER_TIMEOUT", 300)

# Time the user has to confirm / edit an execution plan before it is
# auto-confirmed and execution proceeds.
# Override: NEXUS_PLAN_CONFIRM_TIMEOUT (seconds)
PLAN_CONFIRM_TIMEOUT_S: int = _int_env("NEXUS_PLAN_CONFIRM_TIMEOUT", 120)

# ── Skill mode ───────────────────────────────────────────────────────────────
# Maximum characters injected per skill in the enriched prompt.
# Raised to 16 000 so large skills like nexus-agent-booster (28 KB) are
# transmitted with minimal truncation — the most critical sections (A–H)
# total ~14–15 KB and were cut off at the old 8 000 char limit.
# Guards against context-window overflow when activating multiple large skills.
MAX_SKILL_CHARS_PER_SKILL: int = 16_000

# Maximum tokens the LLM is allowed to generate in a single skill-mode response.
# Set to 6 000 so skill workers can produce complete, detailed outputs —
# long reports, comprehensive code files, multi-section analyses — without
# being truncated mid-response. The agent/swarm modes use 32 768 as their
# ceiling; skill mode uses 6 000 as its *suggested* default which models
# can use as a planning budget signal.
SKILL_WORKER_MAX_TOKENS: int = 16_000

# ── File paths (relative to project root, resolved at runtime) ───────────────
WORK_DATABASE_DIR    = "WorkDatabase"
CONV_STORE_FILENAME  = ".nexus_convs.json"
HIST_DIR_NAME        = ".nexus_history"
UPLOADS_DIR_NAME     = "uploads"
