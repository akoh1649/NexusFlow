"""
toolset/settings/config.py — Toolset (code memory) configuration.
"""
from pathlib import Path

# ── DB paths ──────────────────────────────────────────────────────────────────
_ROOT = Path(__file__).resolve().parent.parent.parent
TOOLSET_DB_PATH = _ROOT / "WorkDatabase" / "memory" / "toolset" / "_registry.db"

# ── Semantic search thresholds ────────────────────────────────────────────────
REUSE_THRESHOLD  = 0.85   # cosine sim >= this → return existing tool
MODIFY_THRESHOLD = 0.60   # cosine sim >= this → suggest modification

# ── Limits ────────────────────────────────────────────────────────────────────
MAX_SEARCH_RESULTS = 5
