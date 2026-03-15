"""modes/chat/config.py — Chat mode local model configuration."""

def _default() -> str:
    try:
        from config.provider import get_default_model
        return get_default_model("kimi-k2.5")
    except Exception:
        return "kimi-k2.5"

CHAT_MODEL = _default()
chat_parameter = {"temperature": 1.0, "max_tokens": 32768}


def apply_model_config(model_config: dict) -> None:
    global CHAT_MODEL
    if not model_config:
        return
    # 'chat' key takes highest priority (sent by modern sidebar)
    # 'coordinator' is the legacy fallback for older messages that only had coordinator
    if model_config.get("chat"):
        CHAT_MODEL = model_config["chat"]
    elif model_config.get("coordinator"):
        CHAT_MODEL = model_config["coordinator"]
