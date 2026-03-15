"""
core/i18n.py — NexusFlow internationalization for backend messages.

Usage:
    from core.i18n import t, set_lang
    set_lang("en")           # or "zh"
    msg = t("phase_coordinator_start")

Thread-safe: lang is stored per-thread via threading.local().
"""

from __future__ import annotations
import threading

_local = threading.local()
_DEFAULT_LANG = "en"   # system default; frontend overrides per-session

_STRINGS: dict[str, dict[str, str]] = {
    # ── Phase labels ──────────────────────────────────────────────────────────
    "phase_coordinator_start": {
        "zh": "协调器启动 — 分析任务复杂度…",
        "en": "Coordinator starting — analysing task complexity…",
    },
    "phase_coordinator_dispatch": {
        "zh": "协调器分析任务并分配工作…",
        "en": "Coordinator analysing task and dispatching work…",
    },
    "phase_planning": {
        "zh": "规划中 — 生成执行计划…",
        "en": "Planning — generating execution plan…",
    },
    "phase_executing": {
        "zh": "工作者执行中…",
        "en": "Workers executing…",
    },
    "phase_summarising": {
        "zh": "生成回复…",
        "en": "Generating response…",
    },
    # ── Plan lifecycle ────────────────────────────────────────────────────────
    "plan_ready": {
        "zh": "计划已生成，请确认后开始执行",
        "en": "Plan ready — please confirm to start execution",
    },
    "plan_skipped": {
        "zh": "已跳过规划步骤，直接执行",
        "en": "Planning skipped — executing directly",
    },
    "plan_confirmed": {
        "zh": "计划已确认，开始执行",
        "en": "Plan confirmed — execution started",
    },
    "plan_timeout": {
        "zh": "计划确认超时，自动开始执行",
        "en": "Confirmation timed out — auto-starting execution",
    },
    # ── Stop / error ─────────────────────────────────────────────────────────
    "stopped": {
        "zh": "任务已被用户停止",
        "en": "Task stopped by user",
    },
    "exec_error": {
        "zh": "执行出错",
        "en": "Execution error",
    },
    # ── Mode labels ───────────────────────────────────────────────────────────
    "mode_skill": {
        "zh": "⚡ Skill-First 模式",
        "en": "⚡ Skill-First Mode",
    },
    "mode_code": {
        "zh": "💻 Code-First 模式",
        "en": "💻 Code-First Mode",
    },
    # ── Swarm ─────────────────────────────────────────────────────────────────
    "swarm_planning": {
        "zh": "🧠 Swarm 规划中…",
        "en": "🧠 Swarm planning…",
    },
    "swarm_executing": {
        "zh": "⚙️ Swarm 执行中…",
        "en": "⚙️ Swarm executing…",
    },
    "swarm_done": {
        "zh": "✅ Swarm 任务完成",
        "en": "✅ Swarm task completed",
    },
}


def set_lang(lang: str) -> None:
    """Set language for the current thread. lang must be 'zh' or 'en'."""
    _local.lang = lang if lang in ("zh", "en") else _DEFAULT_LANG


def get_lang() -> str:
    """Return language for the current thread."""
    return getattr(_local, "lang", _DEFAULT_LANG)


def t(key: str, **kwargs) -> str:
    """
    Look up a message key in the current thread language.
    Falls back to 'zh' if key is missing in 'en', then falls back to the key itself.
    Extra kwargs are used to format the string (e.g. t("exec_error", detail="...")).
    """
    lang = get_lang()
    entry = _STRINGS.get(key, {})
    msg = entry.get(lang) or entry.get("zh") or key
    if kwargs:
        try:
            msg = msg.format(**kwargs)
        except Exception:
            pass
    return msg
