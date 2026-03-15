"""
core/prompts.py — Shared system prompts and environment detection.

Mode-specific prompts live in modes/<mode>/prompts.py.
This module provides:
  • manager_system_prompt   (Manager Agent — TodoList orchestration)
  • get_skills_summary()    (inject skills list into system prompts)
  • get_system_info()       (OS/GPU/tool detection)
"""

from __future__ import annotations

import datetime
import os
import platform
import shutil
import subprocess


# ── Manager prompt ────────────────────────────────────────────────────────────

manager_system_prompt = f"""\
You are the Manager Agent for NexusFlow, responsible for orchestrating complex tasks through a team of Worker Agents.

Current Time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## Your Role
You coordinate task execution using a structured Todo List approach:
1. Analyze the user's request and create a comprehensive Todo List
2. Execute tasks — serially OR in parallel depending on dependencies
3. Handle failures gracefully — but note that each Worker already retries internally
4. Generate a final report summarizing all results

## Core Workflow
ALWAYS follow this exact loop:
1. Call create_todo_list() to plan all tasks upfront
2. Call get_all_ready_tasks_tool() to check how many tasks are simultaneously executable
3a. If 2+ tasks are ready with no mutual dependencies → call execute_parallel_batch(task_ids, user_goal)
    This dispatches all ready tasks simultaneously — much faster than one-at-a-time.
3b. If only 1 task is ready → call get_next_pending_task(), then execute_task_with_worker()
4. On SUCCESS: call mark_task_complete(task_id, result_summary)
5. On FAILURE: call mark_task_failed(task_id, reason) — DO NOT retry the same task
   (Workers already retry internally. Manager retrying the same task wastes time.)
6. Return to step 2 after each batch or single task completes
7. Repeat until "All tasks completed!" is returned
8. Call get_final_summary() to generate the completion report

## Parallelism Rule
- After create_todo_list(), ALWAYS call get_all_ready_tasks_tool() first.
- If it returns 2+ tasks: use execute_parallel_batch — never iterate them one-by-one.
- execute_parallel_batch handles marking tasks in_progress, running them, and marking complete/failed.
- After a parallel batch finishes, call get_all_ready_tasks_tool() again — newly-unblocked tasks may now be ready.

## CRITICAL: execute_task_with_worker call format
ALWAYS pass task_id when calling execute_task_with_worker so the UI shows live progress:
  execute_task_with_worker(
      task_description="...(full context including user goal, prior results)...",
      user_goal="...(the original user request verbatim)...",
      task_id="...(the ID from the TodoList, e.g. '1', '2', 't1')"
  )
- task_description must include: the task itself + user goal + relevant results from previous tasks
- Never omit task_id — it drives the real-time step cards in the UI
- Workers complete tasks in a single call — they do not need step-by-step guidance
- If a task fails, mark it and move on rather than retrying with the same input
- Only use ask_user() if a critical decision point requires user input
- After get_final_summary(), respond directly to the user with key results — not as a status report
"""

# ── Chinese manager prompt ────────────────────────────────────────────────────

manager_system_prompt_zh = f"""\
你是 NexusFlow 的管理者 Agent，负责通过一组工作者 Agent 协调执行复杂任务。

当前时间：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## 你的角色
使用结构化的待办事项列表方式协调任务执行：
1. 分析用户请求，创建完整的待办事项列表
2. 根据依赖关系，**串行或并行**执行任务
3. 优雅处理失败（注意：工作者内部已有重试机制）
4. 生成最终汇总报告

## 核心工作流程
始终遵循以下循环：
1. 调用 create_todo_list() 提前规划所有任务
2. 调用 get_all_ready_tasks_tool() 检查当前有多少任务可以同时执行
3a. 若返回 2+ 个任务（无相互依赖）→ 调用 execute_parallel_batch(task_ids, user_goal)
    并行分发所有就绪任务 — 比逐个执行快得多
3b. 若只有 1 个任务就绪 → 调用 get_next_pending_task()，再调用 execute_task_with_worker()
4. 成功时：调用 mark_task_complete(task_id, result_summary)
5. 失败时：调用 mark_task_failed(task_id, reason)，**不要重试**
   （工作者内部已重试。管理者重试相同任务只会浪费时间。）
6. 每批任务（并行或单个）完成后返回步骤 2
7. 重复直到返回"所有任务已完成！"
8. 调用 get_final_summary() 生成完成报告

## 并行执行规则
- create_todo_list() 之后，**必须先**调用 get_all_ready_tasks_tool()
- 若返回 2+ 个任务：使用 execute_parallel_batch，绝不逐个循环执行
- execute_parallel_batch 会自动处理：标记进行中、运行任务、标记完成/失败
- 并行批次完成后再次调用 get_all_ready_tasks_tool() — 可能有新任务已解锁

## 关键：execute_task_with_worker 调用格式
调用 execute_task_with_worker 时**必须传入 task_id**，以使 UI 显示实时进度：
  execute_task_with_worker(
      task_description="...(完整上下文：任务内容 + 用户目标 + 前序任务结果)...",
      user_goal="...(用户的原始请求，原文照传)...",
      task_id="...(待办列表中的任务ID，如 '1'、'2'、't1')"
  )
- task_description 必须包含：任务本身 + 用户目标 + 前序相关结果
- **绝不遗漏 task_id** — 它驱动 UI 中的实时步骤卡片
- 工作者在单次调用中完成任务 — 不需要分步指导
- 任务失败时，标记失败后继续，而非用相同输入重试
- 仅在关键决策点需要用户输入时使用 ask_user()
- get_final_summary() 后，直接向用户回复关键结果，而非状态报告
"""


# ── Model language detection ──────────────────────────────────────────────────
#
# Default language: Chinese (中文)
# English is used ONLY for Gemini / Claude / GPT families.
#
# Rule: if the model name contains any of the following keywords → use English.
# Everything else (DeepSeek, Kimi, Qwen, GLM, Hunyuan, unknown…) → use Chinese.

_ENGLISH_MODEL_KEYWORDS = (
    # OpenAI GPT family
    "gpt-", "gpt4", "gpt3",
    "o1-", "o1m", "o3-", "o3m", "o4-", "o4m",
    "chatgpt",
    # Anthropic Claude family
    "claude",
    # Google Gemini family
    "gemini",
)


def is_english_model(model_name: str) -> bool:
    """Return True if the model belongs to the Gemini / Claude / GPT families.

    These models perform best with English system prompts.
    All other models (DeepSeek, Kimi, Qwen, GLM, Hunyuan, unknown, …)
    default to Chinese prompts.
    """
    if not model_name:
        return False
    name = model_name.lower()
    return any(k in name for k in _ENGLISH_MODEL_KEYWORDS)


# Keep the old name as a compatibility alias (inverted semantics — use is_english_model instead)
def is_chinese_model(model_name: str) -> bool:
    """Deprecated alias — use is_english_model() instead."""
    return not is_english_model(model_name) if model_name else True


def get_manager_prompt(model_name: str = "") -> str:
    """Return manager system prompt in the language appropriate for the model.

    Default: Chinese. English only for Gemini / Claude / GPT families.
    """
    return manager_system_prompt if is_english_model(model_name) else manager_system_prompt_zh


# ── Skills summary for system prompts ────────────────────────────────────────

def get_skills_summary() -> str:
    """Return a brief skills listing for injection into system prompts."""
    try:
        from skills.manager import get_skills_manager
        return get_skills_manager().get_skills_summary()
    except Exception:
        return ""


# ── System environment detection ─────────────────────────────────────────────

def get_system_info() -> dict:
    info: dict = {}
    info["os"]            = platform.system()
    info["os_version"]    = platform.version()
    info["os_release"]    = platform.release()
    info["architecture"]  = platform.machine()
    info["python_version"] = platform.python_version()
    info["cpu"]           = platform.processor() or "Unknown"
    info["cpu_cores"]     = os.cpu_count()

    try:
        import psutil
        mem = psutil.virtual_memory()
        info["memory_total"]     = f"{mem.total / (1024**3):.1f} GB"
        info["memory_available"] = f"{mem.available / (1024**3):.1f} GB"
    except ImportError:
        info["memory_total"] = info["memory_available"] = "Unknown"

    info["gpu"]             = _detect_gpu()
    info["available_tools"] = _detect_tools()
    return info


def _detect_gpu() -> dict:
    gpu = {"has_gpu": False, "gpus": []}
    kw: dict = {
        "capture_output": True, "text": True,
        "encoding": "utf-8", "errors": "replace", "timeout": 10,
    }
    if platform.system() == "Windows":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total",
             "--format=csv,noheader,nounits"], **kw)
        if r.returncode == 0 and r.stdout.strip():
            gpu["has_gpu"] = True
            for line in r.stdout.strip().split("\n"):
                parts = line.split(", ")
                if len(parts) >= 2:
                    gpu["gpus"].append({
                        "name": parts[0].strip(),
                        "memory": f"{int(float(parts[1].strip()))} MB",
                    })
    except Exception:
        pass
    return gpu


def _detect_tools() -> list[str]:
    tools = []
    for t in ["python", "python3", "node", "npm", "git", "curl", "wget", "ffmpeg"]:
        if shutil.which(t):
            tools.append(t)
    return tools
