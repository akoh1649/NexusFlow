"""
app/store.py — Conversation and history persistence.

All I/O is concentrated here. server.py calls these functions.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict

from config.app_settings import (
    WORK_DATABASE_DIR, CONV_STORE_FILENAME, HIST_DIR_NAME,
    MAX_CONVERSATIONS, MAX_HISTORY_MSGS, CONV_SAVE_DEBOUNCE,
)

# ── Paths ─────────────────────────────────────────────────────────────────────
_ROOT = Path(__file__).resolve().parent.parent
_WORK_DB   = _ROOT / WORK_DATABASE_DIR
CONV_STORE = _WORK_DB / CONV_STORE_FILENAME
HIST_DIR   = _WORK_DB / HIST_DIR_NAME

# ── In-memory conversation store ─────────────────────────────────────────────
_conversations: Dict[str, dict] = {}
_save_last:     float = 0.0
_save_pending:  bool  = False


def load_conversations() -> Dict[str, dict]:
    global _conversations
    try:
        if CONV_STORE.exists():
            _conversations = json.loads(CONV_STORE.read_text(encoding="utf-8"))
    except Exception:
        _conversations = {}
    return _conversations


def get_conversations() -> Dict[str, dict]:
    return _conversations


def save_conversations(force: bool = False) -> None:
    global _save_last, _save_pending
    now = time.time()
    if not force and now - _save_last < CONV_SAVE_DEBOUNCE:
        _save_pending = True
        return
    _save_pending = False
    _save_last = now
    _flush_conversations()


def flush_conversations() -> None:
    _flush_conversations()


def _flush_conversations() -> None:
    global _conversations
    try:
        if len(_conversations) > MAX_CONVERSATIONS:
            ids = sorted(_conversations, key=lambda c: _conversations[c].get("updated_at", 0),
                         reverse=True)
            for cid in ids[MAX_CONVERSATIONS:]:
                _conversations.pop(cid, None)
                delete_history(cid)
        CONV_STORE.parent.mkdir(parents=True, exist_ok=True)
        CONV_STORE.write_text(
            json.dumps(_conversations, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        print(f"[store] conv save failed: {e}")


# ── History ───────────────────────────────────────────────────────────────────

# ── History ───────────────────────────────────────────────────────────────────
# History is stored as JSON (newline-delimited list of {role, content} dicts).
# Legacy .pkl files are transparently read and migrated to .json on first access.

def _hist_path(conv_id: str, mode: str) -> Path:
    return HIST_DIR / conv_id / f"{mode}.json"


def _hist_path_pkl(conv_id: str, mode: str) -> Path:
    """Legacy pickle path — used only to detect and migrate old files."""
    return HIST_DIR / conv_id / f"{mode}.pkl"


def save_history(conv_id: str, mode: str, history: list) -> None:
    """Persist message history as JSON.

    Normalises to {role, content} dicts first so the file is always valid JSON
    and readable by any future version of NexusFlow regardless of pydantic-ai
    schema changes.
    """
    if not conv_id or not history:
        return
    try:
        trimmed = normalise_history(history)[-MAX_HISTORY_MSGS:]
        p = _hist_path(conv_id, mode)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(trimmed, ensure_ascii=False), encoding="utf-8")
        # Remove legacy pickle file if it still exists alongside the new JSON file
        pkl = _hist_path_pkl(conv_id, mode)
        if pkl.exists():
            try:
                pkl.unlink()
            except Exception:
                pass
    except Exception as e:
        print(f"[store] save_history failed ({conv_id}/{mode}): {e}")


def load_history(conv_id: str, mode: str) -> list:
    """Load message history.

    Reads .json first; falls back to legacy .pkl transparently and migrates
    the file to JSON on the first successful read so the conversion is automatic.
    """
    if not conv_id:
        return []
    # Primary: JSON
    try:
        p = _hist_path(conv_id, mode)
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except Exception as e:
        print(f"[store] load_history JSON failed ({conv_id}/{mode}): {e}")
    # Fallback: legacy pickle — migrate to JSON on success
    try:
        import pickle as _pickle
        pkl = _hist_path_pkl(conv_id, mode)
        if pkl.exists():
            data = _pickle.loads(pkl.read_bytes())
            if data:
                # Migrate: write as JSON, delete pickle
                save_history(conv_id, mode, data)
                print(f"[store] migrated {conv_id}/{mode}.pkl → .json")
            return data if isinstance(data, list) else []
    except Exception as e:
        print(f"[store] load_history pickle failed ({conv_id}/{mode}): {e}")
    return []


def normalise_history(msgs: list) -> list:
    """M5: Normalise a history list to plain {role, content} dicts.

    pydantic-ai returns ModelMessage objects; raw dicts arrive from saved history.
    When a user switches modes (Chat→Agent, Agent→Chat, Swarm→Agent etc.) the
    receiving bridge gets a foreign format it may not parse. This function converts
    any history to the lowest-common-denominator dict format that all bridges accept.

    Handles:
    - pydantic-ai ModelRequest / ModelResponse objects (have .parts list)
    - Raw {role, content} dicts (already normalised)
    - {role, parts: [{type, content}]} dicts from older serialised history
    Returns a list of {role: str, content: str} dicts, trimmed to MAX_HISTORY_MSGS.
    """
    result = []
    for msg in msgs:
        try:
            # pydantic-ai ModelMessage objects
            if hasattr(msg, "parts") and hasattr(msg, "kind"):
                role = "user" if msg.kind == "request" else "assistant"
                text_parts = []
                for p in msg.parts:
                    t = getattr(p, "content", None) or getattr(p, "text", None)
                    if isinstance(t, str) and t.strip():
                        text_parts.append(t.strip())
                content = " ".join(text_parts)
                if content:
                    result.append({"role": role, "content": content})
                continue

            # Plain dict
            if isinstance(msg, dict):
                role = msg.get("role", "")
                content = msg.get("content", "")
                # Handle {role, parts: [{type, content/text}]} format
                if not content and "parts" in msg:
                    parts_text = []
                    for p in (msg["parts"] if isinstance(msg["parts"], list) else []):
                        if isinstance(p, dict):
                            t = p.get("content") or p.get("text") or ""
                            if t:
                                parts_text.append(str(t))
                    content = " ".join(parts_text)
                if role and content:
                    result.append({"role": role, "content": str(content)[:2000]})
        except Exception:
            continue   # skip unparseable messages silently

    return result[-MAX_HISTORY_MSGS:]


def load_history_any(conv_id: str, preferred_mode: str) -> list:
    """M5: Load the best available history for a conversation, trying multiple modes.

    When a user switches from Chat to Agent, the Agent bridge calls
    load_history(conv_id, 'agent') which returns [] because only 'chat' history
    exists. This function falls back through mode aliases so history is never lost
    on a mode switch.

    Priority order for each preferred_mode:
    - 'agent'  → agent, chat, skill
    - 'chat'   → chat, agent, skill
    - 'skill'  → agent, skill, chat
    - 'swarm'  → swarm, agent, chat
    """
    _FALLBACK = {
        "agent":  ["agent", "chat", "skill"],
        "chat":   ["chat", "agent", "skill"],
        "skill":  ["agent", "skill", "chat"],
        "swarm":  ["swarm", "agent", "chat"],
    }
    for mode in _FALLBACK.get(preferred_mode, [preferred_mode]):
        hist = load_history(conv_id, mode)
        if hist:
            # Normalise on the way out so the receiving bridge always gets clean dicts
            return normalise_history(hist)
    return []


def delete_history(conv_id: str) -> None:
    import shutil
    try:
        d = HIST_DIR / conv_id
        if d.exists():
            shutil.rmtree(d)
    except Exception:
        pass
