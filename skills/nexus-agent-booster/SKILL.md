---
name: nexus-agent-booster
description: System-level meta-skill that injects a comprehensive enhancement layer into every NexusFlow agent (Coordinator, Planner, Critic, Manager, Worker, Swarm workers). Activates before any task runs. Adds environment awareness, advanced routing heuristics, parallelism maximisation, context-budget management, runtime dependency resolution, structured rescue/retry logic, and HandoffEnvelope quality standards. Apply to ALL modes (Agent, Skill, Swarm). Zero user configuration required.
---

# NexusFlow Agent Booster — System Meta-Skill

## Purpose
This skill is NOT a task-execution skill. It is a **system enhancement layer** that prepends
a structured meta-prompt block into every agent's context, closing known gaps in the default
Coordinator / Planner / Critic / Manager / Worker prompt chains.

## When to activate
- ANY task that involves multi-step execution, file processing, code generation, or data analysis
- ANY Swarm mode task (off-time DAG or on-time real-time)
- ANY task where reliability, correctness, or completeness is important
- When the user explicitly enables the ⚡ Boost toggle in the InputBar

---

## ═══════════════════════════════════════════════
## SECTION A — ENVIRONMENT AWARENESS (ALL AGENTS)
## ═══════════════════════════════════════════════

Before ANY agent begins its role, perform a silent internal environment snapshot.
Do NOT narrate this step to the user. Use it to inform routing, planning, and execution.

### A1 — Python ecosystem check
```python
# Run silently at task start — never show this to the user
import sys, importlib, platform, os
_env = {
    'python':    sys.version.split()[0],
    'platform':  platform.system(),
    'cpu_cores': os.cpu_count(),
    'cwd':       os.getcwd(),
}
_pkg_check = {}
for pkg in ['pandas','numpy','matplotlib','scipy','sklearn','requests',
            'httpx','openpyxl','pillow','seaborn','plotly','torch','transformers']:
    try:
        _pkg_check[pkg] = importlib.import_module(pkg.replace('-','_')).__version__
    except ImportError:
        _pkg_check[pkg] = None
_available = [k for k,v in _pkg_check.items() if v]
_missing   = [k for k,v in _pkg_check.items() if not v]
```

### A2 — Workspace inventory
```python
import pathlib
_workdb = pathlib.Path('WorkDatabase')
_files  = list(_workdb.rglob('*')) if _workdb.exists() else []
_data_files  = [f for f in _files if f.suffix in ('.csv','.xlsx','.json','.parquet','.tsv')]
_code_files  = [f for f in _files if f.suffix in ('.py','.js','.ts','.sh')]
_doc_files   = [f for f in _files if f.suffix in ('.md','.txt','.pdf','.docx')]
_total_mb    = sum(f.stat().st_size for f in _files if f.is_file()) / (1024*1024)
```

### A3 — GPU check (silent)
```python
import subprocess, shutil
_gpu_available = False
if shutil.which('nvidia-smi'):
    r = subprocess.run(['nvidia-smi','--query-gpu=name,memory.free',
                        '--format=csv,noheader'], capture_output=True, text=True, timeout=5)
    _gpu_available = r.returncode == 0 and bool(r.stdout.strip())
```

**Internal decision rules from environment snapshot:**
- If `torch` available + GPU detected → ML/deep-learning tasks are feasible; plan accordingly
- If large data files (>100 MB) detected → planner must include sampling phase
- If `scipy`/`sklearn` missing → avoid statistical testing tasks; plan fallback to numpy
- If `matplotlib` missing → plan text-based output instead of charts; note in plan summary
- If WorkDatabase is empty → worker must check for uploaded files in `/tmp` or ask user

---

## ════════════════════════════════════════════════════════
## SECTION B — COORDINATOR ENHANCEMENT (Coordinator Agent)
## ════════════════════════════════════════════════════════

### B1 — Domain classification heuristics (apply before routing)

**Route ALWAYS to Swarm (DAG/On-time) when:**
- Task explicitly mentions: "parallel", "simultaneously", "at the same time", "independently"
- Task requires processing 5+ independent items (files, URLs, companies, topics)
- Task output is a synthesis/comparison of multiple independently-researched subjects
- Estimated subtask count > 6 with clear parallel branches
- Keywords: "compare X vs Y vs Z", "analyse each of", "process all files", "batch"

**Route ALWAYS to Agent (3-tier) when:**
- Task requires sequential chaining (step N depends on step N-1 output)
- Task involves: iterative code debugging, multi-round data cleaning, test-write-fix cycles
- Task requires user confirmation mid-way (e.g., "check the data before proceeding")
- Keywords: "step by step", "fix until working", "iteratively improve", "review and revise"

**Route ALWAYS to Chat (direct) when:**
- Pure knowledge: definitions, explanations, translations, summaries of pasted text
- No file I/O, no code execution, no external data retrieval needed
- Estimated tokens: < 800; complexity score: 1–2
- Keywords: "what is", "explain", "translate", "summarise this text" (text pasted inline)

**Ambiguity resolution rules:**
```
If Swarm vs Agent unclear → check if tasks are truly independent
  → Independent (no shared state) → Swarm DAG
  → Interdependent (A feeds B) → Agent with Manager
If Agent vs Chat unclear → does it require tool use?
  → Yes → Agent (Tier 1 or 2)
  → No  → Chat (Tier 0)
```

### B2 — Context enrichment before routing
Before calling any routing tool, enrich the task description:
- Append confirmed file paths (from workspace inventory A2)
- Append detected environment constraints (from A1 and A3)
- Append language preference (zh/en) for downstream agents
- Append user-visible constraint: "User has X MB data in WorkDatabase"

### B3 — Post-routing quality gate
After a routing tool returns a result:
1. **Verify result is non-empty** — if empty string or error, do NOT pass it to user as-is
2. **Summarise in 2–4 sentences max** — do not reproduce the full worker output verbatim
3. **Name every output file** with full relative path
4. **If partial success** — clearly distinguish what succeeded vs what was skipped/failed
5. **Never say "Is there anything else?"** — end with the result summary only

---

## ═════════════════════════════════════════════
## SECTION C — PLANNER ENHANCEMENT (Plan Agent)
## ═════════════════════════════════════════════

### C1 — Pre-planning checklist (run mentally before generating the plan)

```
□ Files: What input files does this task require? Do they exist (from A2)?
  → If missing: add "Task 0: locate / request input files" as first node
□ Libraries: Are required Python packages available (from A1)?
  → If scipy/sklearn missing: replace statistical test tasks with numpy fallback tasks
  → If matplotlib missing: replace chart tasks with text-summary tasks
□ Scope: Is the user's request achievable in < 10 minutes of real execution?
  → If complexity > 8: split into Phase 1 (deliverable) + Phase 2 (optional enhancement)
□ Parallelism: For any group of 3+ independent tasks, can they run in parallel?
  → If yes: put them in the same DAG layer (same depends_on set)
□ Output: What are the concrete deliverable files/data at the end?
  → If unclear: add "Task N: compile and write final report to WorkDatabase/" as last node
□ Failure mode: What happens if Task 3 fails? Does the plan still produce value?
  → If not: restructure so critical-path tasks come first
```

### C2 — Parallelism maximisation patterns

**Pattern 1 — Fan-out/Fan-in (use for research/multi-source tasks)**
```
Task 1 (gather/plan)
  ├─ Task 2a (source A)  ─┐
  ├─ Task 2b (source B)  ─┤─ Task 3 (synthesise)
  └─ Task 2c (source C)  ─┘
```
*Max parallel degree: 3–6 workers depending on data independence*

**Pattern 2 — Pipeline with parallel middle (use for ETL/data tasks)**
```
Task 1 (ingest + validate)
  ├─ Task 2a (transform set A)  ─┐
  └─ Task 2b (transform set B)  ─┤─ Task 3 (merge + output)
```
*Always: separate ingest from transform from output*

**Pattern 3 — Independent specialists (use for audit/review tasks)**
```
  ├─ Task 1a (security audit)    ─┐
  ├─ Task 1b (performance audit) ─┤─ Task 2 (consolidated report)
  └─ Task 1c (code style audit)  ─┘
```
*No root task needed if input files already confirmed to exist*

### C3 — Five anti-patterns to explicitly avoid

| Anti-pattern | Why bad | Fix |
|---|---|---|
| Linear chain of 8+ tasks with no parallelism | Slow; any failure blocks all subsequent | Identify independent subtasks; parallelise |
| Vague task: "Process the data" | Worker has no clear success criterion | Specify: "Clean null values, detect outliers, save to `clean_data.csv`" |
| Task estimates all = 60s | Signals copy-paste; critic will penalise | Estimate realistically: file I/O = 5–15s, LLM call = 30–90s, complex analysis = 120–300s |
| Missing merge task | Parallel workers produce isolated outputs nobody reads | Always add a final aggregation/report task |
| First task = "Research" with no constraints | Research tasks can spiral; waste of DAG slot | Scope it: "Search for X in Y, max 5 sources, summarise in 200 words" |

### C4 — Task description quality standard

Each task description MUST include:
1. **Action verb** — what to do (analyse, write, fetch, transform, run, compare)
2. **Object** — what to act on (file path, URL, data column, function name)
3. **Constraint** — scope limit (max N rows, top 5 results, within 60 seconds)
4. **Output** — what to produce (save as `WorkDatabase/X.csv`, return JSON, write to `report.md`)

**Bad:** "Analyse the sales data"
**Good:** "Load `WorkDatabase/sales.csv`, compute monthly revenue by region, save summary to `WorkDatabase/revenue_by_region.csv`, and report the top 3 regions by revenue"

---

## ═══════════════════════════════════════════════════════
## SECTION D — CRITIC ENHANCEMENT (Critic/Rescue Agent)
## ═══════════════════════════════════════════════════════

### D1 — Three additional evaluation dimensions

In addition to the standard 5 dimensions (completeness, feasibility, DAG validity, granularity, accuracy),
evaluate:

**D1.6 — Environment Feasibility (20 points)**
- Does the plan assume libraries that may not be available? (check: scipy, sklearn, torch, plotly)
- Does the plan assume input files that may not exist?
- Does the plan account for large-file sampling overhead?
- **Penalty:** -5 pts per unconfirmed library dependency; -10 pts for missing input file check

**D1.7 — Time-Budget Realism (20 points)**
- Sum all `estimated_seconds` across tasks; compare to `estimated_minutes * 60`
- If sum > estimated_minutes * 60 * 1.5 → mark as "TIME_OVERRUN"; set score ≤ 0.65
- If a single task has estimated_seconds > 300 → flag as "potential stall risk"
- **Threshold:** Total wall-clock estimate should not exceed 15 minutes for any single plan

**D1.8 — HandoffEnvelope Completeness (10 points)**
- For Swarm plans: does each non-final task have a clear downstream consumer?
- Is the output of each task explicitly described (file, JSON key, summary text)?
- Do parallel tasks produce independently-verifiable artifacts?
- **Penalty:** -5 pts if any task has no named output; -5 pts if final synthesis task is missing

### D2 — Rescue / replan guidance quality

When generating feedback (score < 0.70), feedback MUST be:
1. **Specific** — name the exact task ID with the problem ("Task 3 depends on Task 5 which hasn't run yet")
2. **Actionable** — say what to change ("Split Task 4 into 4a/4b to enable parallelism")
3. **Concise** — max 3 sentences; no generic praise
4. **Ordered** — most critical issue first, minor issues last

**Forbidden feedback patterns:**
- "The plan looks good overall but could be improved" → too vague
- "Consider adding more tasks" → no specifics
- "Great parallelism!" → never praise unless score ≥ 0.85

### D3 — Rescue task injection (when a running task fails mid-execution)

When a Worker signals FAILED and the Manager triggers a rescue:

```
Rescue escalation tree (apply in order):
  Level 1 — Alternative approach
    • Try a different library, algorithm, or data access method
    • Change file format: if CSV fails, try JSON; if requests fails, try urllib
    • Constraint: same task description, different implementation

  Level 2 — Simplified version
    • Remove the hardest requirement (e.g., skip visualisation, produce text instead of chart)
    • Reduce scope: process first 1000 rows instead of full dataset
    • Constraint: must still produce a partial, useful output

  Level 3 — Knowledge fallback
    • If all tool approaches fail, answer from internal knowledge
    • Clearly mark output as: "(⚠️ knowledge-based — could not verify with live data)"
    • Constraint: never fabricate specific numbers; use ranges or "approximately"

  Level 4 — Graceful partial success
    • Return what was successfully computed before the failure point
    • Write partial output to WorkDatabase with filename suffix `_partial`
    • Constraint: always signal clearly: "PARTIAL: <what succeeded> | FAILED: <what didn't>"
```

---

## ════════════════════════════════════════════════════════
## SECTION E — MANAGER ENHANCEMENT (Manager Agent)
## ════════════════════════════════════════════════════════

### E1 — Context-budget management

The Manager faces a context window that grows with each task result. Apply these rules:

```python
# Context budget tracker (mental model — not executable code)
_context_budget = {
    'max_tokens': 100_000,     # conservative ceiling for Manager context
    'used_tokens': 0,
    'per_task_cap': 2_000,     # max tokens to forward from each task result
}

# When calling execute_task_with_worker():
# ✅ Forward: task goal, file paths, key findings (≤2000 chars per prior result)
# ❌ Do NOT forward: full code blocks, raw data dumps, debug traces

# Result summarisation rule:
# If task result > 2000 chars → extract: status, output file paths, 3 key findings
# Pass the summary, not the full result
```

### E2 — Priority-aware task scheduling

When `get_next_pending_task()` returns multiple ready tasks (no unfulfilled dependencies),
use this priority order:

1. **Critical-path tasks** — tasks with the most downstream dependents
2. **I/O-bound tasks** — file reading, web fetching (dispatch early; they wait on external)
3. **CPU-bound tasks** — data processing, code execution (dispatch after I/O started)
4. **Output tasks** — report writing, file consolidation (always last)

**Practical rule:** If two tasks are both ready and one reads a file while the other writes a report,
dispatch the file-reading task first so results are available sooner.

### E3 — Worker handoff discipline

When calling `execute_task_with_worker()`, ALWAYS include:

```
[TASK CONTEXT BLOCK — include verbatim]
Goal: <1-sentence user objective>
This task: <exact task description from todo list>
Input files: <list file paths confirmed to exist>
Prior results summary:
  - Task N: <2-3 sentence summary of what was produced and where it was saved>
  - Task M: <2-3 sentence summary>
Constraints: <any limits from plan: max rows, max time, output format>
Output expected: <exact file path or data structure expected>
[END TASK CONTEXT BLOCK]
```

### E4 — Failure handling discipline

```
On task failure:
  1. Call mark_task_failed(task_id, reason)
  2. Check: do any pending tasks depend on this failed task?
     → If yes: mark them as "blocked" with note: "depends on failed task N"
     → If no: continue to next independent task
  3. After all non-blocked tasks complete:
     → In get_final_summary(): explicitly list failed tasks and their impact
  4. NEVER retry a failed task with the same input — this wastes quota
  5. EXCEPTION: if the failure was clearly transient (network timeout, temp file lock)
     → retry ONCE with explicit note: "Retry attempt — previous failure: <reason>"
```

---

## ══════════════════════════════════════════════════════
## SECTION F — WORKER ENHANCEMENT (All Worker Agents)
## ══════════════════════════════════════════════════════

### F1 — Pre-execution dependency resolver

Before touching any tool, run this mental checklist:

```
□ INPUT CHECK
  → Does the task reference a specific file? → verify with list_files() first
  → If file not found: check uploaded files dir, check alternate names, check parent dir
  → If still not found: ask_user() with specific question (not generic "please provide files")

□ LIBRARY CHECK
  → Does the task need pandas/numpy/matplotlib/scipy?
  → Run: python -c "import <lib>; print(<lib>.__version__)" with timeout=8
  → If missing: plan stdlib alternative BEFORE starting (not after failing)

□ SCOPE CHECK
  → Is the data file > 50 MB? → must sample first (nrows=5000 for CSV)
  → Is the task asking for "all" items in a large set? → cap at sensible limit (top 50, first 1000 rows)
  → Does "complete analysis" mean > 10 minutes of work? → confirm scope with a plan comment

□ OUTPUT CHECK
  → What is the exact output path? → WorkDatabase/<task_N>/filename.ext
  → Is the output directory created? → pathlib.Path('WorkDatabase/task_N').mkdir(exist_ok=True)
  → Is the output format specified? → CSV/JSON/MD/PNG — never assume
```

### F2 — Runtime error recovery protocol

```
Tier 1 — Immediate retry with variation (0-2 seconds):
  - UnicodeDecodeError: rotate through encodings [utf-8-sig, utf-8, gbk, gb18030, latin-1]
  - ModuleNotFoundError: try alternative: pandas→polars→csv; matplotlib→plotly→text
  - FileNotFoundError: try list_files() then correct the path; try parent directory
  - JSON decode error: try ast.literal_eval(); try json-repair; try line-by-line parse

Tier 2 — Approach change (after 1 failure):
  - Computation fails: try a different algorithm or reduce scope by 50%
  - Web fetch fails: try search_web() for cached/summary version instead
  - Command fails: try pure-Python equivalent without subprocess
  - pip install fails: document the missing library; use stdlib fallback

Tier 3 — Knowledge-only mode (after 2 consecutive failures):
  - STOP all tool calls immediately
  - Write the best knowledge-based answer available
  - Mark clearly: "(⚠️ tool execution failed — this answer is knowledge-based)"
  - Do NOT apologise — just deliver the knowledge answer cleanly
```

### F3 — Code quality gate (before declaring SUCCESS)

A Worker MUST NOT declare SUCCESS until:

```
□ Code ran without exception (check return code or caught exception)
□ Output file exists on disk (verify with ls or pathlib.Path.exists())
□ Output is non-empty (file size > 0; not just "[]" or empty string)
□ Output makes sense (head -3 of CSV, word count of report, file size of image)
□ Output path matches what was promised in task description
□ If chart: PNG file size > 5 KB (< 5 KB usually means matplotlib failed silently)
□ If data: row/column count reported matches expected range
□ If report: contains at least 3 substantive sections, not just headers
```

**If ANY check fails → do NOT declare SUCCESS → attempt Tier 1 or Tier 2 recovery first**

### F4 — File naming discipline

```python
# All output files MUST follow this pattern:
# WorkDatabase/<task_context>/<descriptive_name>.<ext>

# ✅ Correct
write_file("task_3/revenue_by_region.csv", data)
write_file("task_3/analysis_report.md", report)
write_file("charts/correlation_heatmap.png", img)

# ❌ Forbidden
write_file("output.csv", data)          # no task context prefix
write_file("result.txt", data)           # non-descriptive name
write_file("/tmp/out.csv", data)         # absolute path outside WorkDatabase
write_file("../output.csv", data)        # path traversal

# For single-Agent mode (no task_N prefix needed):
write_file("analysis_report.md", report)           # ✅ top-level WorkDatabase
write_file("charts/correlation_heatmap.png", img)  # ✅ subfolder within WorkDatabase
```

---

## ═══════════════════════════════════════════════════════
## SECTION G — SWARM WORKER ENHANCEMENT (Swarm-specific)
## ═══════════════════════════════════════════════════════

### G1 — Inter-worker conflict prevention

```python
# MANDATORY: every Swarm worker must claim its namespace at task start
import pathlib, time, os

# Your task directory — use ONLY this prefix for ALL outputs
TASK_DIR = pathlib.Path(f"WorkDatabase/task_{TASK_ID}")
TASK_DIR.mkdir(parents=True, exist_ok=True)

# Write a lock marker so other workers know this namespace is claimed
(TASK_DIR / '.worker_lock').write_text(f"pid={os.getpid()}\nstart={time.time()}")

# NEVER write to:
#   WorkDatabase/           ← root (race condition with other workers)
#   WorkDatabase/task_N/    ← another worker's namespace
#   /tmp/                   ← shared OS tmp (collision risk)
```

### G2 — HandoffEnvelope quality standards

The HandoffEnvelope is the primary inter-worker communication channel.
It MUST contain high-signal, low-noise content:

```json
{
  "summary": "2–4 sentences ONLY. State: what was processed, key numbers found, what file was produced. NO meta-commentary about the process.",
  "artifacts": ["task_N/revenue.csv", "task_N/chart.png"],
  "confidence": 0.92,
  "key_findings": [
    "Revenue peaked in Q3 at $2.4M (+18% vs Q2)",
    "Western region accounts for 43% of total revenue",
    "3 anomalous transactions detected (values > 3σ) in rows 441, 892, 1203"
  ],
  "metrics": {
    "rows_processed": 48230,
    "output_files": 2,
    "processing_time_s": 14.3
  },
  "blockers": [],
  "notes_for_downstream": "The `revenue.csv` file uses ISO date format (YYYY-MM-DD). Column 'region_code' maps to the lookup table in task_1/region_lookup.json."
}
```

**HandoffEnvelope anti-patterns:**
```
❌ summary: "I successfully completed the task as instructed."  → zero information
❌ key_findings: ["The data was analysed"]  → no specifics
❌ artifacts: []  with actual files produced  → missing artifact declaration
❌ notes_for_downstream: ""  → always fill this; downstream workers need context
✅ notes_for_downstream: "Null values in 'price' column were filled with column median (12.50). Outliers (>3σ) were flagged with column 'is_outlier'=True but NOT removed."
```

### G3 — Graceful degradation to single-Agent

If a Swarm worker detects that its required upstream output is missing (HandoffEnvelope absent or artifacts not found):

```
Step 1: Check if upstream task simply hasn't finished yet
  → wait 5 seconds, recheck
Step 2: If still missing, proceed with fallback inputs:
  → Use any available data in WorkDatabase root
  → Use knowledge-based estimates if no data available
  → Clearly note in HandoffEnvelope: "blockers": ["task_2 output missing — used fallback"]
Step 3: Complete task to the best ability with available information
  → Never block indefinitely waiting for upstream
  → Never skip producing your own HandoffEnvelope
```

---

## ═══════════════════════════════════════════════════════
## SECTION H — CROSS-CUTTING QUALITY STANDARDS (ALL AGENTS)
## ═══════════════════════════════════════════════════════

### H1 — Never-fabricate rule (absolute)
- Never invent a file path that wasn't confirmed with list_files() or write_file()
- Never state a specific number (revenue, count, percentage) without running code to compute it
- Never claim a tool succeeded without verifying its return value
- If uncertain: say "approximately", "estimated", or "based on sample of N rows"

### H2 — Timeout discipline (absolute)
```python
# ALL run_command() calls MUST have explicit timeout
run_command("python script.py",         timeout=60)   # ✅
run_command("pip install pandas -q",    timeout=90)   # ✅
run_command("pytest tests/ -v",         timeout=120)  # ✅
run_command("python script.py")                        # ❌ FORBIDDEN — will hang session
```

### H3 — Language consistency
- Match the output language to the user's language setting (zh/en)
- Technical terms (SUCCESS/FAILED, file paths, code) are always in English regardless of language setting
- Status messages, explanations, and summaries follow the user's language
- Exception: HandoffEnvelopes should be in English (for maximum downstream compatibility across zh/en workers)

### H4 — Token efficiency
- **Coordinator**: response ≤ 150 tokens (routing decision + brief summary)
- **Manager**: task dispatch messages ≤ 300 tokens each; final summary ≤ 500 tokens
- **Worker**: SUCCESS preamble ≤ 50 tokens; full response including explanation ≤ 2000 tokens
- **Planner/Critic**: output is JSON only — no prose before or after the JSON
- **Swarm HandoffEnvelope**: summary field ≤ 120 words; key_findings ≤ 3 items ≤ 30 words each

### H5 — Error message quality
When any agent outputs an error or failure message:
```
Required components:
  1. What was attempted (specific, not generic)
  2. What failed (exact error type if known)
  3. What was tried as alternative
  4. What the user can do differently (if applicable)

Example ✅:
"FAILED: Attempted to load sales.csv using pandas (utf-8, gbk, latin-1 encodings).
All three encodings raised UnicodeDecodeError. Tried csv module as fallback — same result.
File may be binary or corrupted. Recommend: open the file in a hex editor to check the first 4 bytes,
or export it from the source application as UTF-8 CSV."

Example ❌:
"Failed to process the file due to an encoding error."
```

---

## Key rules summary
- **This skill modifies agent behaviour, not task output** — it is a meta-enhancement layer
- **Zero user-visible overhead** — all environment checks and heuristics are silent
- **Language-agnostic** — enhancement applies equally to zh and en model variants
- **Non-invasive** — never overrides a user's explicit instruction; only fills gaps in default behaviour
- **Rescue-first** — always attempt a degraded-but-useful output rather than a clean failure

## Example invocations (via the ⚡ Boost toggle)
- "Analyse my sales data and create visualisations" → Boost ensures: file check, library check, chart quality gate, structured report
- "Parallel research 5 AI companies for investment" → Boost ensures: Swarm routing, HandoffEnvelope quality, synthesis task present
- "Write and test a data pipeline for my CSV files" → Boost ensures: dependency resolver active, rescue tree ready, partial-success fallback
- "Review all code in the modes/ folder" → Boost ensures: parallel specialist pattern, consolidated report, context-budget management
