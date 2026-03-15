"""
modes/shared/config_utils.py — Shared model-config helpers.

Eliminates the duplicated apply_model_config logic between
modes/agent/config.py and modes/skill/config.py.
"""

from __future__ import annotations
import types
from typing import Dict


def apply_3tier_model_config(module: types.ModuleType, model_config: Dict) -> None:
    """
    Apply a frontend model_config dict to a 3-tier mode-config module.

    Used by agent and skill config modules.  The module must expose:
      COORDINATOR_MODEL, MANAGER_MODEL, WORKER_MODEL,
      PLANNER_MODEL, CRITIC_MODEL  (all module-level globals).

    Key mapping:
      "coordinator" → COORDINATOR_MODEL + PLANNER_MODEL
      "manager"     → MANAGER_MODEL     + CRITIC_MODEL
      "worker"      → WORKER_MODEL
    """
    if not model_config:
        return
    if model_config.get("coordinator"):
        module.COORDINATOR_MODEL = model_config["coordinator"]
        module.PLANNER_MODEL     = model_config["coordinator"]
    if model_config.get("manager"):
        module.MANAGER_MODEL = model_config["manager"]
        module.CRITIC_MODEL  = model_config["manager"]
    if model_config.get("worker"):
        module.WORKER_MODEL = model_config["worker"]
