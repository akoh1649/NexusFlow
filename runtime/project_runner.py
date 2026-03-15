"""
ProjectRunner — Executes a published project in complete isolation.

Design principles (Directive 7 — Build/Runtime Separation):
  • READS build/config.json and build/plan.json (NEVER modifies build/)
  • WRITES all outputs to runtime/run_<timestamp>/output/
  • If execution fails, build/ is NEVER corrupted
  • Each run is fully isolated from previous runs

File Reuse support:
  • When reuse_last_outputs=True on project, prior run outputs are copied
    into run_<ts>/input_refs/ and exposed to the agent as context.
  • The goal prompt is augmented with a reference to these files.
"""

import asyncio
import logging
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


class ProjectRunner:
    """
    Executes a single project run in isolation.
    Never modifies build/ — only writes to runtime/run_<ts>/output/
    """

    def __init__(
        self,
        project_id:      str,
        emit_callback:   Optional[Callable[[Dict], None]] = None,
        reuse_run_id:    Optional[str]  = None,   # carry files from this specific run
        reuse_file_names: Optional[List[str]] = None,  # None = all files
    ):
        self.project_id       = project_id
        self._emit            = emit_callback or (lambda evt: None)
        self.reuse_run_id     = reuse_run_id
        self.reuse_file_names = reuse_file_names

    async def run(self) -> Dict[str, Any]:
        """Execute the project. Returns run result dict."""
        from runtime.project_store import get_project_store
        store = get_project_store()

        project = store.get(self.project_id)
        if not project:
            return {"success": False,
                    "error": f"Project '{self.project_id}' not found",
                    "run_id": "", "output_files": [], "elapsed_s": 0}

        if project.status not in ("active", "running"):
            return {"success": False,
                    "error": f"Project status is '{project.status}', expected 'active'",
                    "run_id": "", "output_files": [], "elapsed_s": 0}

        run_id     = store.record_run_start(self.project_id)
        output_dir = store.get_run_output_dir(self.project_id, run_id)

        self._emit({
            "event":      "project_run_start",
            "project_id": self.project_id,
            "run_id":     run_id,
            "title":      project.title,
        })

        t0 = time.time()
        reused_files: List[str] = []

        try:
            config       = store.get_build_config(self.project_id)
            goal         = config.get("goal") if config else project.goal
            model_config = config.get("model_config", {}) if config else project.model_config

            if not goal:
                raise ValueError("Project has no goal defined.")

            # ── File reuse: copy prior run outputs into input_refs/ ────────────
            reuse_source = self.reuse_run_id
            if not reuse_source and project.reuse_last_outputs:
                # Auto-pick the latest successful run
                runs = store.list_runs(self.project_id)
                for r in runs:
                    if r.get("success") and r.get("run_id") != run_id:
                        reuse_source = r["run_id"]
                        break

            if reuse_source:
                reused_files = store.prepare_reuse_inputs(
                    self.project_id, run_id, reuse_source, self.reuse_file_names
                )
                if reused_files:
                    file_list = "\n".join(f"  - {Path(f).name}" for f in reused_files)
                    goal = (
                        f"{goal}\n\n"
                        f"[上次运行的输出文件已复用，位于 input_refs/ 目录：\n{file_list}]\n"
                        f"可在任务中直接读取这些文件作为输入。"
                    )
                    self._emit({
                        "event":        "project_files_reused",
                        "project_id":   self.project_id,
                        "run_id":       run_id,
                        "reused_count": len(reused_files),
                        "source_run":   reuse_source,
                    })

            # ── Also attach build/inputs if any ───────────────────────────────
            build_inputs = store.get_build_inputs(self.project_id)
            if build_inputs:
                names = [f["name"] for f in build_inputs]
                goal += f"\n\n[项目绑定的固定输入文件：{', '.join(names)}，位于 build/inputs/ 目录]"

            # ── Execute agent ─────────────────────────────────────────────────
            input_refs_dir = str(store.get_run_input_dir(self.project_id, run_id) or "")

            output_files = await asyncio.to_thread(
                self._run_agent_sync, goal, model_config,
                str(output_dir), input_refs_dir
            )

            elapsed = time.time() - t0
            store.record_run_end(
                self.project_id, run_id,
                success=True,
                output_files=[str(f) for f in output_files],
                reused_files=reused_files,
            )

            self._emit({
                "event":        "project_run_done",
                "project_id":   self.project_id,
                "run_id":       run_id,
                "success":      True,
                "output_files": [str(f) for f in output_files],
                "reused_files": reused_files,
                "elapsed_s":    round(elapsed, 1),
            })

            return {
                "success": True, "run_id": run_id,
                "output_files": [str(f) for f in output_files],
                "reused_files": reused_files,
                "error": "", "elapsed_s": round(elapsed, 1),
            }

        except Exception as e:
            elapsed   = time.time() - t0
            error_msg = str(e)
            logger.error("[ProjectRunner] Run failed for %s: %s", self.project_id, error_msg)
            store.record_run_end(
                self.project_id, run_id,
                success=False, error=error_msg,
                reused_files=reused_files,
            )
            self._emit({
                "event":      "project_run_error",
                "project_id": self.project_id,
                "run_id":     run_id,
                "error":      error_msg,
                "elapsed_s":  round(elapsed, 1),
            })
            return {
                "success": False, "run_id": run_id,
                "output_files": [], "error": error_msg,
                "elapsed_s": round(elapsed, 1),
            }

    def _run_agent_sync(
        self,
        goal:            str,
        model_config:    Dict,
        output_dir:      str,
        input_refs_dir:  str = "",
    ) -> List[Path]:
        import os
        os.environ["SWUFE_OUTPUT_DIR"]     = output_dir
        if input_refs_dir:
            os.environ["SWUFE_INPUT_DIR"]  = input_refs_dir

        try:
            # Apply model config to modes
            try:
                from modes.agent.config import apply_model_config
                apply_model_config(model_config)
            except ImportError:
                import core.ModelConfig as MC
                if model_config.get("coordinator"):
                    MC.COORDINATOR_MODEL = model_config["coordinator"]
                if model_config.get("manager"):
                    MC.MANAGER_MODEL = model_config["manager"]
                if model_config.get("worker"):
                    MC.WORKER_MODEL = model_config["worker"]

            from modes.agent.executor import run_agent_system
            run_agent_system(goal, [], mode="code")

            output_path = Path(output_dir)
            return [f for f in output_path.rglob("*") if f.is_file()]

        except Exception:
            raise
        finally:
            os.environ.pop("SWUFE_OUTPUT_DIR", None)
            os.environ.pop("SWUFE_INPUT_DIR", None)
