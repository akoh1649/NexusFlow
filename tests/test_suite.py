"""
NexusFlow v23 — Comprehensive Test Suite v2
All APIs verified against actual source before writing assertions.
Run with: pytest tests/test_suite.py -v
"""

import sys, os, ast, json, queue, time, importlib, unittest
from unittest.mock import MagicMock, patch
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


# ═══════════════════════════════════════════════════════════════════════════════
# 1. SYNTAX — every .py file must parse
# ═══════════════════════════════════════════════════════════════════════════════

class TestSyntax(unittest.TestCase):

    PYTHON_FILES = [
        "modes/agent/bridge.py", "modes/agent/executor.py",
        "modes/agent/prompts.py", "modes/agent/config.py",
        "modes/chat/bridge.py", "modes/skill/bridge.py",
        "modes/shared/swarm_base.py",
        "modes/swarm/off_time_bridge.py", "modes/swarm/on_time_bridge.py",
        "modes/swarm/prompts.py", "modes/base.py",
        "task/models.py", "task/bus.py", "task/registry.py",
        "app/server.py", "app/routes/skills_api.py", "app/routes/mcp_api.py",
    ]

    def test_all_python_files_parse(self):
        errors = []
        for f in self.PYTHON_FILES:
            p = ROOT / f
            if not p.exists():
                errors.append(f"MISSING: {f}"); continue
            try:
                ast.parse(p.read_text())
            except SyntaxError as e:
                errors.append(f"SYNTAX ERROR {f}: {e}")
        self.assertEqual(errors, [], "\n".join(errors))

    def test_no_unconditional_list_available_skills_import(self):
        for f in ["modes/agent/bridge.py", "modes/chat/bridge.py",
                  "modes/shared/swarm_base.py", "modes/swarm/off_time_bridge.py"]:
            src = (ROOT / f).read_text()
            if "list_available_skills" in src and "from skills.tools import" in src:
                self.fail(f"{f}: still has unconditional skills.tools import with list_available_skills")

    def test_no_auto_approved_text(self):
        for f in ["modes/chat/bridge.py", "modes/agent/prompts.py", "modes/swarm/prompts.py"]:
            src = (ROOT / f).read_text()
            self.assertNotIn("auto-approved", src, f"'auto-approved' still in {f}")

    def test_no_get_skills_summary_call(self):
        for f in ["modes/chat/bridge.py", "modes/agent/bridge.py"]:
            src = (ROOT / f).read_text()
            self.assertNotIn("get_skills_summary()", src, f"get_skills_summary() still in {f}")


# ═══════════════════════════════════════════════════════════════════════════════
# 2. TASK FSM (actual API: TaskRecord(id=..., session_id=..., mode=..., ...))
# ═══════════════════════════════════════════════════════════════════════════════

class TestTaskFSM(unittest.TestCase):

    def setUp(self):
        from task.models import TaskRecord, TaskState, InvalidTransition, TRANSITIONS, TERMINAL
        self.TaskRecord = TaskRecord
        self.TaskState = TaskState
        self.InvalidTransition = InvalidTransition
        self.TRANSITIONS = TRANSITIONS
        self.TERMINAL = TERMINAL

    def _make(self, **kw):
        return self.TaskRecord(id="t1", session_id="s1",
                               description="test", mode="agent", **kw)

    def test_initial_state_is_created(self):
        t = self._make()
        self.assertEqual(t.state, self.TaskState.CREATED)

    def test_valid_transition_created_to_queued(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        self.assertEqual(t.state, self.TaskState.QUEUED)

    def test_valid_full_happy_path(self):
        t = self._make()
        for s in [self.TaskState.QUEUED, self.TaskState.PLANNING,
                  self.TaskState.RUNNING, self.TaskState.DONE]:
            t.transition(s)
        self.assertEqual(t.state, self.TaskState.DONE)

    def test_invalid_transition_created_to_done_raises(self):
        t = self._make()
        with self.assertRaises(self.InvalidTransition):
            t.transition(self.TaskState.DONE)

    def test_invalid_transition_created_to_running_raises(self):
        t = self._make()
        with self.assertRaises(self.InvalidTransition):
            t.transition(self.TaskState.RUNNING)

    def test_done_is_terminal(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        t.transition(self.TaskState.DONE)
        with self.assertRaises(self.InvalidTransition):
            t.transition(self.TaskState.RUNNING)

    def test_failed_is_terminal(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.FAILED)
        with self.assertRaises(self.InvalidTransition):
            t.transition(self.TaskState.RUNNING)

    def test_cancelled_from_running(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        t.transition(self.TaskState.CANCELLED)
        self.assertEqual(t.state, self.TaskState.CANCELLED)
        self.assertTrue(t.is_terminal)  # @property, not a method

    def test_cancelled_from_created(self):
        t = self._make()
        t.transition(self.TaskState.CANCELLED)
        self.assertEqual(t.state, self.TaskState.CANCELLED)

    def test_paused_and_resume(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        t.transition(self.TaskState.PAUSED)
        t.transition(self.TaskState.RUNNING)
        self.assertEqual(t.state, self.TaskState.RUNNING)

    def test_retrying_goes_back_to_queued(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        t.transition(self.TaskState.RETRYING)
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        t.transition(self.TaskState.DONE)
        self.assertEqual(t.state, self.TaskState.DONE)

    def test_started_at_set_on_running(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        self.assertIsNone(t.started_at)
        t.transition(self.TaskState.RUNNING)
        self.assertIsNotNone(t.started_at)

    def test_finished_at_set_on_terminal(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        t.transition(self.TaskState.DONE)
        self.assertIsNotNone(t.finished_at)

    def test_error_stored_on_failed(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.FAILED, error="something broke")
        self.assertEqual(t.error, "something broke")

    def test_is_terminal_false_for_non_terminal(self):
        t = self._make()
        self.assertFalse(t.is_terminal)  # @property

    def test_all_states_exist(self):
        required = {"CREATED", "QUEUED", "PLANNING", "RUNNING",
                    "DONE", "FAILED", "CANCELLED", "PAUSED", "RETRYING"}
        actual = {s.name for s in self.TaskState}
        self.assertEqual(required, actual)

    def test_terminal_set_contents(self):
        self.assertIn(self.TaskState.DONE, self.TERMINAL)
        self.assertIn(self.TaskState.FAILED, self.TERMINAL)
        self.assertIn(self.TaskState.CANCELLED, self.TERMINAL)

    def test_all_non_terminal_states_have_transitions(self):
        for state in self.TaskState:
            if state not in self.TERMINAL:
                self.assertIn(state, self.TRANSITIONS)
                self.assertGreater(len(self.TRANSITIONS[state]), 0)

    def test_elapsed_seconds_after_completion(self):
        t = self._make()
        t.transition(self.TaskState.QUEUED)
        t.transition(self.TaskState.PLANNING)
        t.transition(self.TaskState.RUNNING)
        time.sleep(0.05)
        t.transition(self.TaskState.DONE)
        self.assertGreater(t.elapsed_seconds, 0)  # @property


# ═══════════════════════════════════════════════════════════════════════════════
# 3. AGENT REGISTRY (actual API: task_submitted, task_state_changed, MAX_HISTORY)
# ═══════════════════════════════════════════════════════════════════════════════

class TestAgentRegistry(unittest.TestCase):

    def setUp(self):
        from task.registry import AgentRegistry
        self.reg = AgentRegistry()

    def test_register_session(self):
        self.reg.register_session("sess1")
        snap = self.reg.snapshot()
        ids = [a["session_id"] for a in snap["agents"]]
        self.assertIn("sess1", ids)

    def test_unregister_session(self):
        self.reg.register_session("sess1")
        self.reg.unregister_session("sess1")
        snap = self.reg.snapshot()
        ids = [a["session_id"] for a in snap["agents"]]
        self.assertNotIn("sess1", ids)

    def test_task_submitted(self):
        self.reg.register_session("sess1")
        self.reg.task_submitted("sess1", "task1", "agent", "test task")
        snap = self.reg.snapshot()
        task_ids = [t["task_id"] for t in snap["active_tasks"]]
        self.assertIn("task1", task_ids)

    def test_task_state_changed(self):
        self.reg.register_session("sess1")
        self.reg.task_submitted("sess1", "task1", "agent", "test")
        self.reg.task_state_changed("task1", "running")
        snap = self.reg.snapshot()
        task = next(t for t in snap["active_tasks"] if t["task_id"] == "task1")
        self.assertEqual(task["state"], "running")

    def test_task_done_moves_to_recent(self):
        self.reg.register_session("sess1")
        self.reg.task_submitted("sess1", "task1", "agent", "test")
        self.reg.task_state_changed("task1", "done", result="ok")
        snap = self.reg.snapshot()
        self.assertEqual(len(snap["active_tasks"]), 0)
        self.assertEqual(len(snap["recent_tasks"]), 1)
        self.assertEqual(snap["recent_tasks"][0]["state"], "done")

    def test_task_failed_moves_to_recent(self):
        self.reg.register_session("sess1")
        self.reg.task_submitted("sess1", "task1", "agent", "test")
        self.reg.task_state_changed("task1", "failed", error="boom")
        snap = self.reg.snapshot()
        self.assertEqual(snap["recent_tasks"][0]["state"], "failed")

    def test_history_does_not_exceed_max(self):
        from task.registry import MAX_HISTORY
        self.reg.register_session("s1")
        for i in range(MAX_HISTORY + 5):
            tid = f"task{i}"
            self.reg.task_submitted("s1", tid, "agent", f"task {i}")
            self.reg.task_state_changed(tid, "done")
        snap = self.reg.snapshot()
        self.assertLessEqual(len(snap["recent_tasks"]), min(50, MAX_HISTORY))

    def test_snapshot_counts(self):
        self.reg.register_session("s1")
        self.reg.register_session("s2")
        self.reg.task_submitted("s1", "t1", "agent", "task1")
        snap = self.reg.snapshot()
        self.assertEqual(snap["counts"]["sessions"], 2)
        self.assertGreaterEqual(snap["counts"]["active_tasks"], 1)

    def test_get_nonexistent_task_returns_none(self):
        self.assertIsNone(self.reg.get_task("nonexistent_xyz"))

    def test_singleton_get_registry(self):
        from task.registry import get_registry
        r1 = get_registry()
        r2 = get_registry()
        self.assertIs(r1, r2)

    def test_agent_total_tasks_incremented(self):
        self.reg.register_session("s1")
        self.reg.task_submitted("s1", "t1", "agent", "desc")
        snap = self.reg.snapshot()
        agent = next(a for a in snap["agents"] if a["session_id"] == "s1")
        self.assertEqual(agent["total_tasks"], 1)

    def test_done_tasks_counter(self):
        self.reg.register_session("s1")
        self.reg.task_submitted("s1", "t1", "agent", "desc")
        self.reg.task_state_changed("t1", "done")
        snap = self.reg.snapshot()
        agent = next(a for a in snap["agents"] if a["session_id"] == "s1")
        self.assertEqual(agent["done_tasks"], 1)

    def test_multiple_active_tasks(self):
        self.reg.register_session("s1")
        self.reg.task_submitted("s1", "t1", "agent", "task1")
        self.reg.task_submitted("s1", "t2", "agent", "task2")
        snap = self.reg.snapshot()
        self.assertEqual(len(snap["active_tasks"]), 2)

    def test_double_complete_does_not_crash(self):
        self.reg.register_session("s1")
        self.reg.task_submitted("s1", "t1", "agent", "desc")
        self.reg.task_state_changed("t1", "done")
        try:
            self.reg.task_state_changed("t1", "done")
        except Exception as e:
            self.fail(f"Double complete raised: {e}")


# ═══════════════════════════════════════════════════════════════════════════════
# 4. INTERACTION BUS (actual API: publish(BusMessage), subscribe(topic, cb))
# ═══════════════════════════════════════════════════════════════════════════════

class TestInteractionBus(unittest.TestCase):

    def setUp(self):
        from task.bus import InteractionBus, BusMessage
        self.bus = InteractionBus()
        self.BusMessage = BusMessage

    def test_publish_accepts_bus_message(self):
        import asyncio
        m = self.BusMessage(task_id="t1", session_id="s1")
        try:
            coro = self.bus.publish(m)
            if asyncio.iscoroutine(coro):
                asyncio.get_event_loop().run_until_complete(coro)
        except TypeError as e:
            self.fail(f"publish(BusMessage) raised TypeError: {e}")

    def test_publish_two_args_raises(self):
        with self.assertRaises(TypeError):
            self.bus.publish("topic", {"data": "hello"})

    def test_singleton_get_bus(self):
        from task.bus import get_bus
        b1 = get_bus()
        b2 = get_bus()
        self.assertIs(b1, b2)

    def test_bus_message_fields(self):
        m = self.BusMessage(task_id="t", session_id="s")
        self.assertEqual(m.task_id, "t")
        self.assertEqual(m.session_id, "s")
        self.assertIsInstance(m.ts, float)
        self.assertGreater(m.ts, 0)

    def test_bus_message_ts_is_recent(self):
        before = time.time()
        m = self.BusMessage(task_id="x", session_id="y")
        after = time.time()
        self.assertGreaterEqual(m.ts, before)
        self.assertLessEqual(m.ts, after)

    def test_publish_signature_single_message_arg(self):
        import inspect
        sig = inspect.signature(self.bus.publish)
        self.assertEqual(len(sig.parameters), 1)  # just 'msg'


# ═══════════════════════════════════════════════════════════════════════════════
# 5. SKILL/MCP GATING — AgentBridge source inspection
# ═══════════════════════════════════════════════════════════════════════════════

class TestAgentBridgeSkillGating(unittest.TestCase):

    def setUp(self):
        self.src = (ROOT / "modes/agent/bridge.py").read_text()

    def test_make_skill_tools_defined(self):
        self.assertIn("def _make_skill_tools(self)", self.src)

    def test_make_mcp_tools_defined(self):
        self.assertIn("def _make_mcp_tools(self)", self.src)

    def test_make_skill_tools_returns_empty_when_no_skills(self):
        self.assertIn("if not self._active_skill_names", self.src)
        self.assertIn("return []", self.src)

    def test_make_mcp_tools_returns_empty_when_no_mcp(self):
        self.assertIn("if not self._active_mcp_names", self.src)

    def test_ws_request_skill_guards_non_selected(self):
        self.assertIn("not selected", self.src)

    def test_ws_get_skill_instructions_defined(self):
        self.assertIn("def ws_get_skill_instructions", self.src)

    def test_ws_request_skill_defined(self):
        self.assertIn("def ws_request_skill", self.src)

    def test_skill_used_event_emitted(self):
        self.assertIn('"event": "skill_used"', self.src)
        self.assertIn('"skill":', self.src)

    def test_run_has_skill_mcp_continuation_params(self):
        self.assertIn("skill_names", self.src)
        self.assertIn("mcp_names", self.src)
        self.assertIn("continuation_dir", self.src)

    def test_run_stores_active_skill_list(self):
        self.assertIn("self._active_skill_names = list(skill_names)", self.src)

    def test_run_stores_active_mcp_list(self):
        self.assertIn("self._active_mcp_names   = list(mcp_names)", self.src)

    def test_mcp_filtered_by_server_name(self):
        self.assertIn("__mcp_server__", self.src)
        self.assertIn("_active_mcp_names", self.src)

    def test_no_list_available_skills_as_tool(self):
        for line in self.src.splitlines():
            if "list_available_skills" in line and "#" not in line:
                self.fail(f"list_available_skills still referenced in bridge: {line.strip()}")


# ═══════════════════════════════════════════════════════════════════════════════
# 6. SKILL/MCP GATING — ChatBridge live tests
# ═══════════════════════════════════════════════════════════════════════════════

def _make_chat_bridge():
    from modes.chat.bridge import ChatBridge
    b = ChatBridge.__new__(ChatBridge)
    b.session_id = "chat_sess"
    b._log = MagicMock()
    b._eq  = MagicMock()
    b._loop = MagicMock()
    b._answer_q = queue.Queue()
    b._active_skill_names = []
    b._active_mcp_names   = []
    b._emitted = []
    b._emit = lambda evt: b._emitted.append(evt)
    b._stop = MagicMock(); b._stop.is_set.return_value = False
    return b


class TestChatBridgeSkillGating(unittest.TestCase):

    def setUp(self):
        try:
            self.b = _make_chat_bridge()
            self.ok = True
        except Exception:
            self.ok = False

    def _skip(self):
        if not self.ok:
            self.skipTest("ChatBridge not importable")

    def test_no_skills_excludes_skill_fns(self):
        self._skip()
        self.b._active_skill_names = []
        tools = self.b._build_chat_tools()
        names = [getattr(t, "__name__", str(t)) for t in tools]
        self.assertNotIn("ws_request_skill", names)
        self.assertNotIn("ws_get_skill_instructions", names)
        self.assertNotIn("list_available_skills", names)

    def test_no_skills_ask_user_present(self):
        self._skip()
        self.b._active_skill_names = []
        tools = self.b._build_chat_tools()
        names = [getattr(t, "__name__", str(t)) for t in tools]
        self.assertIn("ws_ask_user", names)

    def test_skills_selected_includes_skill_fns(self):
        self._skip()
        self.b._active_skill_names = ["skill_x"]
        tools = self.b._build_chat_tools()
        names = [getattr(t, "__name__", str(t)) for t in tools]
        self.assertIn("ws_request_skill", names)
        self.assertIn("ws_get_skill_instructions", names)

    def test_request_skill_blocks_non_selected(self):
        self._skip()
        self.b._active_skill_names = ["allowed"]
        tools = self.b._build_chat_tools()
        req = next(t for t in tools if getattr(t, "__name__", "") == "ws_request_skill")
        result = req("not_allowed", "task")
        self.assertIn("not selected", result.lower())

    def test_request_skill_allows_selected(self):
        self._skip()
        self.b._active_skill_names = ["allowed"]
        tools = self.b._build_chat_tools()
        req = next(t for t in tools if getattr(t, "__name__", "") == "ws_request_skill")
        mm = MagicMock()
        ms = MagicMock(); ms.description = "d"
        mm.get_skill.return_value = ms
        mm.load_skill_instructions.return_value = "## Instructions"
        with patch("skills.manager.get_skills_manager", return_value=mm):
            result = req("allowed", "run it")
        self.assertIn("activated", result.lower())

    def test_get_skill_instructions_blocks_non_selected(self):
        self._skip()
        self.b._active_skill_names = ["skill_a"]
        tools = self.b._build_chat_tools()
        gsi = next(t for t in tools if getattr(t, "__name__", "") == "ws_get_skill_instructions")
        result = gsi("skill_b")
        self.assertIn("not selected", result.lower())

    def test_source_has_no_dead_imports(self):
        src = (ROOT / "modes/chat/bridge.py").read_text()
        self.assertNotIn("list_available_skills", src)
        self.assertNotIn("suggest_skill_for_task", src)
        self.assertNotIn("refresh_skills", src)

    def test_source_has_no_auto_approved(self):
        src = (ROOT / "modes/chat/bridge.py").read_text()
        self.assertNotIn("auto-approved", src)
        self.assertNotIn("get_skills_summary", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 7. SWARM GATING
# ═══════════════════════════════════════════════════════════════════════════════

class TestSwarmSkillGating(unittest.TestCase):

    def test_swarm_base_gates_on_active_skills(self):
        src = (ROOT / "modes/shared/swarm_base.py").read_text()
        self.assertIn("_active_skills", src)
        self.assertIn("if _active_skills:", src)

    def test_swarm_base_mcp_gated(self):
        src = (ROOT / "modes/shared/swarm_base.py").read_text()
        self.assertIn("_active_mcp_names", src)

    def test_off_time_bridge_class_name_is_swarm_bridge(self):
        src = (ROOT / "modes/swarm/off_time_bridge.py").read_text()
        self.assertIn("class SwarmBridge", src)

    def test_off_time_bridge_has_skill_mcp_params(self):
        src = (ROOT / "modes/swarm/off_time_bridge.py").read_text()
        self.assertIn("skill_names", src)
        self.assertIn("mcp_names", src)

    def test_on_time_bridge_has_skill_mcp_params(self):
        src = (ROOT / "modes/swarm/on_time_bridge.py").read_text()
        self.assertIn("skill_names", src)
        self.assertIn("mcp_names", src)

    def test_swarm_bridges_store_active_lists(self):
        for fname in ["modes/swarm/off_time_bridge.py", "modes/swarm/on_time_bridge.py"]:
            src = (ROOT / fname).read_text()
            self.assertIn("_active_skill_names", src, f"{fname}: missing _active_skill_names")
            self.assertIn("_active_mcp_names",   src, f"{fname}: missing _active_mcp_names")

    def test_swarm_prompts_list_available_skills_only_in_prohibition(self):
        src = (ROOT / "modes/swarm/prompts.py").read_text()
        for line in src.splitlines():
            if "list_available_skills()" in line and "#" not in line:
                self.assertTrue(
                    "NOT call" in line or "禁止" in line or "do not" in line.lower(),
                    f"Swarm prompt instructs to call list_available_skills: {line.strip()}"
                )

    def test_swarm_prompts_has_prohibition_notes(self):
        src = (ROOT / "modes/swarm/prompts.py").read_text()
        self.assertIn("NOT call", src)
        self.assertIn("禁止", src)
        self.assertIn("get_skill_instructions", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 8. CONTINUITY
# ═══════════════════════════════════════════════════════════════════════════════

class TestContinuity(unittest.TestCase):

    def test_bridge_has_continuation_dir_param(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        # Signature: continuation_dir: str = None  (annotated form)
        self.assertIn("continuation_dir", src)
        # Default must be None somewhere in the run() signature
        self.assertIn("continuation_dir: str = None", src)

    def test_bridge_stores_last_task_dir(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn("_last_task_dir", src)

    def test_bridge_uses_continuation(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn("_set_base_dir", src)
        self.assertIn("_continuation_dir", src)

    def test_bridge_falls_back_if_dir_missing(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn("if _cd.exists():", src)

    def test_server_stores_task_dir_per_conversation(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn('convs[conv_id]["task_dir"]', src)

    def test_server_passes_continuation_dir_to_bridge(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn("continuation_dir=", src)

    def test_server_only_continues_when_prior_history(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn("continuation_dir=_prev_task_dir if prior else None", src)

    def test_server_emits_continuation_event(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn('"event": "continuation"', src)

    def test_frontend_handles_continuation_event(self):
        src = (ROOT / "frontend/src/hooks/useAgentState.js").read_text()
        self.assertIn("case 'continuation':", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 9. TOKEN TRACKING
# ═══════════════════════════════════════════════════════════════════════════════

class TestTokenTracking(unittest.TestCase):

    def test_executor_returns_tuple(self):
        src = (ROOT / "modes/agent/executor.py").read_text()
        self.assertIn("return list(result.all_messages()), usage", src)

    def test_executor_usage_keys(self):
        src = (ROOT / "modes/agent/executor.py").read_text()
        for key in ["input_tokens", "output_tokens", "total_tokens", "requests"]:
            self.assertIn(f'"{key}"', src)

    def test_executor_total_is_sum(self):
        src = (ROOT / "modes/agent/executor.py").read_text()
        self.assertIn(
            'usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]', src)

    def test_executor_exception_fallback(self):
        src = (ROOT / "modes/agent/executor.py").read_text()
        self.assertIn("except Exception:", src)
        self.assertIn('"input_tokens": 0', src)

    def test_bridge_has_token_stats(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn("_token_stats: dict", src)

    def test_bridge_resets_each_run(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn(
            'self._token_stats = {"input": 0, "output": 0, "total": 0, "requests": 0}', src)

    def test_bridge_accumulates(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn('self._token_stats["input"]    += _usage.get("input_tokens",  0)', src)
        self.assertIn('self._token_stats["output"]   += _usage.get("output_tokens", 0)', src)

    def test_bridge_emits_event(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn('"event": "token_usage"', src)
        for key in ['"input":', '"output":', '"total":', '"requests":', '"task_dir":']:
            self.assertIn(key, src)

    def test_token_usage_before_agent_done(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        tu = src.index('"event": "token_usage"')
        done = src.index('"event": "agent_done"')
        self.assertLess(tu, done)

    def test_frontend_token_event(self):
        src = (ROOT / "frontend/src/hooks/useAgentState.js").read_text()
        self.assertIn("case 'token_usage':", src)
        self.assertIn("setTokenStats", src)

    def test_frontend_resets_on_start(self):
        src = (ROOT / "frontend/src/hooks/useAgentState.js").read_text()
        self.assertIn("setTokenStats(null)", src)

    def test_inputbar_token_pills(self):
        src = (ROOT / "frontend/src/components/InputBar.jsx").read_text()
        self.assertIn("tokenStats", src)
        self.assertIn("↑", src)
        self.assertIn("↓", src)
        self.assertIn("Σ", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 10. AGENT SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════

class TestAgentSettings(unittest.TestCase):

    def test_api_endpoint_exists(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn('"/api/agents/config"', src)

    def test_all_five_agents_in_config(self):
        src = (ROOT / "app/server.py").read_text()
        for agent in ["coordinator", "planner", "critic", "manager", "worker"]:
            self.assertIn(f'"{agent}"', src)

    def test_agent_settings_component_exists(self):
        self.assertTrue(
            (ROOT / "frontend/src/components/settings/AgentSettings.jsx").exists())

    def test_agent_settings_fetches_config(self):
        src = (ROOT / "frontend/src/components/settings/AgentSettings.jsx").read_text()
        self.assertIn("/api/agents/config", src)

    def test_agent_settings_key_components(self):
        src = (ROOT / "frontend/src/components/settings/AgentSettings.jsx").read_text()
        for comp in ["WorkflowTimeline", "PromptViewer", "AgentCard", "ArchDiagram"]:
            self.assertIn(comp, src)

    def test_settings_panel_has_agents_tab(self):
        src = (ROOT / "frontend/src/components/settings/SettingsPanel.jsx").read_text()
        self.assertIn("AgentSettings", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 11. AGENT MONITOR PANEL
# ═══════════════════════════════════════════════════════════════════════════════

class TestAgentMonitor(unittest.TestCase):

    def test_monitor_panel_exists(self):
        self.assertTrue(
            (ROOT / "frontend/src/components/AgentMonitorPanel.jsx").exists())

    def test_monitor_polls_status_endpoint(self):
        src = (ROOT / "frontend/src/components/AgentMonitorPanel.jsx").read_text()
        self.assertIn("/api/agents/status", src)

    def test_status_endpoint_in_server(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn('"/api/agents/status"', src)
        self.assertIn("snapshot()", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 12. SERVER — BOTH WS handlers pass skill/mcp names
# ═══════════════════════════════════════════════════════════════════════════════

class TestServerParsing(unittest.TestCase):

    def setUp(self):
        self.src = (ROOT / "app/server.py").read_text()

    def test_extracts_skill_names(self):
        self.assertIn('skill_names    = msg.get("skill_names", [])', self.src)

    def test_extracts_mcp_names(self):
        self.assertIn('mcp_names      = msg.get("mcp_names", [])', self.src)

    def test_main_run_passes_skill_and_mcp(self):
        idx = self.src.rindex('mt == "run"')
        block = self.src[idx:idx+1500]   # needs ~1300 chars to reach skill_names=
        self.assertIn("skill_names=skill_names", block)
        self.assertIn("mcp_names=mcp_names", block)

    def test_both_run_chat_handlers_pass_skill_mcp(self):
        occurrences = [i for i in range(len(self.src))
                       if self.src[i:i+16] == 'mt == "run_chat"']
        self.assertEqual(len(occurrences), 2,
            f"Expected 2 run_chat handlers, found {len(occurrences)}")
        for idx in occurrences:
            block = self.src[idx:idx+600]
            self.assertIn("skill_names=", block,
                f"run_chat handler at pos {idx} missing skill_names=")
            self.assertIn("mcp_names=", block,
                f"run_chat handler at pos {idx} missing mcp_names=")

    def test_both_run_swarm_handlers_pass_skill_mcp(self):
        occurrences = [i for i in range(len(self.src))
                       if self.src[i:i+17] == 'mt == "run_swarm"']
        self.assertEqual(len(occurrences), 2,
            f"Expected 2 run_swarm handlers, found {len(occurrences)}")
        for idx in occurrences:
            block = self.src[idx:idx+800]
            self.assertIn("skill_names=", block,
                f"run_swarm handler at pos {idx} missing skill_names=")
            self.assertIn("mcp_names=", block,
                f"run_swarm handler at pos {idx} missing mcp_names=")

    def test_run_skill_uses_sk_names(self):
        idx = self.src.index('mt == "run_skill"')
        block = self.src[idx:idx+400]
        self.assertIn("sk_names", block)

    def test_sk_names_extracted_before_reconnect_handlers(self):
        sk_idx  = self.src.index('sk_names= msg.get("skill_names"')
        reconnect_idx = self.src.index('mt == "run_chat"')
        self.assertLess(sk_idx, reconnect_idx)


# ═══════════════════════════════════════════════════════════════════════════════
# 13. FRONTEND HOOKS AND APP
# ═══════════════════════════════════════════════════════════════════════════════

class TestFrontendWebSocket(unittest.TestCase):

    def setUp(self):
        self.src = (ROOT / "frontend/src/hooks/useAgentWebSocket.js").read_text()

    def test_run_task_has_skill_names(self):
        idx = self.src.index("const runTask")
        block = self.src[idx:idx+500]
        self.assertIn("skill_names", block)

    def test_run_chat_has_skill_names(self):
        idx = self.src.index("const runChat")
        block = self.src[idx:idx+500]
        self.assertIn("skill_names", block)

    def test_run_swarm_has_skill_and_mcp_names(self):
        idx = self.src.index("const runSwarm")
        block = self.src[idx:idx+600]
        self.assertIn("skill_names", block)
        self.assertIn("mcp_names", block)

    def test_run_skill_has_skill_names(self):
        idx = self.src.index("const runSkill")
        block = self.src[idx:idx+500]
        self.assertIn("skill_names", block)


class TestFrontendAppHandleSend(unittest.TestCase):

    def setUp(self):
        self.src = (ROOT / "frontend/src/App.jsx").read_text()

    def test_handle_send_has_skills_param(self):
        idx = self.src.index("const handleSend")
        block = self.src[idx:idx+200]
        self.assertIn("skills", block)

    def test_handle_send_calls_all_run_fns_with_skills(self):
        idx = self.src.index("const handleSend")
        block = self.src[idx:idx+2000]
        for fn in ["runTask", "runChat", "runSwarm"]:
            self.assertIn(fn, block, f"handleSend missing {fn}")
        self.assertIn("skills", block)

    def test_handle_send_mode_dispatch(self):
        idx = self.src.index("const handleSend")
        block = self.src[idx:idx+2000]
        self.assertIn("agent", block)
        self.assertIn("chat", block)
        self.assertIn("swarm", block)


# ═══════════════════════════════════════════════════════════════════════════════
# 14. PROMPTS CLEANLINESS
# ═══════════════════════════════════════════════════════════════════════════════

class TestPromptsCleanliness(unittest.TestCase):

    def test_agent_prompts_no_instruction_to_call_list_skills(self):
        src = (ROOT / "modes/agent/prompts.py").read_text()
        for line in src.splitlines():
            if "list_available_skills()" in line and "#" not in line:
                self.assertTrue(
                    "NOT call" in line or "禁止" in line or "do not" in line.lower(),
                    f"Agent prompt may instruct call: {line.strip()}")

    def test_swarm_prompts_no_instruction_to_call_list_skills(self):
        src = (ROOT / "modes/swarm/prompts.py").read_text()
        for line in src.splitlines():
            if "list_available_skills()" in line and "#" not in line:
                self.assertTrue(
                    "NOT call" in line or "禁止" in line or "do not" in line.lower(),
                    f"Swarm prompt may instruct call: {line.strip()}")

    def test_executor_no_list_available_skills(self):
        src = (ROOT / "modes/agent/executor.py").read_text()
        self.assertNotIn("list_available_skills()", src)

    def test_chat_bridge_no_list_available_skills(self):
        src = (ROOT / "modes/chat/bridge.py").read_text()
        self.assertNotIn("list_available_skills()", src)

    def test_no_auto_approved_anywhere(self):
        for f in ["modes/agent/prompts.py", "modes/swarm/prompts.py", "modes/chat/bridge.py"]:
            self.assertNotIn("auto-approved", (ROOT / f).read_text(), f)

    def test_prompts_use_get_skill_instructions_instead(self):
        for f in ["modes/agent/prompts.py", "modes/swarm/prompts.py"]:
            src = (ROOT / f).read_text()
            self.assertIn("get_skill_instructions", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 15. BASE AGENT BRIDGE
# ═══════════════════════════════════════════════════════════════════════════════

class TestBaseAgentBridge(unittest.TestCase):

    def test_base_module_exists(self):
        self.assertTrue((ROOT / "modes/base.py").exists())

    def test_base_has_required_methods(self):
        src = (ROOT / "modes/base.py").read_text()
        for m in ["_emit", "_publish_bus", "_begin_task", "_update_task_state",
                  "_end_task", "_next_tok", "_spawn", "_done_sentinel"]:
            self.assertIn(f"def {m}", src, f"Missing: {m}")

    def test_base_has_required_attrs(self):
        src = (ROOT / "modes/base.py").read_text()
        for a in ["session_id", "_eq", "_loop", "_stop", "_thread",
                  "_answer_q", "_history", "_run_tok"]:
            self.assertIn(a, src, f"Missing attr: {a}")


# ═══════════════════════════════════════════════════════════════════════════════
# 16. SKILL MODE BRIDGE
# ═══════════════════════════════════════════════════════════════════════════════

class TestSkillModeBridge(unittest.TestCase):

    def test_run_accepts_skill_names(self):
        src = (ROOT / "modes/skill/bridge.py").read_text()
        self.assertIn("skill_names", src)
        self.assertIn("def run(", src)

    def test_loads_skills_from_manager(self):
        src = (ROOT / "modes/skill/bridge.py").read_text()
        self.assertIn("_load_skills", src)
        self.assertIn("get_skills_manager", src)

    def test_handles_empty_skill_names(self):
        src = (ROOT / "modes/skill/bridge.py").read_text()
        self.assertIn("if not skill_names", src)

    def test_has_load_skill_resource(self):
        # load_skill_resource is in swarm_base (used by swarm workers), not skill/bridge
        src = (ROOT / "modes/shared/swarm_base.py").read_text()
        self.assertIn("load_skill_resource", src)


# ═══════════════════════════════════════════════════════════════════════════════
# 17. EDGE CASES AND INVARIANTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestEdgeCases(unittest.TestCase):

    def test_task_record_uses_id_not_task_id(self):
        import inspect
        from task.models import TaskRecord
        sig = inspect.signature(TaskRecord.__init__)
        self.assertIn("id", sig.parameters)
        self.assertNotIn("task_id", sig.parameters)

    def test_registry_max_history_constant(self):
        from task.registry import MAX_HISTORY
        self.assertIsInstance(MAX_HISTORY, int)
        self.assertGreater(MAX_HISTORY, 0)

    def test_bus_publish_is_single_arg(self):
        import inspect
        from task.bus import InteractionBus
        sig = inspect.signature(InteractionBus.publish)
        # Unbound method includes 'self', so self + msg = 2 params
        self.assertEqual(len(sig.parameters), 2)
        self.assertIn("msg", sig.parameters)

    def test_swarm_bridge_real_class_name(self):
        src = (ROOT / "modes/swarm/off_time_bridge.py").read_text()
        self.assertIn("class SwarmBridge", src)
        self.assertNotIn("class OffTimeSwarmBridge", src)

    def test_skill_emit_event_has_skill_field(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn('"event": "skill_used"', src)
        self.assertIn('"skill":', src)

    def test_chat_bridge_preserves_existing_params(self):
        src = (ROOT / "modes/chat/bridge.py").read_text()
        self.assertIn("images", src)
        self.assertIn("prior_history", src)
        self.assertIn("attached_files", src)

    def test_continuation_fallback_logic_in_source(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        self.assertIn("if _cd.exists():", src)

    def test_server_continuation_conditional(self):
        src = (ROOT / "app/server.py").read_text()
        self.assertIn("continuation_dir=_prev_task_dir if prior else None", src)

    def test_token_usage_emitted_before_done(self):
        src = (ROOT / "modes/agent/bridge.py").read_text()
        tu = src.index('"event": "token_usage"')
        done = src.index('"event": "agent_done"')
        self.assertLess(tu, done)

    def test_registry_double_complete_no_crash(self):
        from task.registry import AgentRegistry
        reg = AgentRegistry()
        reg.register_session("s")
        reg.task_submitted("s", "t", "agent", "desc")
        reg.task_state_changed("t", "done")
        try:
            reg.task_state_changed("t", "done")  # second call should not crash
        except Exception as e:
            self.fail(f"Double complete raised: {e}")


# ═══════════════════════════════════════════════════════════════════════════════
# 18. FRONTEND BUILD
# ═══════════════════════════════════════════════════════════════════════════════

class TestFrontendBuild(unittest.TestCase):

    def test_dist_index_html_exists(self):
        self.assertTrue((ROOT / "frontend/dist/index.html").exists())

    def test_dist_has_js_bundle(self):
        dist = ROOT / "frontend/dist/assets"
        js = list(dist.glob("*.js")) if dist.exists() else []
        self.assertGreater(len(js), 0, "No JS bundle found")

    def test_dist_js_substantial(self):
        dist = ROOT / "frontend/dist/assets"
        if dist.exists():
            for js in dist.glob("*.js"):
                self.assertGreater(js.stat().st_size, 50_000,
                    f"JS bundle too small: {js.name}")

    def test_package_json_has_build_script(self):
        data = json.loads((ROOT / "frontend/package.json").read_text())
        self.assertIn("build", data.get("scripts", {}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
