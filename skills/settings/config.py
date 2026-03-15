"""
skills/settings/config.py — Skills subsystem configuration.

Controls skill discovery, validation, and search behaviour.
"""

# ── Validation limits ─────────────────────────────────────────────────────────
SKILL_NAME_MAX_LENGTH        = 64
SKILL_DESCRIPTION_MAX_LENGTH = 1024

# ── Search settings ───────────────────────────────────────────────────────────
# Minimum similarity score (0–1) for suggest_skill_for_task()
SKILL_SUGGEST_THRESHOLD = 0.3

# ── Reserved skill name prefixes ──────────────────────────────────────────────
SKILL_RESERVED_WORDS = ["anthropic", "claude"]
