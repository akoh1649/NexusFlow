/**
 * AgentSettings.jsx — Agent Workflows & System Prompts panel.
 *
 * Fetches /api/agents/config and renders bilingual content
 * based on the current language setting (zh / en).
 */

import { useEffect, useState } from 'react';
import { theme } from '../../theme';

const AGENT_ORDER = ['coordinator', 'planner', 'critic', 'manager', 'worker'];

// ── Bilingual agent metadata ──────────────────────────────────────────────────
const AGENT_I18N = {
  coordinator: {
    zh: {
      name: '协调器 Agent',
      role: '顶层任务路由器。判断是直接回复、委派给 Worker，还是通过 Manager 编排。接收用户消息与完整对话历史。',
      workflow: [
        '接收用户消息 + 历史记录',
        '路由决策：直接回复 / 委派 Worker / 启动 Manager',
        '聚合结果',
        '输出最终响应',
      ],
      promptLabel: '展开 System Prompt',
      workflowLabel: '工作流程 · Workflow',
    },
    en: {
      name: 'Coordinator Agent',
      role: 'Top-level task router. Decides whether to answer directly, delegate to a single Worker, or orchestrate via a Manager. Receives the user message plus full conversation history.',
      workflow: [
        'Receive user message + history',
        'Route: direct reply / Worker / Manager',
        'Aggregate result',
        'Emit final response',
      ],
      promptLabel: 'View System Prompt',
      workflowLabel: 'Workflow',
    },
  },
  manager: {
    zh: {
      name: '管理器 Agent',
      role: '通过结构化 Todo List 编排多步任务。创建子任务、调度 Worker、处理重试，并生成最终汇总。',
      workflow: [
        'create_todo_list() — 规划所有子任务',
        'get_next_pending_task() — 取下一个待办',
        'execute_task_with_worker() — 委派执行',
        'mark_task_complete / mark_task_failed',
        '循环至完成 → get_final_summary()',
      ],
      promptLabel: '展开 System Prompt',
      workflowLabel: '工作流程 · Workflow',
    },
    en: {
      name: 'Manager Agent',
      role: 'Orchestrates multi-step tasks via a structured Todo List. Creates subtasks, dispatches Workers, handles retries, and generates a final summary.',
      workflow: [
        'create_todo_list() — plan all sub-tasks',
        'get_next_pending_task() — pick next task',
        'execute_task_with_worker() — delegate',
        'mark_task_complete / mark_task_failed',
        'Loop until done → get_final_summary()',
      ],
      promptLabel: 'View System Prompt',
      workflowLabel: 'Workflow',
    },
  },
  worker: {
    zh: {
      name: '执行器 Agent',
      role: '执行单个原子任务。可访问 16+ 工具（文件操作、代码执行、网页搜索、MCP）。在编写新代码前会先搜索工具库。',
      workflow: [
        '接收任务 + 上下文',
        'search_toolset() — 查找可复用代码',
        '执行：run_command / write_file / fetch_webpage / …',
        'save_to_toolset() — 保存新工具',
        '返回结果',
      ],
      promptLabel: '展开 System Prompt',
      workflowLabel: '工作流程 · Workflow',
    },
    en: {
      name: 'Worker Agent',
      role: 'Executes a single atomic task. Has access to 16+ tools (files, code execution, web search, MCP). Searches the toolset library before writing new code.',
      workflow: [
        'Receive task + context',
        'search_toolset() — find reusable code',
        'Execute: run_command / write_file / fetch_webpage / …',
        'save_to_toolset() — persist new tools',
        'Return result',
      ],
      promptLabel: 'View System Prompt',
      workflowLabel: 'Workflow',
    },
  },
  planner: {
    zh: {
      name: '规划器 Agent',
      role: '分析用户请求并生成结构化 DAG 执行计划（JSON）。与 Critic 迭代协作，直到置信度 ≥ 0.70。',
      workflow: [
        '分析用户请求',
        '生成 DAG 计划（JSON）',
        '发送给 Critic 审查',
        '若评分 < 0.70：根据反馈重新规划（最多 2 次）',
        '触发 plan_ready 事件',
      ],
      promptLabel: '展开 System Prompt',
      workflowLabel: '工作流程 · Workflow',
    },
    en: {
      name: 'Planner Agent',
      role: 'Analyzes user requests and produces a structured DAG execution plan (JSON). Works with the Critic to iteratively refine the plan until confidence >= 0.70.',
      workflow: [
        'Analyze user request',
        'Generate DAG plan (JSON)',
        'Send to Critic for review',
        'If score < 0.70: replan with feedback (max 2x)',
        'Emit plan_ready event',
      ],
      promptLabel: 'View System Prompt',
      workflowLabel: 'Workflow',
    },
  },
  critic: {
    zh: {
      name: '评审器 Agent',
      role: '审查规划器的输出是否完整、可行、DAG 结构是否有效。评分 0–1 并提供结构化反馈以指导重新规划。',
      workflow: [
        '接收规划器生成的计划',
        '评估：完整性 / 可行性 / DAG 有效性',
        '评分 0.0–1.0',
        '提供反馈 JSON',
        '评分 >= 0.70 批准；否则触发重新规划',
      ],
      promptLabel: '展开 System Prompt',
      workflowLabel: '工作流程 · Workflow',
    },
    en: {
      name: 'Critic Agent',
      role: "Reviews the Planner's output for completeness, feasibility, and DAG validity. Scores 0-1 and provides structured feedback for replanning.",
      workflow: [
        'Receive plan from Planner',
        'Evaluate: completeness / feasibility / DAG validity',
        'Score 0.0–1.0',
        'Provide feedback JSON',
        'If score >= 0.70: approve; else trigger replan',
      ],
      promptLabel: 'View System Prompt',
      workflowLabel: 'Workflow',
    },
  },
};

const UI_STRINGS = {
  header:    { zh: 'Agent 架构 · System Architecture', en: 'Agent Architecture' },
  subheader: {
    zh: 'NexusFlow 使用 3 层 Agent 架构（Coordinator → Manager → Worker）加 Planner-Critic 规划层。以下展示每个 Agent 的角色、工作流程和当前系统提示。',
    en: 'NexusFlow uses a 3-tier Agent architecture (Coordinator → Manager → Worker) with a Planner-Critic planning layer. Each Agent role, workflow, and system prompt is shown below.',
  },
  archTitle: { zh: '系统架构图', en: 'Architecture Diagram' },
  loading:   { zh: '加载中…',   en: 'Loading…' },
  errorPfx:  { zh: '无法加载 Agent 配置', en: 'Failed to load Agent config' },
};
const ui = (key, lang) => UI_STRINGS[key]?.[lang] || UI_STRINGS[key]?.zh || key;

const MODEL_KEY_LABELS = {
  zh: { coordinator: '协调器', manager: '管理器', worker: '执行器', planner: '规划器', critic: '评审器', swarm_planner: 'Swarm 规划器', swarm_worker: 'Swarm 执行器' },
  en: { coordinator: 'Coordinator', manager: 'Manager', worker: 'Worker', planner: 'Planner', critic: 'Critic', swarm_planner: 'Swarm Planner', swarm_worker: 'Swarm Worker' },
};

// ── Collapsible system prompt ─────────────────────────────────────────────────
function PromptViewer({ prompt, label, lang }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  if (!prompt) return null;

  const copyPrompt = () => {
    navigator.clipboard.writeText(prompt).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    });
  };

  return (
    <div style={{ marginTop: 10 }}>
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          background: 'none', border: `1px solid ${theme.border}`,
          borderRadius: theme.rSm, padding: '3px 10px',
          cursor: 'pointer', fontSize: theme.fsSm, color: theme.textMuted,
          fontFamily: 'inherit', display: 'inline-flex', alignItems: 'center', gap: 5,
          transition: 'all 0.15s',
        }}
        onMouseEnter={e => { e.currentTarget.style.color = theme.textSecondary; e.currentTarget.style.borderColor = theme.borderStrong; }}
        onMouseLeave={e => { e.currentTarget.style.color = theme.textMuted; e.currentTarget.style.borderColor = theme.border; }}
      >
        <span style={{ fontSize: theme.fsXs }}>{open ? '▼' : '▶'}</span>
        {label}
      </button>

      {open && (
        <div style={{
          marginTop: 6, position: 'relative',
          border: `1px solid ${theme.border}`,
          borderRadius: theme.rMd, overflow: 'hidden',
          background: theme.bgElevated,
        }}>
          <button
            onClick={copyPrompt}
            style={{
              position: 'absolute', top: 6, right: 8,
              background: copied ? theme.successBg : theme.bgSurface,
              border: `1px solid ${copied ? theme.successBorder : theme.border}`,
              borderRadius: theme.rSm, padding: '2px 8px',
              cursor: 'pointer', fontSize: theme.fsXs,
              color: copied ? theme.success : theme.textMuted,
              fontFamily: 'inherit', transition: 'all 0.2s', zIndex: 1,
            }}
          >
            {copied ? (lang === 'zh' ? '✓ 已复制' : '✓ Copied') : (lang === 'zh' ? '复制' : 'Copy')}
          </button>

          <pre style={{
            margin: 0, padding: '12px 14px',
            fontSize: theme.fsXs, lineHeight: 1.65,
            fontFamily: 'ui-monospace, "Cascadia Code", "Fira Code", monospace',
            color: theme.textSecondary,
            whiteSpace: 'pre-wrap', wordBreak: 'break-word',
            maxHeight: 320, overflowY: 'auto',
          }}>
            {prompt.trim()}
          </pre>
        </div>
      )}
    </div>
  );
}

// ── Workflow timeline ─────────────────────────────────────────────────────────
function WorkflowTimeline({ steps }) {
  if (!steps?.length) return null;
  return (
    <div style={{ marginTop: 8 }}>
      {steps.map((step, i) => (
        <div key={i} style={{
          display: 'flex', gap: 10, paddingBottom: i < steps.length - 1 ? 6 : 0,
          position: 'relative',
        }}>
          {i < steps.length - 1 && (
            <div style={{
              position: 'absolute', left: 9, top: 18, width: 1, bottom: 0,
              background: theme.borderLight,
            }} />
          )}
          <div style={{
            flexShrink: 0, width: 18, height: 18, borderRadius: '50%',
            background: theme.accentDim, border: `1px solid ${theme.accentBorder}`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: theme.fsXs, fontWeight: 700, color: theme.accent, zIndex: 1,
          }}>
            {i + 1}
          </div>
          <div style={{
            flex: 1, fontSize: theme.fsSm, color: theme.textSecondary,
            lineHeight: 1.5, paddingTop: 1,
            fontFamily: step.includes('()') ? 'ui-monospace, monospace' : 'inherit',
          }}>
            {step.includes('()') ? (
              <span>
                {step.split(/(\w+\([^)]*\))/).map((part, j) =>
                  /\w+\([^)]*\)/.test(part)
                    ? <code key={j} style={{ color: theme.accent, fontSize: theme.fsXs, background: theme.accentDim, padding: '0 3px', borderRadius: 3 }}>{part}</code>
                    : <span key={j}>{part}</span>
                )}
              </span>
            ) : step}
          </div>
        </div>
      ))}
    </div>
  );
}

// ── Agent card ────────────────────────────────────────────────────────────────
function AgentCard({ agentKey, agent, modelName, lang }) {
  const i18n = AGENT_I18N[agentKey]?.[lang] || AGENT_I18N[agentKey]?.zh || {};
  const name     = i18n.name     || agent.name;
  const role     = i18n.role     || agent.role;
  const workflow = i18n.workflow  || agent.workflow || [];
  const wfLabel  = i18n.workflowLabel || 'Workflow';
  const pLabel   = i18n.promptLabel   || (lang === 'zh' ? '展开 System Prompt' : 'View System Prompt');

  return (
    <div style={{
      background: theme.bgSurface,
      border: `1px solid ${theme.border}`,
      borderRadius: theme.rLg,
      padding: '14px 16px',
      marginBottom: 12,
    }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
        <div style={{
          width: 34, height: 34, borderRadius: theme.rMd, flexShrink: 0,
          background: theme.bgElevated, border: `1px solid ${theme.border}`,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontSize: theme.fsXl,
        }}>
          {agent.icon}
        </div>
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>
            {name}
          </div>
          {modelName && (
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 1, display: 'flex', alignItems: 'center', gap: 4 }}>
              <span style={{ width: 6, height: 6, borderRadius: '50%', background: theme.success, flexShrink: 0 }} />
              {modelName}
            </div>
          )}
        </div>
      </div>

      {/* Role */}
      <p style={{
        margin: '0 0 8px', fontSize: theme.fsSm, color: theme.textSecondary, lineHeight: 1.6,
        borderLeft: `3px solid ${theme.accentBorder}`, paddingLeft: 10,
      }}>
        {role}
      </p>

      {/* Workflow */}
      <div style={{ background: theme.bgElevated, borderRadius: theme.rMd, padding: '10px 12px', marginBottom: 2 }}>
        <div style={{
          fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
          letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 8,
        }}>
          {wfLabel}
        </div>
        <WorkflowTimeline steps={workflow} />
      </div>

      {/* System prompt */}
      <PromptViewer prompt={agent.system_prompt} label={pLabel} lang={lang} />
    </div>
  );
}

// ── Architecture diagram ──────────────────────────────────────────────────────
function ArchDiagram({ lang }) {
  const W = 580, H = 180;
  const nodes = [
    { x: 50,   y: 75,  w: 90,  h: 36, label: lang === 'zh' ? '用户'      : 'User',          fill: theme.bgElevated,       stroke: theme.border },
    { x: 190,  y: 75,  w: 110, h: 36, label: lang === 'zh' ? '🧭 协调器' : '🧭 Coordinator', fill: theme.accentDim,         stroke: theme.accentBorder },
    { x: 360,  y: 20,  w: 90,  h: 36, label: lang === 'zh' ? '🧠 规划器' : '🧠 Planner',     fill: 'rgba(109,40,217,0.08)', stroke: 'rgba(109,40,217,0.28)' },
    { x: 360,  y: 75,  w: 90,  h: 36, label: lang === 'zh' ? '📋 管理器' : '📋 Manager',     fill: theme.bgElevated,       stroke: theme.border },
    { x: 360,  y: 130, w: 90,  h: 36, label: lang === 'zh' ? '⚙️ 执行器' : '⚙️ Worker',      fill: theme.successBg,        stroke: theme.successBorder },
    { x: 490,  y: 75,  w: 70,  h: 36, label: lang === 'zh' ? '工具'      : 'Tools',          fill: 'rgba(176,93,15,0.08)', stroke: 'rgba(176,93,15,0.28)' },
  ];
  const arrows = [[0,1],[1,2],[1,3],[1,4],[3,4],[4,5]];
  function nc(n) { return { x: n.x + n.w/2, y: n.y + n.h/2 }; }
  return (
    <div style={{ overflowX: 'auto', marginBottom: 16 }}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} xmlns="http://www.w3.org/2000/svg" style={{ display: 'block', maxWidth: '100%' }}>
        <defs>
          <marker id="arr2" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
            <path d="M0,0 L0,6 L6,3 z" fill={theme.textMuted} />
          </marker>
        </defs>
        {arrows.map(([a, b], i) => {
          const A = nc(nodes[a]); const B = nc(nodes[b]);
          const dx = B.x-A.x; const dy = B.y-A.y;
          const len = Math.sqrt(dx*dx+dy*dy);
          const ux = dx/len; const uy = dy/len;
          return <line key={i}
            x1={A.x + ux*(nodes[a].w/2)} y1={A.y + uy*(nodes[a].h/2)}
            x2={B.x - ux*(nodes[b].w/2+4)} y2={B.y - uy*(nodes[b].h/2+4)}
            stroke={theme.textMuted} strokeWidth="1.2" markerEnd="url(#arr2)" strokeDasharray="4 2" />;
        })}
        {nodes.map((n, i) => (
          <g key={i}>
            <rect x={n.x} y={n.y} width={n.w} height={n.h} rx="6" fill={n.fill} stroke={n.stroke} strokeWidth="1" />
            <text x={n.x+n.w/2} y={n.y+n.h/2+1} textAnchor="middle" dominantBaseline="middle"
              fontSize="10.5" fill={theme.textSecondary} fontFamily="inherit">{n.label}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────
export default function AgentSettings({ lang = 'zh' }) {
  const [config, setConfig] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError]   = useState(null);
  const [boosterMeta, setBoosterMeta] = useState(null);

  useEffect(() => {
    fetch('/api/agents/config')
      .then(r => r.ok ? r.json() : Promise.reject(`HTTP ${r.status}`))
      .then(d => { setConfig(d); setLoading(false); })
      .catch(e => { setError(String(e)); setLoading(false); });
    // Fetch booster meta independently — non-blocking
    fetch('/api/skills/booster-meta')
      .then(r => r.ok ? r.json() : null)
      .then(d => setBoosterMeta(d))
      .catch(() => {});
  }, []);

  if (loading) return (
    <div style={{ textAlign: 'center', padding: 40, color: theme.textMuted, fontSize: theme.fsSm }}>
      {ui('loading', lang)}
    </div>
  );

  if (error) return (
    <div style={{
      padding: '12px 16px', borderRadius: theme.rMd,
      background: theme.dangerBg, border: `1px solid ${theme.dangerBorder}`,
      color: theme.danger, fontSize: theme.fsSm,
    }}>
      ⚠️ {ui('errorPfx', lang)}: {error}
    </div>
  );

  const agents = config?.agents || {};
  const models = config?.models || {};
  const keyLabels = MODEL_KEY_LABELS[lang] || MODEL_KEY_LABELS.zh;

  return (
    <div>
      {/* Header */}
      <div style={{ marginBottom: 16 }}>
        <h3 style={{ margin: '0 0 4px', fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>
          {ui('header', lang)}
        </h3>
        <p style={{ margin: 0, fontSize: theme.fsSm, color: theme.textMuted, lineHeight: 1.6 }}>
          {ui('subheader', lang)}
        </p>
      </div>

      {/* ── Booster Skill status card ──────────────────────────────────────── */}
      {boosterMeta?.available && (
        <div style={{
          background: theme.accentDim, border: `1px solid ${theme.accentBorder}`,
          borderRadius: theme.rLg, padding: '14px 16px', marginBottom: 16,
        }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
            <div style={{
              width: 34, height: 34, borderRadius: theme.rMd, flexShrink: 0,
              background: theme.bgSurface, border: `1px solid ${theme.accentBorder}`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 17,
            }}>⚡</div>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.accent, marginBottom: 3 }}>
                {lang === 'zh' ? 'Agent 增强 Skill 已就绪' : 'Agent Booster Skill Ready'}
              </div>
              <div style={{ fontSize: theme.fsXs, color: theme.textSecondary, lineHeight: 1.65, marginBottom: 8 }}>
                {lang === 'zh'
                  ? '在输入栏点击 ⚡ Boost 按钮即可为当前任务开启全套 Agent 增强，包括：环境感知、协调器路由优化、规划器并行化模式、评审器环境可行性检测、管理器上下文预算控制、工作者依赖项预检与质量门控、Swarm 跨工作者冲突防护、以及结构化救援升级树。'
                  : 'Click ⚡ Boost in the input bar to activate full agent enhancement for any task. Covers: environment awareness, coordinator routing heuristics, planner parallelism patterns, critic environment feasibility checks, manager context-budget control, worker dependency pre-checks & quality gates, Swarm inter-worker conflict prevention, and structured rescue escalation tree.'}
              </div>
              {/* Section pills */}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                {[
                  lang === 'zh' ? '🔍 环境感知' : '🔍 Env Awareness',
                  lang === 'zh' ? '🧭 协调器路由' : '🧭 Coordinator Routing',
                  lang === 'zh' ? '🧠 规划器优化' : '🧠 Planner Enhancement',
                  lang === 'zh' ? '🔍 评审器+救援' : '🔍 Critic + Rescue',
                  lang === 'zh' ? '📋 管理器调度' : '📋 Manager Scheduling',
                  lang === 'zh' ? '⚙️ 工作者质量门控' : '⚙️ Worker Quality Gate',
                  lang === 'zh' ? '🌐 Swarm 冲突防护' : '🌐 Swarm Isolation',
                  lang === 'zh' ? '📐 跨 Agent 标准' : '📐 Cross-Agent Standards',
                ].map((label, i) => (
                  <span key={i} style={{
                    fontSize: theme.fsXs, padding: '2px 8px', borderRadius: 99,
                    background: theme.bgSurface, border: `1px solid ${theme.accentBorder}`,
                    color: theme.accent, fontWeight: 500,
                  }}>{label}</span>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Architecture diagram */}
      <div style={{
        background: theme.bgSurface, border: `1px solid ${theme.border}`,
        borderRadius: theme.rLg, padding: '14px 16px', marginBottom: 16,
      }}>
        <div style={{ fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted, letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 12 }}>
          {ui('archTitle', lang)}
        </div>
        <ArchDiagram lang={lang} />
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginTop: 4 }}>
          {Object.entries(models).map(([k, v]) => (
            <div key={k} style={{
              fontSize: theme.fsXs, padding: '4px 8px', borderRadius: theme.rSm,
              background: theme.bgElevated, border: `1px solid ${theme.borderLight}`,
              display: 'flex', justifyContent: 'space-between', gap: 6,
            }}>
              <span style={{ color: theme.textMuted, flexShrink: 0 }}>{keyLabels[k] || k}</span>
              <span style={{ color: theme.textSecondary, fontFamily: 'monospace', fontSize: theme.fsXs, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{v}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Agent cards */}
      {AGENT_ORDER.filter(k => agents[k]).map(key => (
        <AgentCard
          key={key}
          agentKey={key}
          agent={agents[key]}
          modelName={models[agents[key]?.model_key]}
          lang={lang}
        />
      ))}
    </div>
  );
}
