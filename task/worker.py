"""
task/worker.py — Worker Agent execution.

execute_task_with_worker() creates a Worker Agent with the appropriate
system prompt for the current execution mode and runs a single task.

Imported by each mode's executor — NOT a shared global.
The worker_model, worker_parameter, and get_worker_prompt are passed in
by the calling mode so this module has zero mode-specific global state.
"""

from __future__ import annotations

import asyncio
import time
import traceback
from typing import Callable, Tuple

import core.logger as logger
from config.provider import create_agent


async def execute_task_with_worker(
    task_description: str,
    user_goal: str = "",
    retry_info: str = "",
    worker_model: str = None,
    worker_parameter: dict = None,
    worker_tools: list = None,
    worker_system_prompt: str = "",
    stop_checker: Callable[[], bool] = None,
    stop_exception_cls=None,
    register_task_fn: Callable = None,
) -> Tuple[bool, str]:
    """
    Execute a single task using a Worker Agent.

    Parameters
    ----------
    task_description : str
        Clear, specific task description.
    user_goal : str
        Broader context / ultimate objective.
    retry_info : str
        Details of previous failed attempts (for retries).
    worker_model : str
        Model name for the worker.
    worker_parameter : dict
        Model parameters (temperature, max_tokens, …).
    worker_tools : list
        pydantic_ai tool list for the worker.
    worker_system_prompt : str
        System prompt for the worker.
    stop_checker : callable
        Returns True if stop has been requested.
    stop_exception_cls : type
        Exception class to raise on stop (e.g. StopRequested).
    register_task_fn : callable
        Called with (asyncio.Task, loop) to enable live cancellation.

    Returns
    -------
    (success: bool, output: str)
    """
    if worker_model is None:
        # Fallback to agent config model when called without an explicit model
        try:
            from modes.agent import config as _ac
            worker_model = _ac.WORKER_MODEL
        except Exception:
            worker_model = ""
    if worker_parameter is None:
        worker_parameter = {"temperature": 1.0, "max_tokens": 32768}
    if worker_tools is None:
        worker_tools = []

    worker_agent = create_agent(
        worker_model, worker_parameter, worker_tools, worker_system_prompt
    )

    prompt = (
        f"[User's Ultimate Goal]\n{user_goal}\n\n"
        f"[Current Task]\nPlease execute the following task:\n\n{task_description}"
    )
    if retry_info:
        prompt += (
            f"\n\nThis is a retry attempt. Previous failure details:\n{retry_info}\n"
            "Please try an alternative approach to complete the task."
        )

    try:
        logger.info("=" * 50)
        logger.info("Worker Agent 开始执行任务...")
        logger.info(f"当前任务: {task_description}")
        if retry_info:
            logger.info(f"重试信息: {retry_info}")
        logger.info("=" * 50)

        if stop_checker and stop_checker():
            if stop_exception_cls:
                raise stop_exception_cls("Stop requested before worker task")

        start = time.time()

        loop = asyncio.get_event_loop()
        agent_task = asyncio.ensure_future(worker_agent.run(prompt))

        if register_task_fn:
            register_task_fn(agent_task, loop)

        try:
            result = await agent_task
        except asyncio.CancelledError:
            # Cancel the underlying ensure_future task so it does not
            # continue running as a zombie after asyncio.wait_for times out.
            # Without this, thinking models (KIMI 2.5, DeepSeek-Reasoner) keep
            # their HTTP streams alive after every STALL_TIMEOUT expiry, quickly
            # saturating the event loop and stacking the on-time swarm.
            if not agent_task.done():
                agent_task.cancel()
                try:
                    await agent_task
                except (asyncio.CancelledError, Exception):
                    pass
            if stop_exception_cls:
                raise stop_exception_cls("Worker Agent cancelled by stop signal")
            raise
        finally:
            # Belt-and-suspenders: if any other exception path leaves the task
            # pending (e.g. GeneratorExit), make sure it is cleaned up.
            if not agent_task.done():
                agent_task.cancel()
                try:
                    await agent_task
                except (asyncio.CancelledError, Exception):
                    pass

        elapsed = time.time() - start
        logger.info(f"[DEBUG] worker_agent.run() 完成，耗时 {elapsed:.2f} 秒")

        output = result.output
        first_line = output.strip().split("\n")[0].upper() if output.strip() else ""

        if first_line.startswith("FAILED:") or first_line.startswith("FAILED："):
            return False, output
        if first_line.startswith("SUCCESS:") or first_line.startswith("SUCCESS："):
            success = True
        elif output.upper().startswith("ERROR:") or "执行异常" in output:
            return False, output
        else:
            success = True

        # Issue 3B: Auto-save newly generated code files to the toolset library
        # so they can be discovered and reused in future tasks.
        if success:
            try:
                await _auto_save_code_to_toolset(task_description)
            except Exception as _ae:
                logger.debug(f"[auto-save] skipped: {_ae}")

        return success, output

    except Exception as e:
        msg = f"执行异常: {str(e)}"
        logger.error(f"❌ {msg}")
        logger.error(f"异常详情:\n{traceback.format_exc()}")
        return False, msg


async def _auto_save_code_to_toolset(task_description: str):
    """
    Issue 3B: Scan the current task directory for .py/.sh files and save any
    new/unique ones to the ToolsetManager for future reuse.
    Only saves files that are not already in the toolset (similarity < 0.80).
    """
    from pathlib import Path as _P
    from tools.worker_tools import _get_base_dir

    task_dir = _get_base_dir()
    if not task_dir or not task_dir.exists():
        return

    try:
        from toolset.manager import get_toolset_manager
        tm = get_toolset_manager()
    except Exception:
        return

    saved = []
    for code_file in list(task_dir.glob("*.py")) + list(task_dir.glob("*.sh")):
        try:
            code = code_file.read_text(encoding="utf-8", errors="replace")
            if len(code.strip()) < 50:          # skip trivial/empty files
                continue
            if len(code) > 60_000:              # skip huge generated outputs
                continue

            # Check similarity — don't save near-duplicates
            matches = tm.search_tools(task_description, top_k=1, min_similarity=0.80)
            if matches and matches[0].similarity >= 0.80:
                logger.debug(f"[auto-save] skip {code_file.name} — similar to '{matches[0].tool.name}'")
                continue

            lang = "bash" if code_file.suffix == ".sh" else "python"
            record = tm.save_tool(
                name=code_file.stem[:40],
                description=f"Auto-saved: {task_description[:100]}",
                code=code,
                language=lang,
                tags=["auto-saved", "agent-generated"],
            )
            saved.append(record.name)
            logger.info(f"[auto-save] 💾 {code_file.name} → toolset (id={record.id[:8]})")
        except Exception as _fe:
            logger.debug(f"[auto-save] error on {code_file.name}: {_fe}")

    if saved:
        logger.info(f"[auto-save] Saved {len(saved)} tool(s): {saved}")

