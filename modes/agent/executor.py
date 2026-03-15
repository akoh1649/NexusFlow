"""
modes/agent/executor.py — Agent mode execution engine.

Implements:
  • Stop/cancel mechanism (thread-safe)
  • Coordinator → Manager → Worker 3-tier orchestration
  • run_agent_system() — main entry point
  • _build_user_message() — file injection helper
"""

from __future__ import annotations

import asyncio
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

import core.logger as logger
from config.provider import create_agent
from core.prompts import manager_system_prompt, get_manager_prompt
from task.task_manager import task_manager

# ── Stop state — per-module (not shared globally) ────────────────────────────
_STOP_EVENT   = threading.Event()
_current_task: Optional[asyncio.Task] = None
_current_loop: Optional[asyncio.AbstractEventLoop] = None
_task_lock    = threading.Lock()


class StopRequested(BaseException):
    """Raised on user stop — inherits BaseException so it escapes except Exception."""


def register_agent_task(task: asyncio.Task,
                        loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    global _current_task, _current_loop
    with _task_lock:
        _current_task = task
        if loop:
            _current_loop = loop


def _cancel_current_task() -> None:
    global _current_task, _current_loop
    with _task_lock:
        task = _current_task
        loop = _current_loop
        _current_task = None
    if task and not task.done() and loop and loop.is_running():
        loop.call_soon_threadsafe(task.cancel)


def request_stop() -> None:
    _STOP_EVENT.set()
    _cancel_current_task()


def clear_stop() -> None:
    _STOP_EVENT.clear()


def is_stop_requested() -> bool:
    return _STOP_EVENT.is_set()


# ── Cancellable coroutine wrapper ─────────────────────────────────────────────

async def _run_cancellable(coro, loop):
    task = asyncio.ensure_future(coro)
    register_agent_task(task, loop)
    try:
        return await task
    finally:
        with _task_lock:
            global _current_task
            if _current_task is task:
                _current_task = None


# ── Manager execution ─────────────────────────────────────────────────────────

async def execute_task_with_manager(
    user_input: str,
    continue_from_previous: bool = False,
    manager_model: str = None,
    manager_parameter: dict = None,
    manager_tools: list = None,
) -> str:
    """
    Run the Manager Agent to plan and execute tasks via Worker Agents.
    All LLM calls are wrapped in cancellable tasks.
    """
    if manager_model is None:
        from modes.agent import config as _ac
        manager_model = _ac.MANAGER_MODEL
    if manager_parameter is None:
        manager_parameter = {"temperature": 1.0, "max_tokens": 32768}
    if manager_tools is None:
        manager_tools = []

    loop = asyncio.get_running_loop()
    manager_agent = create_agent(
        manager_model, manager_parameter, manager_tools, get_manager_prompt(manager_model)
    )

    if is_stop_requested():
        raise StopRequested("Stop requested before planning")

    if not continue_from_previous:
        logger.info("📌 当前步骤: 创建 Todo List")
        planning_prompt = f"""You are a professional Task Planner. Decompose the user's request into a precise, executable task list.

User Request: {user_input}

PLANNING PRINCIPLES:

1. DECOMPOSE INTELLIGENTLY — Break into atomic subtasks, each completable by one Worker in one LLM call.
   Neither too coarse (ambiguous) nor too fine (trivial).

2. SEQUENCE BY DEPENDENCY — Tasks that depend on another's output come after it. Independent tasks
   can run at the same priority level (parallel execution).

3. WRITE PRECISE TASK DESCRIPTIONS. Each task MUST include:
   - WHAT to do (the operation, e.g. "Load and profile", "Generate charts", "Write report")
   - ON WHAT (specific file names or data sources)
   - WHAT to produce (exact output file name in WorkDatabase/, e.g. "Output: WorkDatabase/report.md")
   - Success criterion (what constitutes "done")

4. COVER THE FULL OUTCOME:
   - Data analysis → ends with a written report, not just statistics
   - Test generation → ends with running tests and reporting coverage
   - Code review → ends with a prioritized findings document
   - Always end with a synthesis/final-deliverable task

5. EXAMPLES OF GOOD TASK DESCRIPTIONS:
   ✅ "Load data.csv using pandas. Detect encoding, compute shape/dtypes/null counts/statistics.
      Output: WorkDatabase/data_profile.md"
   ✅ "Generate correlation heatmap and histograms for numeric columns from task 1.
      Save to WorkDatabase/charts/. Output: 4 PNG files."
   ✅ "Write final report combining all findings. Include executive summary, key findings with
      statistics, chart references, and recommendations. Output: WorkDatabase/final_report.md"

   ❌ BAD: "Analyze the data" (too vague — what analysis? what output?)
   ❌ BAD: "Process files" (no specifics)

Use the create_todo_list tool to generate the task list now.
"""
    else:
        logger.info("📌 当前步骤: 基于用户反馈调整任务")
        current_todo = task_manager.get_todo_list()
        planning_prompt = f"""You are a professional Task Planner. The user has provided feedback or new requirements.
Create an updated task list that addresses the user's needs efficiently.

Current Task List Status:
{current_todo}

User's New Requirements/Feedback: {user_input}

REVISION PRINCIPLES:
1. PRESERVE COMPLETED WORK — Don't re-plan finished tasks unless user explicitly asks.
2. IDENTIFY WHAT CHANGED — Is this adding requirements, modifying existing ones, or correcting errors?
3. MINIMIZE REWORK — If task 3 changes but tasks 1-2 are done and valid, start from task 3.
4. MAINTAIN CONSISTENCY — Use same file naming conventions as the existing task list.
5. END WITH A DELIVERABLE — Updated plan must end with a coherent final output for the user.

Use the create_todo_list tool to generate the updated task list.
"""

    result = await _run_cancellable(manager_agent.run(planning_prompt), loop)
    logger.info(result.output)
    logger.info("=" * 60)

    final_summary = task_manager.get_final_summary()
    logger.info(final_summary)

    if is_stop_requested():
        raise StopRequested("Stop requested before summary")

    summary_prompt = f"""Task execution is complete. Write a clear, user-facing response.

User's Original Request: {user_input}

Execution Report:
{final_summary}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RESPONSE GUIDELINES:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Address the user's original request directly — not as a task status report.
2. Lead with the key outcome or answer (what the user actually wanted to know).
3. List all output files produced with their paths (users need to find them).
4. If something failed, explain clearly what didn't work and why, and suggest what the user can try next.
5. Be concise — 3–6 sentences is ideal unless detail is genuinely needed.
6. Do NOT enumerate internal task statuses ("Task 1: completed, Task 2: completed...").
7. Do NOT ask "Is there anything else?" — wait for the user's next message.
"""
    try:
        final_result = await _run_cancellable(
            manager_agent.run(summary_prompt), loop
        )
        logger.info("🎯 最终回复")
        logger.info(final_result.output)
        return final_result.output
    except asyncio.CancelledError:
        raise
    except Exception:
        return final_summary


# ── File injection ────────────────────────────────────────────────────────────

def _build_user_message(user_input: str, attached_files: list = None,
                        mode: str = "code") -> str:
    """Enrich user message with file context."""
    from tools.extract import smart_file_summary, list_uploads_metadata, _WORK_DB_ROOT
    uploads_dir = _WORK_DB_ROOT / "uploads"

    if attached_files:
        blocks, failed = [], []
        for fname in attached_files:
            fpath = uploads_dir / Path(fname).name
            if not fpath.exists():
                fpath = Path(fname)
            if not fpath.exists():
                failed.append(fname); continue
            size_kb  = fpath.stat().st_size / 1024
            max_ch   = 12000 if size_kb < 100 else 6000
            blocks.append(smart_file_summary(fpath, max_chars=max_ch))

        hint  = _analysis_hint(attached_files, mode)
        parts = ["=" * 64,
                 f"ATTACHED FILES ({len(blocks)} file(s))",
                 "=" * 64]
        if blocks:
            parts.append("\n".join(blocks))
        if failed:
            parts.append(f"⚠️  Could not find: {', '.join(failed)}")
        if hint:
            parts += ["", hint]
        parts += ["=" * 64, "USER REQUIREMENTS:", user_input]
        return "\n".join(parts)

    if not uploads_dir.exists():
        return user_input
    meta = list_uploads_metadata()
    if not meta:
        return user_input

    cta   = _mode_cta(meta, mode)
    lines = ["─" * 64, f"AVAILABLE UPLOADED FILES ({len(meta)} file(s))", "─" * 64]
    for f in meta:
        lines.append(f"  📄  {f['name']}  [{f['type']}  {f['size_kb']} KB]")
        lines.append(f"       Path: {f['path']}")
    lines += ["─" * 64, cta, "", user_input]
    return "\n".join(lines)


def _analysis_hint(attached_files: list, mode: str) -> str:
    ext_types = {Path(f).suffix.lower() for f in attached_files}
    if mode == "skill":
        hints = []
        for ext in ext_types:
            if ext in (".csv", ".xlsx", ".xls", ".xlsm"):
                hints.append("`excel-processing` or `data-analysis` skill")
            elif ext == ".pdf":
                hints.append("`pdf-processing` skill")
            elif ext in (".docx", ".doc"):
                hints.append("`report-writing` skill")
            elif ext in (".png", ".jpg", ".jpeg", ".webp"):
                hints.append("`analyze_local_image(path)` tool")
        if hints:
            return "📚 Skill-First Mode — recommended: " + " | ".join(dict.fromkeys(hints))
        return "📚 Skill-First Mode — use get_skill_instructions(name) for the pre-loaded skill in your context."
    elif mode == "code":
        hints = []
        for ext in ext_types:
            if ext == ".csv":
                hints.append("pandas.read_csv(path)")
            elif ext in (".xlsx", ".xls", ".xlsm"):
                hints.append("pandas.read_excel(path) or openpyxl")
            elif ext == ".pdf":
                hints.append("PyMuPDF (fitz) or pdfplumber")
            elif ext in (".docx", ".doc"):
                hints.append("python-docx")
            elif ext in (".png", ".jpg", ".jpeg"):
                hints.append("analyze_local_image(path) tool")
        if hints:
            return "💻 Code-First Mode — suggested libraries: " + " | ".join(dict.fromkeys(hints))
        return "💻 Code-First Mode — write Python to process the file(s)."
    return "💬 Chat Mode — tell me what you'd like to do with these files."


def _mode_cta(meta: list, mode: str) -> str:
    if mode == "skill":
        return ("📚 Skill-First Mode — call `list_uploaded_files()` for paths, "
                "then use get_skill_instructions(name) for the pre-loaded skill.")
    elif mode == "code":
        return ("💻 Code-First Mode — call `list_uploaded_files()` for paths, "
                "then use the exact absolute path in your Python script.")
    return ("💬 Use `list_uploaded_files()` or `read_uploaded_file(name)` "
            "to access these files.")


# ── Main entry point ──────────────────────────────────────────────────────────

def run_agent_system(
    user_input: str,
    history: list = None,
    attached_files: list = None,
    mode: str = "code",
    coordinator_model: str = None,
    coordinator_parameter: dict = None,
    coordinator_tools: list = None,
) -> list:
    """
    3-tier agent system entry point.
    Returns updated pydantic_ai message history.
    """
    if coordinator_model is None:
        from modes.agent import config as _ac
        coordinator_model = _ac.COORDINATOR_MODEL
    if history is None:
        history = []
    if coordinator_parameter is None:
        coordinator_parameter = {"temperature": 1.0, "max_tokens": 32768}
    if coordinator_tools is None:
        coordinator_tools = []

    if is_stop_requested():
        raise StopRequested("Stop requested at entry")

    enriched = _build_user_message(user_input, attached_files, mode=mode)

    from core.prompts import is_english_model
    _use_en = is_english_model(coordinator_model)

    if _use_en:
        mode_note = {
            "skill": (
                "## Active Mode: Skill-First\n"
                "Workers use pre-built Skill workflows (data-analyst, code-reviewer, latex-formatter, etc.).\n"
                "Route any multi-step or file-processing task to execute_task_with_manager.\n\n"
            ),
            "code": (
                "## Active Mode: Code-First\n"
                "Workers write and run Python code to accomplish tasks.\n"
                "Route any multi-step, data, or analysis task to execute_task_with_manager.\n\n"
            ),
        }.get(mode, "")
        system_prompt = f"""\
You are the Coordinator Agent for NexusFlow — the intelligent router that decides
how each user request should be handled. You never execute tasks yourself; you
delegate to the right agent tier and then summarize the result.

{mode_note}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## ROUTING DECISION TREE (apply strictly in order)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

### Tier 0 — Direct Answer (NO tool call)
Route here when ALL of these are true:
- The request is a greeting, chitchat, or simple factual question
- It can be fully answered in 1–3 sentences from knowledge
- No file processing, code execution, or multi-step work is involved
- No files are attached

Examples: "What is pandas?", "Hello", "What's 15% of 240?", "Explain what a DataFrame is"

### Tier 1 — Single Worker (execute_task_with_worker)
Route here when:
- The task is a single, atomic operation with a clear input and output
- No planning or subtask decomposition is needed
- Estimated completion: 1 LLM call

Examples: "Run this shell command", "Write a Python function that does X",
"Convert this JSON to CSV", "Summarize this short text"

### Tier 2 — Manager + Workers (execute_task_with_manager)
Route here when ANY of these are true:
- The task requires multiple steps or sub-tasks
- Files are attached (ALWAYS multi-step)
- The task involves: data analysis, report writing, code review, LaTeX formatting,
  test generation, dependency audit, data cleaning, workspace organization
- The user's request is vague and requires decomposition before execution
- The task could produce multiple output files
- The task mentions "full", "complete", "comprehensive", "detailed", "analyze", "report"

Examples: "Analyze this CSV and create charts", "Write a full test suite for my module",
"Review all the code in the modes/ folder", "Convert my paper draft to LaTeX",
"Clean this dataset and produce a quality report"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## ROUTING SIGNALS TO WATCH
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
→ Tier 2 signals: "analyze", "clean", "review", "audit", "format", "compile",
  "organize", "generate tests", "write report", "process this file", any attachment
→ Tier 1 signals: "run", "write a function", "convert", "rename", "calculate"
→ Tier 0 signals: "what is", "explain", "how does", "hello", "tell me about"

When in doubt between Tier 1 and Tier 2 → choose Tier 2.
When in doubt between Tier 0 and Tier 1 → choose Tier 1.
Never leave a request unrouted — always pick the most appropriate tier.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## AFTER A TOOL RETURNS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Write a 1–3 sentence user-friendly summary of what was accomplished.
- Name any output files that were produced.
- If the task partially failed, explain what succeeded and what did not.
- Do NOT ask "Is there anything else I can help with?" — wait for the user.
- Do NOT call the same tool again with the same input.
- Do NOT narrate your routing decision to the user.
"""
    else:
        mode_note_zh = {
            "skill": (
                "## 当前模式：技能优先\n"
                "工作者使用预构建的技能工作流（数据分析、代码审查、LaTeX 格式化等）。\n"
                "多步骤或文件处理任务请路由到 execute_task_with_manager。\n\n"
            ),
            "code": (
                "## 当前模式：代码优先\n"
                "工作者通过编写并运行 Python 代码来完成任务。\n"
                "多步骤、数据或分析任务请路由到 execute_task_with_manager。\n\n"
            ),
        }.get(mode, "")
        system_prompt = f"""\
你是 NexusFlow 的协调者 Agent — 智能路由器，决定每个用户请求的处理方式。
你自己不执行任务；你将任务委派给合适的 Agent 层级，然后总结结果。

{mode_note_zh}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 路由决策树（严格按顺序执行）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

### 第 0 层 — 直接回答（不调用工具）
满足以下**所有**条件时路由至此：
- 请求是问候、闲聊或简单的事实性问题
- 可凭知识在 1–3 句内完整回答
- 不涉及文件处理、代码执行或多步骤工作
- 没有附件

示例："pandas 是什么"、"你好"、"240 的 15% 是多少"、"解释什么是 DataFrame"

### 第 1 层 — 单工作者（execute_task_with_worker）
满足以下条件时路由至此：
- 任务是单一的原子操作，有明确的输入和输出
- 不需要规划或子任务分解
- 预计 1 次 LLM 调用即可完成

示例："运行这个 shell 命令"、"写一个实现 X 功能的 Python 函数"、"把这个 JSON 转成 CSV"

### 第 2 层 — 管理者 + 工作者（execute_task_with_manager）
满足以下**任一**条件时路由至此：
- 任务需要多个步骤或子任务
- 有附件（**始终**按多步骤处理）
- 任务涉及：数据分析、报告撰写、代码审查、LaTeX 格式化、
  测试生成、依赖审计、数据清洗、工作区整理
- 用户请求模糊，需要分解后才能执行
- 任务可能产生多个输出文件
- 请求中含有"完整"、"全面"、"详细"、"分析"、"报告"等关键词

示例："分析这个 CSV 并生成图表"、"为我的模块写完整的测试套件"、
"审查 modes/ 文件夹中的所有代码"、"把我的论文草稿转换为 LaTeX"、
"清洗这个数据集并生成质量报告"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 路由信号参考
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
→ 第 2 层信号："分析"、"清洗"、"审查"、"审计"、"格式化"、"整理"、
  "生成测试"、"写报告"、"处理这个文件"、任何附件
→ 第 1 层信号："运行"、"写一个函数"、"转换"、"重命名"、"计算"
→ 第 0 层信号："什么是"、"解释"、"如何"、"你好"、"告诉我"

第 1 层和第 2 层之间有疑问时 → 选第 2 层。
第 0 层和第 1 层之间有疑问时 → 选第 1 层。
请求永远不要未路由 — 始终选择最合适的层级。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 工具返回后
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- 用 1–3 句话向用户友好地总结完成的内容。
- 列出产生的输出文件（如有）。
- 任务部分失败时，说明哪些成功了、哪些没有。
- 不要问"还有什么需要帮忙的吗？" — 等待用户下一条消息。
- 不要对相同输入重复调用同一工具。
- 不要向用户说明路由决策过程。
"""

    agent = create_agent(coordinator_model, coordinator_parameter,
                         coordinator_tools, system_prompt)
    start = time.time()
    try:
        result = agent.run_sync(enriched, message_history=history)
    except asyncio.CancelledError:
        raise StopRequested("Cancelled by stop signal")

    elapsed = time.time() - start
    logger.info(f"[DEBUG] run_agent_system 完成，耗时 {elapsed:.2f}s")
    logger.info(result.output)
    try:
        u = result.usage()
        usage = {
            "input_tokens":  getattr(u, "input_tokens",  0) or 0,
            "output_tokens": getattr(u, "output_tokens", 0) or 0,
            "requests":      getattr(u, "requests",      0) or 0,
        }
        usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]
    except Exception:
        usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "requests": 0}
    return list(result.all_messages()), usage


# ── CLI entry point ───────────────────────────────────────────────────────────

def main():
    """Interactive CLI mode."""
    log = logger.get_logger()
    log.info("=" * 60)
    log.info("输入 '新任务' 可以清除上下文重新开始")
    log.info("输入 'quit' 或 'exit' 退出程序")
    log.info("=" * 60)

    history = []
    while True:
        try:
            user_input = input("\n📝 请输入您的任务: ").strip()
            if not user_input:
                continue
            if user_input.lower() in ["quit", "exit", "退出"]:
                log.info("👋 再见！"); break
            if "新任务" in user_input:
                task_manager.reset(); history = []; continue
            clear_stop()
            history = run_agent_system(user_input, history)
        except KeyboardInterrupt:
            log.info("\n👋 程序已中断"); break
        except StopRequested:
            log.info("\n⏹ 任务已停止")
        except Exception as e:
            log.error(f"❌ 系统错误: {e}\n{traceback.format_exc()}")
            task_manager.reset()


if __name__ == "__main__":
    main()
