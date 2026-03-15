"""
core/logger.py — NexusFlow logging system.

Provides:
  • Per-session loggers: each bridge session gets an isolated logger +
    log file.  Sessions cannot clobber each other's handlers.
  • Global convenience functions: debug/info/warning/error/critical —
    these route to the process-level fallback logger when no session
    context is active.
  • setup_task_logger(task_name)     — legacy API, kept for CLI / tests
  • setup_session_logger(session_id, mode, task_name) — new session API
  • get_session_logger(session_id)   — retrieve a session logger by id
  • get_current_log_file()           — legacy: path of last global log
"""

import logging
import sys
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict

os.environ['PYTHONUNBUFFERED'] = '1'
LOG_DIR = Path("./logs")
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ── Global (legacy) state ─────────────────────────────────────────────────────
_global_logger: Optional[logging.Logger]  = None
_current_log_file: Optional[Path]         = None

# ── Per-session state — keyed by session_id ───────────────────────────────────
_session_loggers: Dict[str, logging.Logger] = {}
_session_log_files: Dict[str, Path]         = {}
_session_lock = threading.Lock()


# ── Handlers ──────────────────────────────────────────────────────────────────

class ImmediateStreamHandler(logging.StreamHandler):
    """Flush immediately after every record (important on Windows)."""
    def emit(self, record):
        super().emit(record)
        self.flush()


class ColorFormatter(logging.Formatter):
    COLORS = {
        logging.DEBUG:    "\033[36m",   # cyan
        logging.INFO:     "\033[0m",    # default
        logging.WARNING:  "\033[33m",   # yellow
        logging.ERROR:    "\033[31m",   # red
        logging.CRITICAL: "\033[91m",   # bright red
    }
    RESET = "\033[0m"

    def __init__(self, fmt=None, datefmt=None):
        super().__init__(fmt, datefmt)
        if sys.platform == "win32":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-12), 7)
            except Exception:
                pass

    def format(self, record):
        color = self.COLORS.get(record.levelno, self.RESET)
        return f"{color}{super().format(record)}{self.RESET}"


def _make_console_handler(level=logging.DEBUG) -> ImmediateStreamHandler:
    h = ImmediateStreamHandler(sys.stderr)
    h.setLevel(level)
    h.setFormatter(ColorFormatter(
        '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
        datefmt='%H:%M:%S'
    ))
    return h


def _make_file_handler(log_path: Path, level=logging.DEBUG) -> logging.FileHandler:
    h = logging.FileHandler(log_path, encoding='utf-8')
    h.setLevel(level)
    h.setFormatter(logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))
    return h


# ── Session logger API (new) ──────────────────────────────────────────────────

def setup_session_logger(session_id: str, mode: str = "agent",
                         task_name: str = "task") -> logging.Logger:
    """
    Create an isolated logger for one bridge session.

    Each session gets:
      • Its own logging.Logger (name = f"nexus.{mode}.{session_id[:8]}")
      • Its own log file:  logs/{mode}_{session_id[:8]}_{timestamp}.log
      • A stderr console handler (coloured)

    Multiple concurrent sessions never share handlers.
    """
    with _session_lock:
        # Clean up any previous logger for this session
        if session_id in _session_loggers:
            _close_logger(_session_loggers[session_id])

        safe_task  = "".join(c if c.isalnum() or c in ('_', '-') else '_'
                             for c in task_name)[:40]
        safe_mode  = mode.replace('/', '_')
        sid8       = session_id.replace('-', '')[:8]
        timestamp  = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file   = LOG_DIR / f"{safe_mode}_{sid8}_{safe_task}_{timestamp}.log"

        logger_name = f"nexus.{safe_mode}.{sid8}"
        log = logging.getLogger(logger_name)
        log.setLevel(logging.DEBUG)
        log.propagate = False
        log.handlers.clear()
        log.addHandler(_make_console_handler())
        log.addHandler(_make_file_handler(log_file))

        _session_loggers[log_file.stem] = log   # also accessible by stem
        _session_loggers[session_id]    = log
        _session_log_files[session_id]  = log_file

        log.info(f"[{safe_mode.upper()}] Session {sid8} — log: {log_file}")
        return log


def get_session_logger(session_id: str) -> Optional[logging.Logger]:
    """Return the logger for a session, or None if not set up yet."""
    return _session_loggers.get(session_id)


def get_session_log_file(session_id: str) -> Optional[str]:
    """Return the log file path for a session."""
    p = _session_log_files.get(session_id)
    return str(p) if p else None


def close_session_logger(session_id: str) -> None:
    """Close and remove all handlers for a session logger."""
    with _session_lock:
        log = _session_loggers.pop(session_id, None)
        _session_log_files.pop(session_id, None)
        if log:
            _close_logger(log)


def _close_logger(log: logging.Logger) -> None:
    for h in log.handlers[:]:
        try:
            h.flush()
            h.close()
        except Exception:
            pass
        log.removeHandler(h)


# ── Global (legacy) logger API ────────────────────────────────────────────────

def get_logger() -> logging.Logger:
    """Return the process-level fallback logger (no file, stderr only)."""
    global _global_logger
    if _global_logger is None:
        _global_logger = logging.getLogger("nexus.global")
        _global_logger.setLevel(logging.DEBUG)
        _global_logger.propagate = False
        if not _global_logger.handlers:
            _global_logger.addHandler(_make_console_handler())
    return _global_logger


def setup_task_logger(task_name: str = "task") -> logging.Logger:
    """
    Legacy API — creates a global log file for CLI / test use.
    Prefer setup_session_logger() for bridge sessions.
    """
    global _global_logger, _current_log_file

    safe = "".join(c if c.isalnum() or c in ('_', '-') else '_'
                   for c in task_name)[:50]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file  = LOG_DIR / f"{safe}_{timestamp}.log"

    log = logging.getLogger("nexus.global")
    log.setLevel(logging.DEBUG)
    log.propagate = False
    log.handlers.clear()
    log.addHandler(_make_console_handler())
    log.addHandler(_make_file_handler(log_file))

    _global_logger    = log
    _current_log_file = log_file
    log.info(f"Log file created: {log_file}")
    return log


def get_current_log_file() -> Optional[str]:
    """Return the path of the current global log file (legacy)."""
    return str(_current_log_file) if _current_log_file else None


def close_logger() -> None:
    """Close all handlers on the global logger."""
    global _global_logger
    if _global_logger:
        _close_logger(_global_logger)


# ── Global convenience functions ──────────────────────────────────────────────

def debug(msg, *args, **kwargs):    get_logger().debug(msg, *args, **kwargs)
def info(msg, *args, **kwargs):     get_logger().info(msg, *args, **kwargs)
def warning(msg, *args, **kwargs):  get_logger().warning(msg, *args, **kwargs)
def error(msg, *args, **kwargs):    get_logger().error(msg, *args, **kwargs)
def critical(msg, *args, **kwargs): get_logger().critical(msg, *args, **kwargs)
