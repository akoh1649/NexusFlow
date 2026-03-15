"""
task_auto_save.py  ─  Auto-save every completed agent task to the Project Platform.

Called from server.py immediately after every agent / skill / swarm run finishes.

What it does
────────────
1. Reads the task's WorkDatabase output folder (thread-local _get_base_dir())
2. Writes  <task_dir>/task_intro.json  — a machine-readable + human-readable summary
3. Registers the task as a Project in ProjectStore (status = "completed")
4. Copies output files into the run's output/ dir so RunHistory can serve them
5. Returns a TaskSaveResult that server.py sends to the frontend as "task_auto_saved"
"""

from __future__ import annotations

import json
import logging
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent.parent
_WORK_DB = _ROOT / "WorkDatabase"


@dataclass
class TaskFile:
    name: str
    path: str
    size: int
    ext:  str


@dataclass
class TaskSaveResult:
    project_id:  str
    run_id:      str
    title:       str
    goal:        str
    summary:     str
    mode:        str
    files:       List[Dict]
    file_count:  int
    task_dir:    str
    saved_at:    float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def auto_save_task(
    title:          str,
    goal_text:      str,
    final_response: str,
    task_dir,
    session_id:     str,
    mode:           str = "agent",
) -> Optional[TaskSaveResult]:
    try:
        _WORK_DB.mkdir(parents=True, exist_ok=True)

        resolved_dir = _resolve_dir(task_dir, session_id)
        files = _collect_files(resolved_dir)
        summary = (final_response or "").strip()[:400]

        if not files and len(summary) <= 40:
            return None

        clean_title = (title or goal_text or "未命名任务").strip()[:60]

        # Write task_intro.json
        intro = {
            "title":      clean_title,
            "goal":       (goal_text or "")[:1000],
            "summary":    summary,
            "mode":       mode,
            "session_id": session_id,
            "saved_at":   time.time(),
            "file_count": len(files),
            "files":      [{"name": f.name, "path": f.path,
                            "size": f.size, "ext": f.ext} for f in files],
        }
        if resolved_dir:
            try:
                (resolved_dir / "task_intro.json").write_text(
                    json.dumps(intro, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as e:
                logger.warning("[AutoSave] task_intro.json: %s", e)

        project_id, run_id = _register(clean_title, goal_text or "", summary,
                                       mode, files, resolved_dir)

        rel_dir = _rel(resolved_dir)
        result = TaskSaveResult(
            project_id=project_id, run_id=run_id,
            title=clean_title, goal=(goal_text or "")[:300],
            summary=summary, mode=mode,
            files=[{"name": f.name, "path": f.path,
                    "size": f.size, "ext": f.ext} for f in files],
            file_count=len(files), task_dir=rel_dir, saved_at=time.time(),
        )
        logger.info("[AutoSave] ✓ '%s' → project %s  (%d files)",
                    clean_title, project_id[:8], len(files))
        return result

    except Exception as e:
        logger.error("[AutoSave] Failed: %s", e, exc_info=True)
        return None


def _resolve_dir(task_dir, session_id: str):
    if task_dir:
        p = Path(task_dir)
        if p.exists():
            return p
    SKIP = {"projects", "uploads", "swarm", ".git"}
    best = None
    best_mtime = 0.0
    cutoff = time.time() - 3600
    for d in _WORK_DB.iterdir():
        if not d.is_dir() or d.name in SKIP or d.name.startswith("."):
            continue
        try:
            mt = max((f.stat().st_mtime for f in d.rglob("*") if f.is_file()),
                     default=d.stat().st_mtime)
            if mt > best_mtime and mt > cutoff:
                best_mtime = mt
                best = d
        except OSError:
            pass
    return best


def _collect_files(task_dir):
    """Recursively collect all output files under task_dir.

    Works correctly for on-time swarm where each worker writes to a subdirectory
    of the swarm root (e.g. task_dir/task_1/result.csv, task_dir/task_2/report.txt).
    Deduplicates by resolved path to avoid double-counting hardlinks or symlinks.
    """
    if not task_dir or not Path(task_dir).exists():
        return []
    out  = []
    seen = set()
    for f in sorted(Path(task_dir).rglob("*"),
                    key=lambda x: x.stat().st_mtime if x.is_file() else 0,
                    reverse=True):
        if not f.is_file():
            continue
        if f.name.startswith(".") or f.name == "task_intro.json":
            continue
        key = str(f.resolve())
        if key in seen:
            continue
        seen.add(key)
        try:
            rel = str(f.relative_to(_WORK_DB))
        except ValueError:
            rel = f.name
        out.append(TaskFile(name=f.name, path=rel,
                            size=f.stat().st_size, ext=f.suffix.lower()))
    return out


def _register(title, goal, summary, mode, files, task_dir):
    from runtime.project_store import get_project_store
    store = get_project_store()

    existing = next(
        (p for p in store.list_all() if p.title == title and p.status == "completed"),
        None,
    )
    project_id = existing.id if existing else None
    if not project_id:
        p = store.create(title=title, goal=goal)
        store.update(p.id, status="completed", goal=goal, plan_summary=summary[:200])
        project_id = p.id

    run_id = store.record_run_start(project_id)

    output_paths = []
    if task_dir and files:
        run_output_dir = store.get_run_output_dir(project_id, run_id)
        for f in files:
            # f.path is relative to _WORK_DB — reconstruct the actual source path.
            # This handles on-time swarm workers that wrote to subdirectories like
            # swarm_root/task_1/result.csv (f.name="result.csv" but lives in subdir).
            src = _WORK_DB / f.path
            if not src.exists():
                # Fallback: try flat lookup directly under task_dir
                src = Path(task_dir) / f.name
            if src.exists():
                # Preserve relative subdirectory structure inside run_output_dir
                # so task_1/result.csv and task_2/report.txt don't collide on name
                try:
                    rel_to_task = src.relative_to(Path(task_dir))
                    dest = run_output_dir / rel_to_task
                except ValueError:
                    dest = run_output_dir / f.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(src, dest)
                    output_paths.append(str(src))
                except Exception as _ce:
                    logger.debug("[AutoSave] copy failed %s → %s: %s", src, dest, _ce)

    store.record_run_end(project_id, run_id, success=True,
                         output_files=output_paths, error="")
    store.update(project_id, status="completed")
    return project_id, run_id


def _rel(p) -> str:
    if not p:
        return ""
    try:
        return str(Path(p).relative_to(_WORK_DB))
    except ValueError:
        return Path(p).name
