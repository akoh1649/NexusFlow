"""
MemoryManager — Persistent memory and project target regions.

Two distinct regions:

  MEMORY REGION  (WorkDatabase/memory/)
    Shared, cross-project knowledge and generated tools.
    Content persists indefinitely. Toolset lives here.

  TARGET REGION  (WorkDatabase/targets/{project_id}/)
    Per-project goals, constraints, and progress tracking.
    Each project has isolated, separate storage.

Design principles:
  • Goals are immutable once set (use revision_history for changes)
  • Runtime outputs never touch build artifacts
  • All paths absolute, UTF-8 encoding enforced
"""

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────
_ROOT        = Path(__file__).resolve().parent.parent
_WORK_DB     = _ROOT / "WorkDatabase"
_MEMORY_DIR  = _WORK_DB / "memory"
_TARGETS_DIR = _WORK_DB / "targets"


# ── Data structures ────────────────────────────────────────────────────────────
@dataclass
class ProjectGoal:
    project_id:       str
    title:            str
    objective:        str
    constraints:      List[str]        = field(default_factory=list)
    success_criteria: List[str]        = field(default_factory=list)
    created_at:       float            = field(default_factory=time.time)
    tags:             List[str]        = field(default_factory=list)
    revision_history: List[Dict]       = field(default_factory=list)


@dataclass
class ProjectProgress:
    project_id:       str
    completed_tasks:  List[str]        = field(default_factory=list)
    pending_tasks:    List[str]        = field(default_factory=list)
    blockers:         List[str]        = field(default_factory=list)
    artifacts:        List[Dict]       = field(default_factory=list)    # {name, path, created_at, size_kb}
    last_updated:     float            = field(default_factory=time.time)
    status:           str              = "active"                       # active | completed | paused | failed
    notes:            List[str]        = field(default_factory=list)


# ── MemoryManager ──────────────────────────────────────────────────────────────
class MemoryManager:
    """
    Manages the memory and target regions of NexusFlow.

    Memory region  — shared knowledge, not project-specific.
    Target region  — per-project goals, progress, artifacts.
    """

    def __init__(self):
        _MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        _TARGETS_DIR.mkdir(parents=True, exist_ok=True)
        logger.debug("[MemoryManager] Initialised. Memory: %s | Targets: %s",
                     _MEMORY_DIR, _TARGETS_DIR)

    # ── Memory region ─────────────────────────────────────────────────────────
    @property
    def memory_dir(self) -> Path:
        return _MEMORY_DIR

    def get_memory_path(self, *subpath: str) -> Path:
        """Get an absolute path inside the memory region. Creates parent dirs."""
        p = _MEMORY_DIR
        for part in subpath:
            p = p / part
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write_memory(self, key: str, data: Any, subdir: str = "general") -> Path:
        """Write arbitrary JSON data to memory region."""
        path = self.get_memory_path(subdir, f"{key}.json")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.debug("[MemoryManager] Wrote memory: %s", path.name)
        return path

    def read_memory(self, key: str, subdir: str = "general") -> Optional[Any]:
        """Read JSON data from memory region. Returns None if not found."""
        path = _MEMORY_DIR / subdir / f"{key}.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning("[MemoryManager] Failed to read %s: %s", path, e)
            return None

    def list_memory_keys(self, subdir: str = "general") -> List[str]:
        """List all keys stored in a memory subdir."""
        d = _MEMORY_DIR / subdir
        if not d.exists():
            return []
        return [f.stem for f in d.glob("*.json")]

    # ── Target region ──────────────────────────────────────────────────────────
    def get_project_dir(self, project_id: str) -> Path:
        """Get the root directory for a project. Creates if needed."""
        d = _TARGETS_DIR / project_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def set_goal(self, project_id: str, title: str, objective: str,
                 constraints: Optional[List[str]] = None,
                 success_criteria: Optional[List[str]] = None,
                 tags: Optional[List[str]] = None) -> ProjectGoal:
        """
        Set the goal for a project. Goals are immutable once written.
        To update, use revise_goal() which preserves history.
        """
        existing = self.get_goal(project_id)
        if existing:
            logger.warning("[MemoryManager] Goal already exists for %s. Use revise_goal().", project_id)
            return existing

        goal = ProjectGoal(
            project_id=project_id, title=title, objective=objective,
            constraints=constraints or [], success_criteria=success_criteria or [],
            tags=tags or [],
        )
        path = self.get_project_dir(project_id) / "goal.json"
        path.write_text(json.dumps(asdict(goal), ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("[MemoryManager] Goal set for project: %s — %s", project_id, title)
        return goal

    def revise_goal(self, project_id: str, new_objective: str, reason: str = "") -> Optional[ProjectGoal]:
        """
        Revise an existing goal while preserving the revision history.
        Original objective is stored in revision_history, never deleted.
        """
        goal = self.get_goal(project_id)
        if not goal:
            logger.error("[MemoryManager] Cannot revise: no goal for project %s", project_id)
            return None

        # Archive old objective
        revision = {
            "objective": goal.objective,
            "revised_at": time.time(),
            "reason": reason,
        }
        goal.revision_history.append(revision)
        goal.objective = new_objective

        path = self.get_project_dir(project_id) / "goal.json"
        path.write_text(json.dumps(asdict(goal), ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("[MemoryManager] Goal revised for project %s (revision #%d)",
                    project_id, len(goal.revision_history))
        return goal

    def get_goal(self, project_id: str) -> Optional[ProjectGoal]:
        """Load the goal for a project."""
        path = _TARGETS_DIR / project_id / "goal.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return ProjectGoal(**data)
        except Exception as e:
            logger.warning("[MemoryManager] Failed to load goal for %s: %s", project_id, e)
            return None

    def update_progress(self, project_id: str,
                        completed_task: Optional[str] = None,
                        pending_task: Optional[str] = None,
                        blocker: Optional[str] = None,
                        note: Optional[str] = None,
                        status: Optional[str] = None) -> ProjectProgress:
        """Update project progress tracking."""
        progress = self.get_progress(project_id) or ProjectProgress(project_id=project_id)

        if completed_task:
            if completed_task not in progress.completed_tasks:
                progress.completed_tasks.append(completed_task)
            progress.pending_tasks = [t for t in progress.pending_tasks if t != completed_task]

        if pending_task and pending_task not in progress.pending_tasks:
            progress.pending_tasks.append(pending_task)

        if blocker and blocker not in progress.blockers:
            progress.blockers.append(blocker)

        if note:
            progress.notes.append(f"[{time.strftime('%Y-%m-%d %H:%M')}] {note}")

        if status:
            progress.status = status

        progress.last_updated = time.time()
        self._save_progress(project_id, progress)
        return progress

    def add_artifact(self, project_id: str, name: str, path: str, description: str = "") -> ProjectProgress:
        """Register a generated file as an artifact of this project."""
        progress = self.get_progress(project_id) or ProjectProgress(project_id=project_id)
        fpath = Path(path)
        size_kb = round(fpath.stat().st_size / 1024, 1) if fpath.exists() else 0

        artifact = {
            "name":        name,
            "path":        str(fpath.resolve()),
            "description": description,
            "created_at":  time.time(),
            "size_kb":     size_kb,
        }
        # Avoid duplicate by name
        progress.artifacts = [a for a in progress.artifacts if a.get("name") != name]
        progress.artifacts.append(artifact)
        progress.last_updated = time.time()
        self._save_progress(project_id, progress)
        return progress

    def get_progress(self, project_id: str) -> Optional[ProjectProgress]:
        """Load the progress record for a project."""
        path = _TARGETS_DIR / project_id / "progress.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return ProjectProgress(**data)
        except Exception as e:
            logger.warning("[MemoryManager] Failed to load progress for %s: %s", project_id, e)
            return None

    def list_projects(self) -> List[Dict]:
        """List all projects with summary info."""
        projects = []
        for d in sorted(_TARGETS_DIR.iterdir()):
            if not d.is_dir():
                continue
            goal     = self.get_goal(d.name)
            progress = self.get_progress(d.name)
            projects.append({
                "project_id": d.name,
                "title":      goal.title if goal else d.name,
                "status":     progress.status if progress else "unknown",
                "artifacts":  len(progress.artifacts) if progress else 0,
                "last_updated": progress.last_updated if progress else None,
            })
        return projects

    def get_project_summary(self, project_id: str) -> str:
        """Format a human-readable project summary."""
        goal     = self.get_goal(project_id)
        progress = self.get_progress(project_id)

        if not goal and not progress:
            return f"No data found for project: {project_id}"

        lines = [
            "═" * 60,
            f"PROJECT: {goal.title if goal else project_id}",
            f"ID: {project_id}",
            "═" * 60,
        ]

        if goal:
            lines += [
                f"🎯 Objective: {goal.objective}",
                f"🏷️  Tags: {', '.join(goal.tags) or 'none'}",
            ]
            if goal.constraints:
                lines += ["", "📋 Constraints:"]
                lines += [f"   • {c}" for c in goal.constraints]
            if goal.success_criteria:
                lines += ["", "✅ Success Criteria:"]
                lines += [f"   • {s}" for s in goal.success_criteria]

        if progress:
            lines += [
                "",
                f"📊 Status: {progress.status.upper()}",
                f"   Completed tasks: {len(progress.completed_tasks)}",
                f"   Pending tasks:   {len(progress.pending_tasks)}",
                f"   Artifacts:       {len(progress.artifacts)}",
                f"   Last updated:    {time.strftime('%Y-%m-%d %H:%M', time.localtime(progress.last_updated))}",
            ]
            if progress.artifacts:
                lines += ["", "📁 Artifacts:"]
                for a in progress.artifacts:
                    lines.append(f"   • {a['name']} ({a['size_kb']} KB) — {a.get('description','')}")
            if progress.blockers:
                lines += ["", "⚠️  Blockers:"]
                lines += [f"   • {b}" for b in progress.blockers]

        lines.append("═" * 60)
        return "\n".join(lines)

    # ── Private ────────────────────────────────────────────────────────────────
    def _save_progress(self, project_id: str, progress: ProjectProgress):
        path = self.get_project_dir(project_id) / "progress.json"
        path.write_text(json.dumps(asdict(progress), ensure_ascii=False, indent=2), encoding="utf-8")


# ── Singleton ──────────────────────────────────────────────────────────────────
_memory_manager: Optional[MemoryManager] = None

def get_memory_manager() -> MemoryManager:
    global _memory_manager
    if _memory_manager is None:
        _memory_manager = MemoryManager()
    return _memory_manager


# ── Agent-callable functions ───────────────────────────────────────────────────

def get_project_info(project_id: str) -> str:
    """
    Get the full summary of a project: goal, progress, and artifacts.

    Parameters:
        project_id: The project identifier (e.g., "news_report_daily")
    """
    try:
        return get_memory_manager().get_project_summary(project_id)
    except Exception as e:
        return f"Failed to get project info: {e}"


def save_project_artifact(project_id: str, artifact_name: str,
                           artifact_path: str, description: str = "") -> str:
    """
    Register a generated file as an artifact in the project's target region.

    Call this after successfully creating any output file that should be tracked.

    Parameters:
        project_id:    Project identifier
        artifact_name: Short display name for the artifact
        artifact_path: Absolute path to the generated file
        description:   Brief description of what the artifact contains
    """
    try:
        get_memory_manager().add_artifact(project_id, artifact_name, artifact_path, description)
        return f"✅ Artifact '{artifact_name}' registered for project '{project_id}'"
    except Exception as e:
        return f"Failed to save artifact: {e}"


def list_all_projects() -> str:
    """
    List all projects in the target region with their status and artifact counts.
    """
    try:
        projects = get_memory_manager().list_projects()
        if not projects:
            return "No projects found in the target region."
        lines = ["📂 ALL PROJECTS", "─" * 50]
        for p in projects:
            status_icon = {"active":"🟢","completed":"✅","paused":"⏸️","failed":"❌"}.get(
                p["status"], "⚪")
            lines.append(
                f"{status_icon} {p['title']} [{p['project_id']}] — "
                f"{p['status']} | {p['artifacts']} artifact(s)"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Failed to list projects: {e}"


# ── Memory tools list ──────────────────────────────────────────────────────────
memory_tools = [get_project_info, save_project_artifact, list_all_projects]
