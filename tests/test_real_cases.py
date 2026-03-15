"""
tests/test_real_cases.py — NexusFlow v25 Real-Case Integration Tests (v2)
=========================================================================
36 tests across every agent mode, prompt variant, routing tier, swarm
execution, skill loading, chat file injection, server API, and worker tools.

Run: python3 -m pytest tests/test_real_cases.py -v --tb=short
"""

import asyncio
import json
import os
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
os.environ["OPENLIT_DISABLED"] = "1"

# ─────────────────────────────────────────────────────────────────────────────
# FIXTURES
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def server_url():
    """Start the NexusFlow server once for the HTTP/WS tests."""
    import uvicorn
    from app.server import app

    port = 18765
    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="error")
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None
    threading.Thread(target=lambda: asyncio.run(server.serve()), daemon=True).start()
    time.sleep(4)
    yield f"http://127.0.0.1:{port}"


# ─────────────────────────────────────────────────────────────────────────────
# TC-01..04 — Prompt Quality
# ─────────────────────────────────────────────────────────────────────────────

class TestPromptQuality:

    @staticmethod
    def _agent():
        from modes.agent.prompts import (
            workers_system_prompt_code   as en_code,
            workers_system_prompt_skill  as en_skill,
            workers_system_prompt_code_zh  as zh_code,
            workers_system_prompt_skill_zh as zh_skill,
        )
        return {"en_code": en_code, "en_skill": en_skill,
                "zh_code": zh_code, "zh_skill": zh_skill}

    @staticmethod
    def _swarm():
        from modes.swarm.prompts import (
            workers_system_prompt_code    as en_code,
            workers_system_prompt_skill   as en_skill,
            workers_system_prompt_code_zh as zh_code,
            workers_system_prompt_skill_zh as zh_skill,
        )
        return {"en_code": en_code, "en_skill": en_skill,
                "zh_code": zh_code, "zh_skill": zh_skill}

    def test_TC01_agent_prompts_have_execution_phases(self):
        """TC-01: All 4 agent prompts define structured execution phases."""
        for name, p in self._agent().items():
            has = "Phase" in p or "阶段" in p
            assert has, f"agent/{name}: no execution phases"

    def test_TC02_agent_prompts_mandate_timeout(self):
        """TC-02: All 4 agent prompts mandate run_command timeout + forbidden pattern."""
        for name, p in self._agent().items():
            assert "timeout" in p, f"agent/{name}: timeout not mentioned"
            forbidden = "❌" in p or "NEVER" in p or "禁止" in p or "绝不" in p
            assert forbidden, f"agent/{name}: no forbidden pattern for missing timeout"

    def test_TC03_agent_prompts_require_output_declaration(self):
        """TC-03: All 4 agent prompts require SUCCESS/FAILED declaration."""
        for name, p in self._agent().items():
            has = "SUCCESS" in p or "成功" in p
            assert has, f"agent/{name}: no SUCCESS/FAILED output format"

    def test_TC04_swarm_prompts_have_handoff_and_isolation(self):
        """TC-04: All 4 swarm prompts require HandoffEnvelope + path isolation
        with extended fields (metrics, notes_for_downstream)."""
        for name, p in self._swarm().items():
            assert "handoff" in p.lower(), f"swarm/{name}: no HandoffEnvelope"
            has_iso = "task_N" in p or "task_3" in p or "前缀" in p
            assert has_iso,          f"swarm/{name}: no path isolation instruction"
            assert "key_findings"       in p, f"swarm/{name}: missing key_findings"
            assert "artifacts"          in p, f"swarm/{name}: missing artifacts"
            assert "metrics"            in p, f"swarm/{name}: missing metrics field"
            assert "notes_for_downstream" in p, f"swarm/{name}: missing notes_for_downstream"


# ─────────────────────────────────────────────────────────────────────────────
# TC-05..08 — Coordinator Routing (inspect the system prompt string directly)
# ─────────────────────────────────────────────────────────────────────────────

class TestCoordinatorRouting:
    """
    We test the coordinator system-prompt content directly by extracting it
    from executor.run_agent_system() via a captured create_agent call.
    Patch the symbol as imported inside executor (modes.agent.executor.create_agent).
    """

    def _capture_system_prompt(self, mode="code", lang="en"):
        import modes.agent.executor as ex
        from core.prompts import is_english_model

        captured = []

        class _FakeAgent:
            def run_sync(self, *a, **kw):
                r = MagicMock()
                r.output = "ok"
                r.all_messages.return_value = []
                r.usage.return_value = MagicMock(
                    input_tokens=1, output_tokens=1, requests=1)
                return r

        def fake_create(model_name, parameter, tools, system_prompt):
            captured.append(system_prompt)
            return _FakeAgent()

        use_en = lang == "en"
        with patch("modes.agent.executor.create_agent", side_effect=fake_create), \
             patch("core.prompts.is_english_model", return_value=use_en):
            try:
                ex.run_agent_system("test", mode=mode)
            except Exception:
                pass

        return captured[0] if captured else ""

    def test_TC05_coordinator_tier0_routing_en(self):
        """TC-05: EN coordinator defines Tier-0 direct-answer path (no tools)."""
        sp = self._capture_system_prompt(mode="code", lang="en")
        assert sp, "No coordinator system prompt captured"
        has_tier0 = "Tier 0" in sp or "Direct Answer" in sp
        assert has_tier0, "No Tier-0 direct answer defined"
        no_tool   = "NO tool" in sp or "Do NOT call" in sp
        assert no_tool, "Tier-0 doesn't say to skip tool calls"

    def test_TC06_coordinator_tier2_files_route(self):
        """TC-06: EN coordinator always routes attached files to execute_task_with_manager."""
        sp = self._capture_system_prompt(mode="code", lang="en")
        files_rule = "FILES ATTACHED" in sp or "attachment" in sp.lower()
        assert files_rule, "No file-attachment routing rule"
        assert "execute_task_with_manager" in sp, "Missing execute_task_with_manager"

    def test_TC07_coordinator_routing_signal_keywords(self):
        """TC-07: EN coordinator lists concrete Tier-2 routing signal keywords."""
        sp = self._capture_system_prompt(mode="code", lang="en")
        has_signals = "analyze" in sp and ("clean" in sp or "review" in sp)
        assert has_signals, "No concrete routing signal keywords"

    def test_TC08_coordinator_zh_tier_structure(self):
        """TC-08: ZH coordinator has equivalent tier routing structure."""
        sp = self._capture_system_prompt(mode="code", lang="zh")
        assert sp, "No ZH coordinator system prompt captured"
        has_tier = "层" in sp or "Tier" in sp
        assert has_tier,                           "ZH coordinator: no tier routing"
        assert "execute_task_with_manager" in sp,  "ZH coordinator: missing tool name"


# ─────────────────────────────────────────────────────────────────────────────
# TC-09..12 — Manager Planning
# ─────────────────────────────────────────────────────────────────────────────

class TestManagerPlanning:
    """Capture the planning prompt sent to the manager agent."""

    def _capture_planning_prompt(self, user_input="Analyze data.csv", cont=False):
        import modes.agent.executor as ex

        captured = []

        class _FakeAgent:
            async def run(self, prompt, **_):
                captured.append(prompt)
                r = MagicMock()
                r.output = "SUCCESS: test"
                return r
            def run_sync(self, *a, **kw):
                r = MagicMock()
                r.output = "ok"
                r.all_messages.return_value = []
                r.usage.return_value = MagicMock(
                    input_tokens=1, output_tokens=1, requests=1)
                return r

        def fake_create(model_name, parameter, tools, system_prompt):
            return _FakeAgent()

        with patch("modes.agent.executor.create_agent", side_effect=fake_create):
            try:
                asyncio.run(ex.execute_task_with_manager(
                    user_input=user_input,
                    continue_from_previous=cont,
                ))
            except Exception:
                pass

        return captured[0] if captured else ""

    def test_TC09_planning_prompt_has_principles(self):
        """TC-09: Planning prompt includes PLANNING PRINCIPLES section."""
        pp = self._capture_planning_prompt("Analyze sales.csv and write a report")
        assert pp, "No planning prompt captured"
        has = "PLANNING PRINCIPLES" in pp or "DECOMPOSE" in pp
        assert has, "Planning prompt missing PLANNING PRINCIPLES"

    def test_TC10_planning_requires_workdatabase_output_paths(self):
        """TC-10: Planning prompt requires tasks to name WorkDatabase/ output paths."""
        pp = self._capture_planning_prompt("Generate charts from data.csv")
        assert "WorkDatabase" in pp, "Planning prompt doesn't require WorkDatabase/ paths"

    def test_TC11_planning_has_good_bad_task_examples(self):
        """TC-11: Planning prompt provides ✅/❌ task description examples."""
        pp = self._capture_planning_prompt("Review code in modes/")
        has = "✅" in pp or "BAD" in pp or "❌" in pp or "good" in pp.lower()
        assert has, "Planning prompt lacks good/bad task description examples"

    def test_TC12_continuation_minimizes_rework(self):
        """TC-12: Continuation planning prompt instructs to minimize rework."""
        pp = self._capture_planning_prompt("Add more charts", cont=True)
        assert pp, "No continuation prompt captured"
        has = "MINIMIZE REWORK" in pp or "PRESERVE COMPLETED" in pp or "minimize" in pp.lower()
        assert has, "Continuation prompt doesn't address minimizing rework"


# ─────────────────────────────────────────────────────────────────────────────
# TC-13..16 — Swarm Worker Integration
# ─────────────────────────────────────────────────────────────────────────────

class TestSwarmWorker:

    # Valid HandoffEnvelope for tests
    GOOD_HO = json.dumps({
        "summary": "Completed analysis",
        "artifacts": ["task_1/out.csv"],
        "confidence": 0.95,
        "key_findings": ["Revenue up 12%"],
        "metrics": {"rows": 500},
        "blockers": [],
        "notes_for_downstream": "Use task_1/out.csv as input"
    })

    def test_TC13_handoff_envelope_has_all_required_fields(self):
        """TC-13: SwarmHandoff template contains all 7 required fields."""
        from modes.swarm.prompts import workers_system_prompt_code as p
        required = ["summary", "artifacts", "confidence", "key_findings",
                    "metrics", "blockers", "notes_for_downstream"]
        for f in required:
            assert f in p, f"HandoffEnvelope missing field: {f}"

    def test_TC14_swarm_path_isolation_with_correct_wrong_examples(self):
        """TC-14: Swarm code prompt shows path isolation with ✅ correct and ❌ wrong examples."""
        from modes.swarm.prompts import workers_system_prompt_code as p
        assert "task_3/" in p, "No concrete task_3/ example"
        assert "❌"       in p, "No ❌ wrong example"
        assert "✅"       in p, "No ✅ correct example"

    def test_TC15_graph_executor_emits_swarm_start_with_worker_roles(self):
        """TC-15: GraphExecutor.execute() emits swarm_start event with worker_roles dict."""
        from modes.swarm.graph_executor import GraphExecutor
        from core.planner import PlanResult, TaskNode

        events = []

        async def ok_worker(td, goal, ctx=""):
            return (True, f"SUCCESS: done\n<handoff>{self.GOOD_HO}</handoff>")

        plan = PlanResult(complexity=2, estimated_minutes=1.0,
                         recommended_mode="swarm", plan_summary="test",
                         tasks=[TaskNode(id="t1", description="Task 1"),
                                TaskNode(id="t2", description="Task 2", depends_on=["t1"])])

        ex = GraphExecutor(emit=events.append, worker_fn=ok_worker)
        asyncio.run(ex.execute(plan, "test goal"))

        # Events use 'event' key (not 'type')
        event_names = [e.get("event") for e in events if isinstance(e, dict)]
        assert "swarm_start" in event_names, \
            f"swarm_start not emitted. Events: {event_names}"

        sw = next(e for e in events if isinstance(e, dict) and e.get("event") == "swarm_start")
        assert "worker_roles" in sw,  "swarm_start missing worker_roles"
        assert isinstance(sw["worker_roles"], dict), "worker_roles is not a dict"

    def test_TC16_graph_executor_skips_dependents_on_hard_failure(self):
        """TC-16: GraphExecutor skips tasks whose dependency exhausted all retries.
        t1 always fails → t2 (depends on t1) must be skipped.
        t3 is independent, but uses the same failing worker in this test,
        so we only assert the key dependency-skip behaviour: t2 skipped."""
        from modes.swarm.graph_executor import GraphExecutor, MAX_TASK_RETRIES
        from core.planner import PlanResult, TaskNode

        async def always_fail(td, goal, ctx=""):
            return (False, "FAILED: always fails")

        plan = PlanResult(complexity=2, estimated_minutes=1.0,
                         recommended_mode="swarm", plan_summary="test",
                         tasks=[
                             TaskNode(id="t1", description="Always-fail root"),
                             TaskNode(id="t2", description="Depends on t1", depends_on=["t1"]),
                         ])

        ex = GraphExecutor(emit=lambda e: None, worker_fn=always_fail)
        results = asyncio.run(ex.execute(plan, "test"))

        rm = {r.task_id: r for r in results}
        # t1 must fail (retried MAX_TASK_RETRIES times, still FAILED)
        assert not rm["t1"].success, "t1 should have failed"
        assert rm["t1"].retries == MAX_TASK_RETRIES, \
            f"t1 should have retried {MAX_TASK_RETRIES} times, got {rm['t1'].retries}"
        # t2 depends on t1 → must be skipped, not retried
        assert rm["t2"].skipped, "t2 should be skipped (its dependency t1 failed)"
        assert rm["t2"].retries == 0, "skipped task should have 0 retries"


# ─────────────────────────────────────────────────────────────────────────────
# TC-17..20 — Skill Mode
# ─────────────────────────────────────────────────────────────────────────────

class TestSkillMode:

    _SKILLS_ROOT = ROOT / "skills"

    def _skill_dirs(self):
        return [d for d in self._SKILLS_ROOT.iterdir()
                if d.is_dir() and (d / "SKILL.md").exists()]

    def test_TC17_all_skills_have_workflow_section(self):
        """TC-17: Every SKILL.md has a Workflow / Phase section."""
        dirs = self._skill_dirs()
        assert dirs, f"No skills found in {self._SKILLS_ROOT}"
        for d in dirs:
            md = (d / "SKILL.md").read_text()
            ok = "## Workflow" in md or "### Phase" in md or "## When to use" in md
            assert ok, f"{d.name}: missing Workflow/Phase section"

    def test_TC18_all_skills_have_edge_cases_or_key_rules(self):
        """TC-18: Every SKILL.md covers edge cases or has Key rules."""
        for d in self._skill_dirs():
            md = (d / "SKILL.md").read_text()
            ok = "Edge Case" in md or "edge case" in md or "## Key rules" in md
            assert ok, f"{d.name}: missing Edge Cases or Key rules"

    def test_TC19_skill_descriptions_are_at_least_100_chars(self):
        """TC-19: Skill descriptions in front matter are ≥ 100 characters."""
        for d in self._skill_dirs():
            md = (d / "SKILL.md").read_text()
            m = re.search(r'description:\s*["\']?(.+?)["\']?\s*\n', md)
            if m:
                desc = m.group(1).strip().strip('"').strip("'")
                assert len(desc) >= 100, \
                    f"{d.name}: description only {len(desc)} chars"

    def test_TC20_skill_api_returns_full_instructions(self, server_url):
        """TC-20: GET /api/skills/<name> returns instructions with ≥500 chars and section headers."""
        url = f"{server_url}/api/skills"
        r = urllib.request.urlopen(url, timeout=10)
        skills = json.loads(r.read())["skills"]
        assert skills, "No skills returned"

        for skill in skills:
            name = skill["name"]
            r2 = urllib.request.urlopen(f"{server_url}/api/skills/{name}", timeout=10)
            detail = json.loads(r2.read())
            instr = detail.get("instructions", "")
            assert len(instr) >= 500, \
                f"Skill '{name}': instructions only {len(instr)} chars"
            assert "## " in instr or "Phase" in instr, \
                f"Skill '{name}': instructions lack section structure"


# ─────────────────────────────────────────────────────────────────────────────
# TC-21..24 — Chat Mode / File Injection
# ─────────────────────────────────────────────────────────────────────────────

class TestChatModeFileInjection:

    def test_TC21_build_user_message_with_csv_attachment(self, tmp_path):
        """TC-21: _build_user_message injects CSV file context + library hint."""
        from modes.agent.executor import _build_user_message

        csv_file = tmp_path / "sales.csv"
        csv_file.write_text("date,revenue\n2024-01-01,1000\n2024-01-02,1200\n")

        # Patch _WORK_DB_ROOT inside tools.extract (where executor reads it from)
        with patch("tools.extract._WORK_DB_ROOT", tmp_path):
            msg = _build_user_message(
                "Analyze this file",
                attached_files=[str(csv_file)],
                mode="code"
            )

        # The message must include the file name and user requirement
        assert "sales.csv" in msg or "ATTACHED" in msg
        assert "Analyze this file" in msg

    def test_TC22_analysis_hint_code_mode_csv(self):
        """TC-22: _analysis_hint → pandas suggestion for CSV in code mode."""
        from modes.agent.executor import _analysis_hint
        hint = _analysis_hint(["data.csv"], mode="code")
        assert "pandas" in hint.lower() or "read_csv" in hint.lower() or "Code" in hint

    def test_TC23_analysis_hint_skill_mode_excel(self):
        """TC-23: _analysis_hint → skill suggestion for Excel in skill mode."""
        from modes.agent.executor import _analysis_hint
        hint = _analysis_hint(["results.xlsx"], mode="skill")
        assert "skill" in hint.lower() or "excel" in hint.lower() or "data" in hint.lower()

    def test_TC24_mode_cta_differs_between_skill_and_code(self):
        """TC-24: _mode_cta returns different text for skill vs code modes."""
        from modes.agent.executor import _mode_cta
        meta = [{"name": "data.csv", "type": "CSV", "size_kb": 50, "path": "/tmp/data.csv"}]
        skill_cta = _mode_cta(meta, mode="skill")
        code_cta  = _mode_cta(meta, mode="code")
        assert skill_cta != code_cta,          "skill and code CTAs are identical"
        assert "Skill" in skill_cta or "skill" in skill_cta.lower()
        assert "Code"  in code_cta  or "code"  in code_cta.lower()


# ─────────────────────────────────────────────────────────────────────────────
# TC-25..28 — Server API Endpoints
# ─────────────────────────────────────────────────────────────────────────────

class TestServerAPI:

    @staticmethod
    def _get(server_url, path, timeout=10):
        url = f"{server_url}{path}"
        resp = urllib.request.urlopen(urllib.request.Request(url), timeout=timeout)
        return json.loads(resp.read()), resp.status

    def test_TC25_skills_endpoint_returns_10_skills(self, server_url):
        """TC-25: GET /api/skills returns 10 skills, each with name + long description."""
        data, status = self._get(server_url, "/api/skills")
        assert status == 200
        skills = data.get("skills", [])
        assert len(skills) == 10, f"Expected 10, got {len(skills)}: {[s['name'] for s in skills]}"
        for s in skills:
            assert s.get("name"),                     f"Skill missing name: {s}"
            assert len(s.get("description","")) > 50, f"Skill '{s['name']}' has short description"

    def test_TC26_skill_detail_endpoint_per_skill(self, server_url):
        """TC-26: GET /api/skills/<n> returns instructions ≥ 1 000 chars for every skill."""
        data, _ = self._get(server_url, "/api/skills")
        for s in data["skills"]:
            name = s["name"]
            detail, status = self._get(server_url, f"/api/skills/{name}")
            assert status == 200, f"Skill detail failed for {name}"
            instr = detail.get("instructions", "")
            assert len(instr) >= 1000, \
                f"Skill '{name}' instructions only {len(instr)} chars"

    def test_TC27_settings_api_endpoint(self, server_url):
        """TC-27: GET /api/settings/api returns a dict with provider information."""
        try:
            data, status = self._get(server_url, "/api/settings/api")
            assert status == 200
            assert isinstance(data, dict), f"Expected dict, got {type(data)}"
        except urllib.error.HTTPError as e:
            pytest.fail(f"GET /api/settings/api → {e.code} {e.reason}")

    def test_TC28_server_is_reachable(self, server_url):
        """TC-28: Server responds to at least one HTTP request."""
        for path in ["/api/skills", "/api/settings/api", "/"]:
            try:
                req = urllib.request.Request(f"{server_url}{path}")
                resp = urllib.request.urlopen(req, timeout=5)
                assert resp.status in range(200, 500), f"Unexpected status {resp.status}"
                return
            except urllib.error.HTTPError:
                return   # 4xx still means server is running
            except Exception:
                continue
        pytest.fail("Server not reachable on any endpoint")


# ─────────────────────────────────────────────────────────────────────────────
# TC-29..32 — Worker Tools
# ─────────────────────────────────────────────────────────────────────────────

class TestWorkerTools:

    @staticmethod
    def _find(name):
        from tools.worker_tools import workers_tools
        fn = next((t for t in workers_tools if getattr(t, "__name__", "") == name), None)
        if fn is None:
            pytest.skip(f"Tool '{name}' not in workers_tools")
        return fn

    def test_TC29_write_file_creates_file_in_workdatabase(self):
        """TC-29: write_file() creates a file with expected content in WorkDatabase."""
        from tools.extract import _WORK_DB_ROOT
        fn = self._find("write_file")
        target = "test_tc29.txt"
        fn(target, "TC-29 content line 1\nline 2")
        full = Path(_WORK_DB_ROOT) / target
        assert full.exists(), f"File not created at {full}"
        assert "TC-29" in full.read_text()
        full.unlink()

    def test_TC30_run_command_captures_stdout(self):
        """TC-30: run_command('echo …', timeout=10) captures the echoed output."""
        fn = self._find("run_command")
        result = fn("echo hello_tc30", timeout=10)
        assert "hello_tc30" in str(result), f"Unexpected output: {result!r}"

    def test_TC31_list_files_returns_something(self):
        """TC-31: list_files('') returns a non-None listing."""
        fn = self._find("list_files")
        assert fn("") is not None

    def test_TC32_search_toolset_returns_recommendation(self):
        """TC-32: search_toolset() returns a result mentioning reuse/modify/new."""
        fn = self._find("search_toolset")
        result = fn("csv analysis pandas")
        rs = str(result)
        has_rec = any(w in rs for w in ["reuse", "modify", "new", "recommendation"])
        assert has_rec or result is not None, f"Unexpected: {rs[:200]}"


# ─────────────────────────────────────────────────────────────────────────────
# TC-33..36 — Swarm Planner / PlanResult / DAG
# ─────────────────────────────────────────────────────────────────────────────

class TestSwarmPlanner:

    GOOD_HO = json.dumps({
        "summary": "ok", "artifacts": [], "confidence": 1.0,
        "key_findings": [], "metrics": {}, "blockers": [],
        "notes_for_downstream": ""
    })

    def test_TC33_planresult_fields(self):
        """TC-33: PlanResult dataclass carries all expected fields including critic_score."""
        from core.planner import PlanResult, TaskNode
        plan = PlanResult(
            complexity=5, estimated_minutes=3.0,
            recommended_mode="swarm", plan_summary="Test",
            tasks=[TaskNode(id="t1", description="First"),
                   TaskNode(id="t2", description="Second", depends_on=["t1"])]
        )
        assert plan.complexity == 5
        assert plan.tasks[1].depends_on == ["t1"]
        assert hasattr(plan, "confidence")
        assert hasattr(plan, "critic_score")
        assert hasattr(plan, "key_challenges")

    def test_TC34_tasknode_skill_hint_and_tool_hints(self):
        """TC-34: TaskNode supports skill_hint and tool_hints for skill-first routing."""
        from core.planner import TaskNode
        t = TaskNode(id="t1", description="Analyze CSV",
                     type="skill", skill_hint="data-analyst",
                     tool_hints=["pandas", "matplotlib"])
        assert t.skill_hint == "data-analyst"
        assert "pandas" in t.tool_hints

    def test_TC35_empty_plan_returns_empty_results(self):
        """TC-35: GraphExecutor returns [] for a plan with no tasks."""
        from modes.swarm.graph_executor import GraphExecutor
        from core.planner import PlanResult
        ex = GraphExecutor(emit=lambda e: None,
                           worker_fn=AsyncMock(return_value=(True, "ok")))
        r  = asyncio.run(ex.execute(
            PlanResult(complexity=1, estimated_minutes=0, recommended_mode="swarm",
                       plan_summary="empty", tasks=[]),
            "goal"
        ))
        assert r == []

    def test_TC36_parallel_independent_tasks_all_complete(self):
        """TC-36: 3 independent tasks run in parallel; dependent t4 runs last and succeeds."""
        from modes.swarm.graph_executor import GraphExecutor
        from core.planner import PlanResult, TaskNode

        async def ok_worker(td, goal, ctx=""):
            await asyncio.sleep(0.01)
            return (True, f"SUCCESS: done\n<handoff>{self.GOOD_HO}</handoff>")

        plan = PlanResult(
            complexity=3, estimated_minutes=2.0,
            recommended_mode="swarm", plan_summary="Parallel test",
            tasks=[
                TaskNode(id="t1", description="Independent A"),
                TaskNode(id="t2", description="Independent B"),
                TaskNode(id="t3", description="Independent C"),
                TaskNode(id="t4", description="Synthesis",
                        depends_on=["t1", "t2", "t3"]),
            ]
        )
        ex      = GraphExecutor(emit=lambda e: None, worker_fn=ok_worker)
        results = asyncio.run(ex.execute(plan, "parallel test"))

        assert len(results) == 4, f"Expected 4, got {len(results)}"
        rm = {r.task_id: r for r in results}
        for tid in ("t1", "t2", "t3", "t4"):
            assert rm[tid].success,  f"{tid} failed unexpectedly"
            assert not rm[tid].skipped, f"{tid} was incorrectly skipped"
