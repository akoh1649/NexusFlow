/**
 * hooks/useAgentState.js
 *
 * Extracts the 400-line handleEvent switch from App.jsx.
 * App becomes pure layout; all agent state logic lives here.
 *
 * Returns: { agentState, handlers, wsActions }
 *   agentState  — all reactive state (running, swarmTasks, llmStatus, etc.)
 *   handlers    — callbacks App passes to child components
 *   wsActions   — { send, runTask, runChat, runSkill, runSwarm, ... }
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useAgentWebSocket } from './useAgentWebSocket';

const IDLE_STATUS = { active: false, phase: 'idle', model: '', startTime: null };

function resetStatus(s) { return { ...s, active: false, phase: 'idle' }; }

export function useAgentState({ activeConvRef, modelsRef, uiModeRef, modeRef, addMessage, updateMessageById, onConfigReloaded, lang = 'zh' }) {

  const [running,       setRunning]       = useState(false);
  const [pendingPlan,   setPendingPlan]   = useState(null);
  const [swarmTasks,    setSwarmTasks]    = useState([]);
  const [swarmStatuses, setSwarmStatuses] = useState({});
  const [swarmResults,  setSwarmResults]  = useState({});
  const [swarmWorkers,  setSwarmWorkers]  = useState({});
  const [swarmInboxLog, setSwarmInboxLog] = useState([]);
  // ── Skill graph state ──────────────────────────────────────────────────────
  const [skillTasks,    setSkillTasks]    = useState([]);
  const [skillStatuses, setSkillStatuses] = useState({});
  const [skillResults,  setSkillResults]  = useState({});
  const [skillSkills,   setSkillSkills]   = useState([]); // [{name, reason}]
  const [llmStatus,     setLLMStatus]     = useState(IDLE_STATUS);
  const [taskNotifyCount, setTaskNotifyCount] = useState(0);
  const [tokenStats,     setTokenStats]     = useState(null);  // {input,output,total,requests,task_dir}
  const [newTaskEvent,    setNewTaskEvent]    = useState(null);
  // M4: mode escalation suggestion from Chat bridge
  const [suggestMode,    setSuggestMode]    = useState(null); // {mode,reason_zh,reason_en,confidence}

  const agentMsgIdRef        = useRef(null);
  const askMsgIdRef          = useRef(null);
  const taskMsgMapRef        = useRef({});
  const swarmTaskMsgMapRef   = useRef({});
  const planStatusMsgIdRef   = useRef(null);

  // Helper: get the coordinator model for the current mode
  const getModel = useCallback((role = 'coordinator') => {
    const m = modelsRef.current;
    const base = uiModeRef.current?.split('_')[0] || 'agent';
    return (m[base] || m.agent)?.[role] || '';
  }, [modelsRef, uiModeRef]);

  // Full reset between runs / conversation switches
  const resetRunState = useCallback(() => {
    agentMsgIdRef.current      = null;
    askMsgIdRef.current        = null;
    taskMsgMapRef.current      = {};
    swarmTaskMsgMapRef.current = {};
    planStatusMsgIdRef.current = null;
    setPendingPlan(null);
    setSwarmTasks([]);
    setSwarmStatuses({});
    setSwarmResults({});
    setSwarmWorkers({});
    setSwarmInboxLog([]);
    setSkillTasks([]);
    setSkillStatuses({});
    setSkillResults({});
    setSkillSkills([]);
  }, []);

  // ── WS event handler ────────────────────────────────────────────────────────
  const handleEvent = useCallback((evt) => {
    const cid = activeConvRef.current;

    switch (evt.event) {

      case 'connected': break;

      case 'start':
        setRunning(true);
        resetRunState();
        setTokenStats(null);
        setLLMStatus({ active: true, phase: 'coordinating', model: getModel('coordinator'), startTime: Date.now() });
        break;

      case 'done':
      case 'stopped':
        setRunning(false);
        setLLMStatus(resetStatus);
        resetRunState();
        break;

      case 'token_usage':
        setTokenStats({
          input:    evt.input    || 0,
          output:   evt.output   || 0,
          total:    evt.total    || 0,
          requests: evt.requests || 0,
          task_dir: evt.task_dir || '',
        });
        break;

      case 'error': {
        setRunning(false);
        setLLMStatus(s => ({ ...s, active: false, phase: 'error' }));
        resetRunState();
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'error', content: evt.message || '未知错误', timestamp: Date.now() });
        break;
      }

      case 'thinking': break;

      // ── Phase indicator chips (agent/skill/swarm layer) ──────────────────
      case 'step':
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'agent_phase', icon: evt.icon || '⚙️', text: evt.text || '', stepType: evt.stepType || 'phase', timestamp: Date.now() });
        break;

      case 'task_auto_saved':
        setNewTaskEvent(evt);
        setTaskNotifyCount(n => n + 1);
        break;

      // ── Planning ─────────────────────────────────────────────────────────
      case 'planning_start': {
        if (!cid) break;
        const planMsgId = crypto.randomUUID();
        addMessage(cid, { id: planMsgId, role: 'assistant', type: 'planning_status', text: evt.message || '🧠 Planning Agent 正在分析任务…', timestamp: Date.now() });
        planStatusMsgIdRef.current = planMsgId;
        setLLMStatus(s => ({ ...s, phase: 'planning', model: getModel('coordinator') }));
        break;
      }
      case 'planning_thinking': {
        if (!cid) break;
        const pid = planStatusMsgIdRef.current;
        if (pid) {
          updateMessageById(cid, pid, m => ({ ...m, text: evt.message, timestamp: Date.now() }));
        } else {
          const newId = crypto.randomUUID();
          addMessage(cid, { id: newId, role: 'assistant', type: 'planning_status', text: evt.message, timestamp: Date.now() });
          planStatusMsgIdRef.current = newId;
        }
        break;
      }
      case 'planning_done':
        planStatusMsgIdRef.current = null;
        setLLMStatus(s => ({ ...s, phase: 'plan_ready' }));
        break;

      case 'plan_ready':
      case 'swarm_plan_ready':
        setPendingPlan({ plan: evt.plan, message: evt.message });
        setLLMStatus(s => ({ ...s, phase: 'awaiting_confirm' }));
        break;

      case 'plan_confirmed': {
        // Persist the confirmed plan as a permanent message in chat history
        // so it remains visible after the PlanningCard popup is dismissed.
        if (cid && evt.tasks?.length) {
          const planId = crypto.randomUUID();
          agentMsgIdRef.current = planId;
          addMessage(cid, { id: planId, role: 'assistant', type: 'plan',
            tasks: evt.tasks.map(t => ({ ...t, status: 'pending' })),
            logs: [], timestamp: Date.now() });
        }
        setPendingPlan(null);
        setLLMStatus(s => ({ ...s, phase: 'executing', model: getModel('manager') }));
        break;
      }

      case 'plan_skipped':
        setPendingPlan(null);
        setLLMStatus(s => ({ ...s, phase: 'executing' }));
        break;

      // ── Chat ─────────────────────────────────────────────────────────────
      case 'chat_start':
        setRunning(true);
        setLLMStatus({ active: true, phase: 'coordinating', model: evt.model || getModel('coordinator'), startTime: Date.now() });
        break;

      case 'chat_done':
        setRunning(false);
        setLLMStatus(resetStatus);
        if (cid && evt.text?.trim()) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'chat_reply', content: evt.text, timestamp: Date.now() });
        break;

      // M4: Chat mode detected it cannot fulfil the request — suggest a better mode
      case 'suggest_mode':
        if (evt.mode && evt.confidence >= 0.70) {
          setSuggestMode({ mode: evt.mode, reason_zh: evt.reason_zh, reason_en: evt.reason_en, confidence: evt.confidence });
        }
        break;

      // ── Skill events ─────────────────────────────────────────────────────
      case 'skill_analysis_start':
      case 'skill_preload_done':
      case 'skill_search_start':
      case 'skill_match_found':
      case 'skill_generate_start':
      case 'skill_generate_done':
      case 'skill_activate':
      case 'skill_execute_start': {
        if (!cid) break;
        // Feed skill graph: accumulate matched skills
        if ((evt.event === 'skill_match_found' || evt.event === 'skill_activate') && evt.skill) {
          setSkillSkills(prev => prev.some(s => s.name === evt.skill) ? prev : [...prev, { name: evt.skill, reason: evt.reason || '' }]);
        }
        if (evt.event === 'skill_execute_start' || evt.event === 'skill_activate') setLLMStatus(s => ({ ...s, phase: 'executing', model: getModel('worker') }));
        // In skill mode — graph shows these events; skip redundant pipeline cards
        if (modeRef.current === 'skill') break;
        const textMap = lang === 'en' ? {
          skill_analysis_start: evt.text || 'Analysing task scope and required Skills…',
          skill_preload_done:   `Pre-loaded ${(evt.skills || []).length} Skill(s) — starting execution…`,
          skill_search_start:   'Searching for matching Skills…',
          skill_match_found:    `Found matching Skill: ${evt.skill || ''}`,
          skill_activate:       evt.text || `Skill activated: ${evt.skill || ''}`,
          skill_generate_start: `Generating new Skill: ${evt.skill || ''}`,
          skill_generate_done:  `Skill generated and saved: ${evt.skill || ''}`,
          skill_execute_start:  evt.text || 'Starting Skill task execution',
        } : {
          skill_analysis_start: evt.text || '分析任务范围和所需 Skills…',
          skill_preload_done:   `已预加载 ${(evt.skills || []).length} 个 Skills，开始执行…`,
          skill_search_start:   '正在搜索匹配的 Skill…',
          skill_match_found:    `已找到匹配 Skill：${evt.skill || ''}`,
          skill_activate:       evt.text || `Skill 已激活：${evt.skill || ''}`,
          skill_generate_start: `正在生成新 Skill：${evt.skill || ''}`,
          skill_generate_done:  `Skill 已生成并保存：${evt.skill || ''}`,
          skill_execute_start:  evt.text || '开始执行 Skill 任务',
        };
        addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'skill_event', evtType: evt.event, text: textMap[evt.event], skills: evt.skills || [], skillName: evt.skill, timestamp: Date.now() });
        break;
      }
      case 'skill_plan': {
        if (!cid) break;
        // In skill mode — graph shows the plan; skip the redundant card
        if (modeRef.current === 'skill') break;
        const planId = crypto.randomUUID();
        agentMsgIdRef.current = planId;
        addMessage(cid, { id: planId, role: 'assistant', type: 'skill_plan', scope: evt.scope, skills: evt.skills || [], phases: evt.phases || [], title: evt.title || '', timestamp: Date.now() });
        break;
      }

      // ── Swarm ─────────────────────────────────────────────────────────────
      case 'mode':
        if (evt.mode === 'swarm') { setSwarmTasks([]); setSwarmStatuses({}); setSwarmResults({}); setSwarmWorkers({}); }
        break;

      case 'swarm_start': {
        // Always repopulate tasks and statuses from swarm_start snapshot
        if (evt.tasks?.length) {
          setSwarmTasks(evt.tasks);
          const init = {};
          evt.tasks.forEach(t => { init[t.id] = t.status || 'pending'; });
          setSwarmStatuses(s => ({ ...s, ...init }));
        }
        // Always show team-intro card if worker_roles present (both on-time and off-time)
        if (cid && evt.worker_roles && Object.keys(evt.worker_roles).length > 0) {
          addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'swarm_team_intro',
            workerRoles: evt.worker_roles, taskCount: (evt.tasks || []).length, maxConcurrent: 3, timestamp: Date.now() });
        }
        break;
      }

      case 'swarm_task_start': {
        const { task_id, description, tasks, worker, role } = evt;
        // FIX: Never use swarmTasks.length from stale closure — always use functional setter.
        // In off-time (DAG) mode, swarm_task_start fires in rapid parallel bursts from
        // asyncio.run() thread. React batches the preceding setSwarmTasks(from swarm_start)
        // so the closure still sees swarmTasks=[] even though setSwarmTasks was called.
        // Using a functional updater reads the *committed* state, not the closure snapshot.
        if (tasks) {
          // tasks is {id: status} dict from _tasks_snapshot_minimal — only use to seed if truly empty
          setSwarmTasks(prev => {
            if (prev.length > 0) return prev; // already populated — keep richer data
            const arr = Array.isArray(tasks)
              ? tasks
              : Object.entries(tasks).map(([id, s]) => ({ id, description: id, status: s }));
            return arr;
          });
        }
        setSwarmStatuses(s => ({ ...s, [task_id]: 'running' }));
        if (worker) setSwarmWorkers(w => ({ ...w, [worker]: { role: role || 'worker', taskId: task_id, desc: description || task_id, status: 'running', ts: Date.now() } }));
        if (cid && !swarmTaskMsgMapRef.current[task_id]) {
          const sid = crypto.randomUUID();
          swarmTaskMsgMapRef.current[task_id] = sid;
          addMessage(cid, { id: sid, role: 'assistant', type: 'swarm_step', taskId: task_id, description: description || task_id, worker: worker || '', workerRole: role || '', status: 'running', result: '', timestamp: Date.now() });
        }
        setLLMStatus(s => ({ ...s, phase: 'executing', model: getModel('worker') }));
        break;
      }
      case 'swarm_task_complete': {
        const { task_id, result, worker: doneWorker } = evt;
        setSwarmStatuses(s => ({ ...s, [task_id]: 'completed' }));
        setSwarmResults(r => ({ ...r, [task_id]: result || '' }));
        if (doneWorker) setSwarmWorkers(w => ({ ...w, [doneWorker]: { ...(w[doneWorker] || {}), status: 'idle', taskId: null } }));
        const sid = swarmTaskMsgMapRef.current[task_id];
        if (sid && cid) {
          updateMessageById(cid, sid, m => ({ ...m, status: 'completed', result: result || '' }));
        } else if (cid) {
          // Task completed without prior swarm_task_start card — create completed card directly
          const newSid = crypto.randomUUID();
          swarmTaskMsgMapRef.current[task_id] = newSid;
          addMessage(cid, { id: newSid, role: 'assistant', type: 'swarm_step', taskId: task_id,
            description: evt.description || task_id, worker: doneWorker || '', workerRole: '', status: 'completed', result: result || '', timestamp: Date.now() });
        }
        break;
      }
      case 'swarm_task_failed': {
        const { task_id, reason, worker: failWorker } = evt;
        setSwarmStatuses(s => ({ ...s, [task_id]: 'failed' }));
        setSwarmResults(r => ({ ...r, [task_id]: reason || 'failed' }));
        if (failWorker) setSwarmWorkers(w => ({ ...w, [failWorker]: { ...(w[failWorker] || {}), status: 'idle', taskId: null } }));
        const sid = swarmTaskMsgMapRef.current[task_id];
        if (sid && cid) {
          updateMessageById(cid, sid, m => ({ ...m, status: 'failed', result: reason || '' }));
        } else if (cid) {
          // Task failed without prior swarm_task_start card — create failed card directly
          const newSid = crypto.randomUUID();
          swarmTaskMsgMapRef.current[task_id] = newSid;
          addMessage(cid, { id: newSid, role: 'assistant', type: 'swarm_step', taskId: task_id,
            description: evt.description || task_id, worker: failWorker || '', workerRole: '', status: 'failed', result: reason || '', timestamp: Date.now() });
        }
        break;
      }
      case 'swarm_task_skipped': {
        const { task_id, reason } = evt;
        setSwarmStatuses(s => ({ ...s, [task_id]: 'skipped' }));
        setSwarmResults(r => ({ ...r, [task_id]: reason || 'skipped' }));
        const sid = swarmTaskMsgMapRef.current[task_id];
        if (sid && cid) {
          updateMessageById(cid, sid, m => ({ ...m, status: 'skipped', result: reason || '' }));
        } else if (cid) {
          const newId = crypto.randomUUID();
          swarmTaskMsgMapRef.current[task_id] = newId;
          addMessage(cid, { id: newId, role: 'assistant', type: 'swarm_step', taskId: task_id, description: evt.description || task_id, worker: '', workerRole: '', status: 'skipped', result: reason || '', timestamp: Date.now() });
        }
        break;
      }
      case 'swarm_task_retry': break;

      case 'swarm_inbox_msg':
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: evt.from, to: evt.to, text: evt.text, ts: Date.now() }]);
        break;

      case 'swarm_done': {
        if (cid && evt.summary) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'swarm_summary', content: evt.summary, tasks: evt.tasks || [], timestamp: Date.now() });
        if (evt.tasks?.length) {
          const statuses = {}, results = {};
          evt.tasks.forEach(t => { statuses[t.id] = t.status || 'completed'; results[t.id] = t.result || ''; });
          setSwarmTasks(evt.tasks);
          setSwarmStatuses(statuses);
          setSwarmResults(results);
        }
        setSwarmWorkers({});
        setLLMStatus(s => ({ ...s, phase: 'summarizing', model: getModel('coordinator') }));
        break;
      }
      case 'swarm_stopped':
        setRunning(false);
        setSwarmWorkers({});
        setLLMStatus(resetStatus);
        resetRunState();
        break;

      case 'swarm_layer':
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'agent_phase', icon: '🔀', text: lang === 'en' ? `DAG Layer ${(evt.layer ?? 0) + 1} · ${(evt.tasks ?? []).length} tasks in parallel` : `DAG 第 ${(evt.layer ?? 0) + 1} 层 · ${(evt.tasks ?? []).length} 个任务并行`, stepType: 'swarm_layer', timestamp: Date.now() });
        break;

      // ── Swarm supervisor / rescue events (all map to inbox log + status update) ──
      case 'swarm_task_stall': {
        const sid = swarmTaskMsgMapRef.current[evt.task_id];
        if (sid && cid) updateMessageById(cid, sid, m => ({ ...m, status: 'stalled' }));
        setSwarmStatuses(s => ({ ...s, [evt.task_id]: 'stalled' }));
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: 'supervisor', to: evt.worker || '', text: evt.message || `⚠️ 任务 #${evt.task_id} 超时，注入救援提示`, ts: Date.now() }]);
        break;
      }
      case 'swarm_supervisor_rescue':
      case 'swarm_supervisor_reassign':
      case 'swarm_supervisor_reopen':
      case 'swarm_supervisor_deadlock':
      case 'swarm_supervisor_node_stall':
      case 'swarm_supervisor_quality_requeue':
      case 'swarm_supervisor_silence_rescue':
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: 'supervisor', to: evt.worker || 'team', text: evt.message || evt.event, ts: Date.now() }]);
        if (evt.tasks?.length) {
          const statuses = {};
          evt.tasks.forEach(t => { statuses[t.id] = t.status || 'pending'; });
          setSwarmStatuses(s => ({ ...s, ...statuses }));
        }
        break;

      case 'swarm_supervisor_give_up':
        // Supervisor has permanently given up on a task after MAX_SUPERVISOR_REOPENS retries
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: 'supervisor', to: 'all', text: evt.message || `⚠️ Task #${evt.task_id} permanently failed`, ts: Date.now() }]);
        if (evt.task_id) setSwarmStatuses(s => ({ ...s, [evt.task_id]: 'failed' }));
        break;

      case 'swarm_rescue_agent_start':
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: 'rescue', to: evt.worker || '', text: evt.message || `🆘 救援代理启动: 任务 #${evt.task_id}`, ts: Date.now() }]);
        setSwarmStatuses(s => ({ ...s, [evt.task_id]: 'rescue' }));
        if (evt.task_id) {
          const sid = swarmTaskMsgMapRef.current[evt.task_id];
          if (sid && cid) updateMessageById(cid, sid, m => ({ ...m, status: 'rescue' }));
        }
        break;

      case 'swarm_rescue_agent_complete':
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: 'rescue', to: evt.worker || '', text: evt.message || `${evt.success ? '✅' : '⚠️'} 救援代理完成: 任务 #${evt.task_id}`, ts: Date.now() }]);
        break;

      case 'swarm_rescue_dispatch':
        setSwarmInboxLog(prev => [...prev.slice(-49), { id: crypto.randomUUID(), from: 'rescue', to: 'all', text: evt.message || '🚨 救援调度', ts: Date.now() }]);
        break;

      // ── Project runner events ─────────────────────────────────────────────
      case 'project_run_start':
        setNewTaskEvent({ ...evt, _type: 'project_run_start' });
        break;
      case 'project_run_done':
        setNewTaskEvent({ ...evt, _type: 'project_run_done' });
        setTaskNotifyCount(n => n + 1);
        break;
      case 'project_run_error':
        setNewTaskEvent({ ...evt, _type: 'project_run_error' });
        break;
      case 'project_files_reused':
        setNewTaskEvent({ ...evt, _type: 'project_files_reused' });
        break;

      // ── Agent ─────────────────────────────────────────────────────────────
      case 'tasks_created': {
        if (!cid) break;
        if (modeRef.current === 'swarm') {
          const arr = evt.tasks || [];
          // Always replace if this is the pre-execution authoritative list, or if swarmTasks is empty
          if (evt.pre_execution || arr.length > 0) {
            setSwarmTasks(arr);
            const init = {};
            arr.forEach(t => { init[t.id] = 'pending'; });
            setSwarmStatuses(init);
            // Reset message map so stale task-card IDs from planning don't conflict
            if (evt.pre_execution) swarmTaskMsgMapRef.current = {};
          }
          setLLMStatus(s => ({ ...s, phase: 'executing', model: getModel('worker') }));
          // tasks_created from off-time bridge carries worker_roles — show team-intro card
          if (cid && evt.worker_roles && Object.keys(evt.worker_roles).length > 0 && !evt.pre_execution) {
            addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'swarm_team_intro',
              workerRoles: evt.worker_roles, taskCount: arr.length, maxConcurrent: 3, timestamp: Date.now() });
          }
          break;
        }
        if (modeRef.current === 'skill') {
          const arr = evt.tasks || [];
          setSkillTasks(arr);
          const init = {};
          arr.forEach(t => { init[t.id] = 'pending'; });
          setSkillStatuses(init);
          setLLMStatus(s => ({ ...s, phase: 'executing', model: getModel('worker') }));
          break;
        }
        if (agentMsgIdRef.current) {
          updateMessageById(cid, agentMsgIdRef.current, m => ({ ...m, tasks: evt.tasks }));
        } else {
          const planId = crypto.randomUUID();
          agentMsgIdRef.current = planId;
          addMessage(cid, { id: planId, role: 'assistant', type: 'plan', tasks: evt.tasks, logs: [], timestamp: Date.now() });
        }
        setLLMStatus(s => ({ ...s, phase: 'executing', model: getModel('worker') }));
        break;
      }
      case 'task_started': {
        if (!cid) break;
        if (modeRef.current === 'skill') {
          setSkillStatuses(s => ({ ...s, [evt.task_id]: 'running' }));
          break;
        }
        const sid = crypto.randomUUID();
        taskMsgMapRef.current[evt.task_id] = sid;
        addMessage(cid, { id: sid, role: 'assistant', type: 'step', taskId: evt.task_id, description: evt.description || evt.task_id, status: 'running', result: '', timestamp: Date.now() });
        if (agentMsgIdRef.current) updateMessageById(cid, agentMsgIdRef.current, m => ({ ...m, tasks: evt.tasks }));
        break;
      }
      case 'task_completed': {
        if (modeRef.current === 'skill') {
          setSkillStatuses(s => ({ ...s, [evt.task_id]: 'completed' }));
          setSkillResults(r => ({ ...r, [evt.task_id]: evt.result || '' }));
          break;
        }
        const sid = taskMsgMapRef.current[evt.task_id];
        if (sid && cid) updateMessageById(cid, sid, m => ({ ...m, status: 'completed', result: evt.result || '' }));
        if (agentMsgIdRef.current && cid) updateMessageById(cid, agentMsgIdRef.current, m => ({ ...m, tasks: evt.tasks }));
        break;
      }
      case 'task_failed': {
        if (modeRef.current === 'skill') {
          setSkillStatuses(s => ({ ...s, [evt.task_id]: 'failed' }));
          setSkillResults(r => ({ ...r, [evt.task_id]: evt.reason || '' }));
          break;
        }
        const sid = taskMsgMapRef.current[evt.task_id];
        if (sid && cid) updateMessageById(cid, sid, m => ({ ...m, status: 'failed', result: evt.reason || '' }));
        if (agentMsgIdRef.current && cid) updateMessageById(cid, agentMsgIdRef.current, m => ({ ...m, tasks: evt.tasks }));
        break;
      }
      case 'worker_tool_call': {
        if (!cid || !evt.step_id) break;
        const sid = taskMsgMapRef.current[evt.step_id];
        if (!sid) break;
        const action = { tool: evt.tool, icon: evt.icon || '🔧', args: evt.args || '', ok: evt.ok, result: evt.result || '' };
        if (evt.ok == null) {
          updateMessageById(cid, sid, m => ({ ...m, toolActions: [...(m.toolActions || []), { ...action, id: crypto.randomUUID() }] }));
        } else {
          updateMessageById(cid, sid, m => {
            const acts = [...(m.toolActions || [])];
            const idx = acts.map((a, i) => a.tool === evt.tool && a.ok == null ? i : -1).filter(i => i >= 0).pop();
            if (idx !== undefined && idx >= 0) acts[idx] = { ...acts[idx], ok: evt.ok, result: evt.result || '' };
            return { ...m, toolActions: acts };
          });
        }
        break;
      }

      // ── Toolset ───────────────────────────────────────────────────────────
      case 'toolset_search':
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'toolset_event', evtType: 'search', text: evt.message || '正在工具库中搜索类似工具…', found: evt.found, similarity: evt.similarity, timestamp: Date.now() });
        break;
      case 'toolset_reuse':
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'toolset_event', evtType: 'reuse', text: `♻️ 复用已有工具: ${evt.tool_name}`, similarity: evt.similarity, timestamp: Date.now() });
        break;
      case 'toolset_register':
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'toolset_event', evtType: 'register', text: `💾 新工具已注册到工具库: ${evt.tool_name}`, timestamp: Date.now() });
        break;

      // ── Common ────────────────────────────────────────────────────────────
      case 'skill_used':
        // In skill mode the SkillGraph visualises active skills — suppress the plain text card.
        // In agent/chat mode we DO want the card to appear.
        if (modeRef.current !== 'skill' && cid)
          addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'skill',
            skill: evt.skill, description: evt.description, task: evt.task, timestamp: Date.now() });
        break;

      case 'mcp_tool_used':
        if (cid) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'mcp_call', server: evt.server, tool: evt.tool, args: evt.args || {}, timestamp: Date.now() });
        break;

      case 'log':
        if (agentMsgIdRef.current && cid) updateMessageById(cid, agentMsgIdRef.current, m => ({ ...m, logs: [...(m.logs || []), { level: evt.level, message: evt.message }] }));
        break;

      case 'ask_user': {
        if (!cid) break;
        const qId = crypto.randomUUID();
        addMessage(cid, { id: qId, role: 'assistant', type: 'ask', question: evt.question, answered: false, source: evt.source || 'agent', worker: evt.worker || '', timestamp: Date.now() });
        askMsgIdRef.current = qId;
        setLLMStatus(s => ({ ...s, phase: 'awaiting_answer' }));
        break;
      }
      case 'user_answered': {
        const qId = askMsgIdRef.current;
        if (qId && cid) { updateMessageById(cid, qId, m => ({ ...m, answered: true })); askMsgIdRef.current = null; }
        setLLMStatus(s => ({ ...s, phase: 'executing' }));
        break;
      }

      case 'ask_user_timeout':
        // Backend ask_user timed out — mark any pending ask message as expired
        if (askMsgIdRef.current && cid) {
          updateMessageById(cid, askMsgIdRef.current, m => ({ ...m, answered: true, timedOut: true }));
          askMsgIdRef.current = null;
        }
        if (cid) addMessage(cid, {
          id: crypto.randomUUID(), role: 'assistant', type: 'agent_phase',
          icon: '⏱️', stepType: 'info',
          text: evt.message || `No answer received within ${evt.timeout || 300}s — continuing automatically.`,
          timestamp: Date.now(),
        });
        setLLMStatus(s => ({ ...s, phase: 'executing' }));
        break;

      case 'plan_timeout_notice':
        if (cid) addMessage(cid, {
          id: crypto.randomUUID(), role: 'assistant', type: 'agent_phase',
          icon: '⏱️', stepType: 'info',
          text: evt.message || `Plan confirmation timed out after ${evt.timeout || 120}s — auto-confirmed.`,
          timestamp: Date.now(),
        });
        break;
      case 'agent_done':
        setLLMStatus(s => ({ ...s, phase: 'summarizing', model: getModel('coordinator') }));
        break;

      case 'final_response':
        if (cid && evt.text?.trim()) addMessage(cid, { id: crypto.randomUUID(), role: 'assistant', type: 'response', content: evt.text, timestamp: Date.now() });
        break;

      case 'continuation':
        // Server tells us the agent is reusing a previous run's working directory
        if (cid) addMessage(cid, {
          id: crypto.randomUUID(), role: 'assistant', type: 'agent_phase',
          icon: '🔗', text: evt.message || '继续上次任务上下文',
          stepType: 'continuation', timestamp: Date.now(),
        });
        break;

      case 'config_reloaded':
        if (onConfigReloaded) onConfigReloaded();
        break;

      default: break;
    }
  }, [addMessage, updateMessageById, resetRunState, getModel, modeRef, swarmTasks.length, activeConvRef]);

  const ws = useAgentWebSocket({ onEvent: handleEvent });

  return {
    // State
    running, pendingPlan, swarmTasks, swarmStatuses, swarmResults, tokenStats,
    swarmWorkers, swarmInboxLog, llmStatus, taskNotifyCount, newTaskEvent,
    skillTasks, skillStatuses, skillResults, skillSkills,
    suggestMode,      // M4: mode escalation hint from Chat bridge
    // Setters needed by App
    setTaskNotifyCount,
    setPendingPlan,
    setSuggestMode,   // M4: let App clear the banner after user acts
    // Run-state reset (called on conversation switch)
    resetRunState,
    // WS actions
    ...ws,
  };
}
