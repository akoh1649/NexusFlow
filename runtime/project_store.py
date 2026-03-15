"""
ProjectStore — persistent CRUD for project metadata.

Project lifecycle:
  draft → (publish) → active → (pause) → paused → (publish) → active
                                        → (delete) → [removed]

Storage:
  WorkDatabase/projects/{project_id}/
    project.json       — metadata (id, title, status, schedule, etc.)
    build/             — IMMUTABLE after publish
      plan.json        — planning agent output
      config.json      — agent/model config
      inputs/          — optional: user-attached files bound to this build
    runtime/           — mutable, never touches build/
      run_<ts>/        — isolated per run
        output/        — files produced by this run
        input_refs/    — symlinks or copies of reused files from prior runs
        logs/
        run_meta.json
"""

import json
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

_ROOT        = Path(__file__).resolve().parent.parent
_PROJECTS    = _ROOT / "WorkDatabase" / "projects"


@dataclass
class RunMeta:
    run_id:       str
    started_at:   float
    finished_at:  float        = 0.0
    success:      bool         = False
    output_files: List[str]    = field(default_factory=list)
    reused_files: List[str]    = field(default_factory=list)   # files carried from prior run
    error:        str          = ""
    interrupted:  bool         = False   # True if process died mid-run


@dataclass
class Project:
    id:             str
    title:          str
    goal:           str           = ""
    status:         str           = "draft"    # draft|active|paused|error|running
    schedule:       str           = ""         # cron expression or "manual"
    created_at:     float         = field(default_factory=time.time)
    updated_at:     float         = field(default_factory=time.time)
    published_at:   float         = 0.0
    last_run_at:    float         = 0.0
    next_run_at:    float         = 0.0
    run_count:      int           = 0
    success_count:  int           = 0
    plan_summary:   str           = ""
    build_version:  str           = "v1"
    build_hash:     str           = ""
    model_config:   Dict          = field(default_factory=dict)
    recent_outputs: List[Dict]    = field(default_factory=list)
    # New: carry-forward mode for file reuse
    reuse_last_outputs: bool      = False  # auto-pass last run's outputs to next run

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ProjectStore:
    """CRUD + lifecycle management for projects."""

    def __init__(self):
        _PROJECTS.mkdir(parents=True, exist_ok=True)

    # ── CRUD ───────────────────────────────────────────────────────────────────

    def create(self, title: str, goal: str = "", model_config: Dict = None) -> Project:
        p = Project(
            id=str(uuid.uuid4()),
            title=title,
            goal=goal,
            model_config=model_config or {},
        )
        self._save(p)
        return p

    def get(self, project_id: str) -> Optional[Project]:
        path = _PROJECTS / project_id / "project.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Fill in any fields added after creation (backward compat)
            defaults = {f.name: f.default if f.default is not dataclasses.MISSING
                        else f.default_factory()
                        for f in dataclasses.fields(Project)
                        if f.name not in data}
            data.update(defaults)
            return Project(**{k: v for k, v in data.items()
                              if k in {f.name for f in dataclasses.fields(Project)}})
        except Exception:
            return None

    def list_all(self) -> List[Project]:
        projects = []
        for d in sorted(_PROJECTS.iterdir(), key=lambda p: -p.stat().st_mtime):
            if d.is_dir():
                p = self.get(d.name)
                if p:
                    projects.append(p)
        return projects

    def update(self, project_id: str, **kwargs) -> Optional[Project]:
        p = self.get(project_id)
        if not p:
            return None
        for k, v in kwargs.items():
            if hasattr(p, k):
                setattr(p, k, v)
        p.updated_at = time.time()
        self._save(p)
        return p

    def delete(self, project_id: str) -> bool:
        d = _PROJECTS / project_id
        if d.exists():
            shutil.rmtree(d)
            return True
        return False

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def publish(self, project_id: str, plan: Dict = None) -> Optional[Project]:
        """
        Transition project to 'active'. Locks the build/ directory.
        After publish, build/ must never be modified (runtime reads it only).
        """
        p = self.get(project_id)
        if not p:
            return None

        build_dir = _PROJECTS / project_id / "build"
        build_dir.mkdir(parents=True, exist_ok=True)

        if plan:
            (build_dir / "plan.json").write_text(
                json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            p.plan_summary = plan.get("plan_summary", "")[:200]

        config_data = {
            "model_config": p.model_config,
            "goal":         p.goal,
            "title":        p.title,
            "published_at": time.time(),
        }
        (build_dir / "config.json").write_text(
            json.dumps(config_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        import hashlib
        h = hashlib.md5()
        for f in sorted(build_dir.rglob("*")):
            if f.is_file():
                h.update(f.read_bytes())
        p.build_hash    = h.hexdigest()[:8]
        p.build_version = f"v{p.run_count + 1}"
        p.status        = "active"
        p.published_at  = time.time()
        p.updated_at    = time.time()

        self._save(p)
        return p

    def pause(self, project_id: str) -> Optional[Project]:
        return self.update(project_id, status="paused")

    def record_run_start(self, project_id: str) -> Optional[str]:
        """Mark project as running and return a run_id."""
        p = self.get(project_id)
        if not p:
            return None
        # Ensure unique run_id even if called twice in the same second
        _ts = int(time.time() * 1000)   # millisecond precision
        run_id = f"run_{_ts}"
        run_dir = _PROJECTS / project_id / "runtime" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "run_meta.json").write_text(json.dumps({
            "run_id": run_id, "started_at": time.time(),
            "finished_at": 0, "success": False,
            "output_files": [], "reused_files": [], "error": "",
            "interrupted": False,
        }, indent=2))
        self.update(project_id, status="running")
        return run_id

    def record_run_end(self, project_id: str, run_id: str,
                       success: bool, output_files: List[str] = None,
                       reused_files: List[str] = None,
                       error: str = "") -> Optional[Project]:
        """Mark run as complete. Updates stats."""
        p = self.get(project_id)
        if not p:
            return None

        now = time.time()
        run_dir = _PROJECTS / project_id / "runtime" / run_id
        meta_path = run_dir / "run_meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta.update(
                finished_at=now, success=success, error=error,
                output_files=output_files or [],
                reused_files=reused_files or [],
                interrupted=False,
            )
            meta_path.write_text(json.dumps(meta, indent=2))

        recent = [{"name": Path(f).name, "path": f} for f in (output_files or [])[-5:]]

        p.last_run_at    = now
        p.run_count     += 1
        if success:
            p.success_count += 1
        p.status        = "active" if success else "error"
        p.recent_outputs = recent
        p.updated_at    = now
        self._save(p)
        return p

    # ── Run History ───────────────────────────────────────────────────────────

    def list_runs(self, project_id: str) -> List[Dict]:
        """List all runs for a project, newest first."""
        runtime_dir = _PROJECTS / project_id / "runtime"
        if not runtime_dir.exists():
            return []
        runs = []
        for run_dir in sorted(runtime_dir.iterdir(),
                               key=lambda d: d.stat().st_mtime, reverse=True):
            if run_dir.is_dir() and run_dir.name.startswith("run_"):
                meta_path = run_dir / "run_meta.json"
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8")) \
                           if meta_path.exists() else {}
                    meta["run_id"] = meta.get("run_id", run_dir.name)
                    # Enumerate output files
                    output_dir = run_dir / "output"
                    meta["files"] = []
                    if output_dir.exists():
                        for f in sorted(output_dir.rglob("*"),
                                        key=lambda x: x.stat().st_mtime, reverse=True):
                            if f.is_file():
                                rel = str(f.relative_to(_PROJECTS / project_id))
                                meta["files"].append({
                                    "name":     f.name,
                                    "path":     rel,
                                    "size":     f.stat().st_size,
                                    "modified": f.stat().st_mtime,
                                    "ext":      f.suffix.lower(),
                                })
                    runs.append(meta)
                except Exception:
                    pass
        return runs

    def get_latest_run_outputs(self, project_id: str) -> List[Dict]:
        """Return output files from the most recent successful run."""
        runs = self.list_runs(project_id)
        for run in runs:
            if run.get("success") and run.get("files"):
                return run["files"]
        return []

    # ── File Reuse ────────────────────────────────────────────────────────────

    def prepare_reuse_inputs(self, project_id: str,
                              run_id: str,
                              source_run_id: str,
                              file_names: List[str] = None) -> List[str]:
        """
        Copy output files from source_run into run_id/input_refs/.
        Returns list of absolute paths of copied files.
        If file_names is None, copies all output files from source_run.
        """
        source_output = _PROJECTS / project_id / "runtime" / source_run_id / "output"
        dest_dir = _PROJECTS / project_id / "runtime" / run_id / "input_refs"
        dest_dir.mkdir(parents=True, exist_ok=True)

        copied = []
        if not source_output.exists():
            return copied

        for f in source_output.rglob("*"):
            if f.is_file():
                if file_names is None or f.name in file_names:
                    dest = dest_dir / f.name
                    shutil.copy2(f, dest)
                    copied.append(str(dest))
        return copied

    # ── Attach Build Inputs ───────────────────────────────────────────────────

    def attach_build_input(self, project_id: str,
                            src_path: str, filename: str = None) -> str:
        """
        Copy a file into build/inputs/ — bound to this build version.
        Returns relative path inside project dir.
        """
        build_inputs = _PROJECTS / project_id / "build" / "inputs"
        build_inputs.mkdir(parents=True, exist_ok=True)
        src = Path(src_path)
        name = filename or src.name
        dest = build_inputs / name
        shutil.copy2(src, dest)
        return str(dest.relative_to(_PROJECTS / project_id))

    def get_build_inputs(self, project_id: str) -> List[Dict]:
        """List files attached to the current build."""
        build_inputs = _PROJECTS / project_id / "build" / "inputs"
        if not build_inputs.exists():
            return []
        return [
            {
                "name":     f.name,
                "path":     str(f.relative_to(_PROJECTS / project_id)),
                "size":     f.stat().st_size,
                "modified": f.stat().st_mtime,
            }
            for f in sorted(build_inputs.iterdir())
            if f.is_file()
        ]

    # ── Startup Recovery ──────────────────────────────────────────────────────

    def recover_stuck_runs(self) -> List[str]:
        """
        Called on server startup. Finds projects stuck in 'running' status
        (server was killed mid-run) and marks them as interrupted/error.
        Returns list of recovered project IDs.
        """
        recovered = []
        for project in self.list_all():
            if project.status == "running":
                # Find the most recent run without a finished_at
                runs = self.list_runs(project.id)
                for run in runs:
                    if not run.get("finished_at") or run.get("finished_at", 0) == 0:
                        # Mark as interrupted
                        run_dir = _PROJECTS / project.id / "runtime" / run["run_id"]
                        meta_path = run_dir / "run_meta.json"
                        if meta_path.exists():
                            meta = json.loads(meta_path.read_text(encoding="utf-8"))
                            meta.update(
                                finished_at=time.time(),
                                success=False,
                                interrupted=True,
                                error="服务重启，运行被中断",
                            )
                            meta_path.write_text(json.dumps(meta, indent=2))
                        break

                self.update(project.id, status="error")
                recovered.append(project.id)
        return recovered

    # ── Build Config Accessors ─────────────────────────────────────────────────

    def get_build_config(self, project_id: str) -> Optional[Dict]:
        config_path = _PROJECTS / project_id / "build" / "config.json"
        if not config_path.exists():
            return None
        return json.loads(config_path.read_text(encoding="utf-8"))

    def get_build_plan(self, project_id: str) -> Optional[Dict]:
        plan_path = _PROJECTS / project_id / "build" / "plan.json"
        if not plan_path.exists():
            return None
        return json.loads(plan_path.read_text(encoding="utf-8"))

    def get_run_output_dir(self, project_id: str, run_id: str) -> Path:
        d = _PROJECTS / project_id / "runtime" / run_id / "output"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def get_run_input_dir(self, project_id: str, run_id: str) -> Optional[Path]:
        """Returns input_refs dir for a run (may not exist)."""
        d = _PROJECTS / project_id / "runtime" / run_id / "input_refs"
        return d if d.exists() else None

    # ── Private ────────────────────────────────────────────────────────────────

    def _save(self, project: Project):
        d = _PROJECTS / project.id
        d.mkdir(parents=True, exist_ok=True)
        (d / "project.json").write_text(
            json.dumps(project.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


import dataclasses

# Singleton
_store: Optional[ProjectStore] = None

def get_project_store() -> ProjectStore:
    global _store
    if _store is None:
        _store = ProjectStore()
    return _store
