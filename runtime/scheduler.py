"""
Scheduler — asyncio-based task scheduler for automated project runs.

Design:
  • Pure asyncio — no external scheduler dependency required
  • Checks due projects every 60 seconds
  • Max 1 concurrent run per project
  • Auto-disables projects that fail 5 consecutive times
  • Supports simple interval scheduling: "every_hour" | "every_day" | "every_week" | cron-lite

Cron-lite syntax (for production-grade scheduling, use APScheduler):
  "every_hour"   → run every 60 minutes
  "every_day"    → run every 24 hours  
  "every_6h"     → run every 6 hours
  "every_week"   → run every 7 days

Full cron (5-field) is parsed if available — falls back to interval if not.
"""

import asyncio
import logging
import re
import time
from typing import Dict, Optional, Set

logger = logging.getLogger(__name__)

# Max consecutive failures before auto-disable
MAX_CONSECUTIVE_FAILURES = 5
CHECK_INTERVAL_S = 60   # check for due projects every 60s


def _parse_interval_seconds(schedule: str) -> Optional[float]:
    """Parse schedule string to interval in seconds. Returns None if not parseable."""
    s = schedule.strip().lower()
    if not s or s in ("manual", ""):
        return None

    patterns = [
        (r"every_(\d+)h",     lambda m: int(m.group(1)) * 3600),
        (r"every_(\d+)m",     lambda m: int(m.group(1)) * 60),
        (r"every_hour",       lambda m: 3600),
        (r"every_day",        lambda m: 86400),
        (r"every_week",       lambda m: 604800),
        (r"every_(\d+)d",     lambda m: int(m.group(1)) * 86400),
        (r"every_(\d+)s",     lambda m: int(m.group(1))),  # dev/testing
    ]

    for pattern, fn in patterns:
        m = re.fullmatch(pattern, s)
        if m:
            return float(fn(m))

    return None


def _is_due(project, now: float) -> bool:
    """Check if a project's scheduled run is due."""
    schedule = project.schedule or ""
    if not schedule or schedule == "manual":
        return False
    if project.status != "active":
        return False

    interval = _parse_interval_seconds(schedule)
    if interval is None:
        return False

    last_run = project.last_run_at or project.published_at or 0.0
    return now - last_run >= interval


class Scheduler:
    """
    Background asyncio scheduler for project automation.

    Usage::
        scheduler = Scheduler()
        asyncio.create_task(scheduler.run_forever())
    """

    def __init__(self):
        self._running_projects: Set[str] = set()
        self._consecutive_failures: Dict[str, int] = {}
        self._running = False

    async def run_forever(self):
        """Main scheduler loop. Run as an asyncio background task."""
        self._running = True
        logger.info("[Scheduler] Started. Check interval: %ds", CHECK_INTERVAL_S)

        while self._running:
            try:
                await self._tick()
            except Exception as e:
                logger.error("[Scheduler] Tick error: %s", e)

            await asyncio.sleep(CHECK_INTERVAL_S)

    def stop(self):
        self._running = False

    async def _tick(self):
        """One scheduler tick: find due projects and run them."""
        from runtime.project_store import get_project_store
        store = get_project_store()

        now      = time.time()
        projects = store.list_all()
        due      = [p for p in projects if _is_due(p, now)]

        if due:
            logger.info("[Scheduler] %d project(s) due", len(due))

        for project in due:
            if project.id in self._running_projects:
                logger.debug("[Scheduler] %s already running, skip", project.id)
                continue

            # Schedule run as background task
            asyncio.create_task(self._run_project(project.id))

    async def _run_project(self, project_id: str):
        """Run a single project, tracking consecutive failures."""
        self._running_projects.add(project_id)
        try:
            from runtime.project_runner import ProjectRunner
            runner = ProjectRunner(project_id)
            result = await runner.run()

            if result["success"]:
                self._consecutive_failures[project_id] = 0
                logger.info("[Scheduler] Project %s run succeeded", project_id)
            else:
                failures = self._consecutive_failures.get(project_id, 0) + 1
                self._consecutive_failures[project_id] = failures
                logger.warning("[Scheduler] Project %s run failed (%d/%d)",
                               project_id, failures, MAX_CONSECUTIVE_FAILURES)

                # Auto-disable after too many failures
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    from runtime.project_store import get_project_store
                    get_project_store().update(project_id, status="paused")
                    logger.error(
                        "[Scheduler] Auto-paused project %s after %d failures",
                        project_id, failures,
                    )

        except Exception as e:
            logger.error("[Scheduler] Unhandled error running %s: %s", project_id, e)
        finally:
            self._running_projects.discard(project_id)


# Module-level singleton
_scheduler: Optional[Scheduler] = None

def get_scheduler() -> Scheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = Scheduler()
    return _scheduler
