/**
 * AgentMonitorPanel.jsx — Live agent monitor panel.
 *
 * Polls /api/agents/status every 2s and renders:
 *   • Connected session count + idle/busy indicators
 *   • All active tasks across every session (mode badge, state pill, subtask progress)
 *   • Recent completed tasks (last 50, expandable)
 *
 * Opened via the sidebar "Agents" button.
 */

import { useEffect, useRef, useState, useCallback } from 'react';
import { theme } from '../theme';

// ─── State badge colours ──────────────────────────────────────────────────────
const STATE_STYLES = {
  created:   { bg: 'rgba(0,0,0,0.06)',              color: theme.textMuted,     dot: '#aaa' },
  queued:    { bg: 'rgba(176,93,15,0.10)',           color: theme.warning,       dot: theme.warning },
  planning:  { bg: 'rgba(72,86,185,0.11)',           color: theme.accent,        dot: theme.accent },
  running:   { bg: 'rgba(26,125,92,0.10)',           color: theme.success,       dot: theme.success },
  paused:    { bg: 'rgba(176,93,15,0.10)',           color: theme.warning,       dot: theme.warning },
  retrying:  { bg: 'rgba(176,93,15,0.10)',           color: theme.warning,       dot: theme.warning },
  done:      { bg: 'rgba(26,125,92,0.09)',           color: theme.success,       dot: theme.success },
  failed:    { bg: 'rgba(190,45,50,0.09)',           color: theme.danger,        dot: theme.danger },
  cancelled: { bg: 'rgba(0,0,0,0.06)',              color: theme.textMuted,     dot: '#aaa' },
};

const MODE_LABELS = {
  'agent_code':   '🤖 Agent',
  'agent_skill':  '🎯 Skill-Agent',
  'chat':         '💬 Chat',
  'skill':        '🎯 Skill',
  'swarm_dag':    '🌐 Swarm·DAG',
  'swarm_live':   '⚡ Swarm·Live',
};

function getModeLabel(mode) {
  return MODE_LABELS[mode] || mode || 'Agent';
}

// ─── Helpers ──────────────────────────────────────────────────────────────────
function StatePill({ state }) {
  const s = STATE_STYLES[state] || STATE_STYLES.created;
  const isRunning = state === 'running' || state === 'planning';
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 4,
      padding: '1px 7px', borderRadius: 99,
      background: s.bg, color: s.color,
      fontSize: theme.fsXs, fontWeight: 600, letterSpacing: '0.02em',
      flexShrink: 0,
    }}>
      <span style={{
        width: 5, height: 5, borderRadius: '50%',
        background: s.dot, flexShrink: 0,
        animation: isRunning ? 'pulse 1.6s ease infinite' : 'none',
      }} />
      {state}
    </span>
  );
}

function SubtaskBar({ subtasks = [] }) {
  if (!subtasks.length) return null;
  const done   = subtasks.filter(t => t.status === 'completed').length;
  const failed = subtasks.filter(t => t.status === 'failed').length;
  const total  = subtasks.length;
  const pct    = Math.round((done / total) * 100);

  return (
    <div style={{ marginTop: 5 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
        <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
          Subtasks: {done}/{total}
          {failed > 0 && <span style={{ color: theme.danger }}> · {failed} failed</span>}
        </span>
        <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{pct}%</span>
      </div>
      <div style={{
        height: 3, borderRadius: 99, background: theme.borderLight,
        overflow: 'hidden',
      }}>
        <div style={{
          height: '100%', borderRadius: 99,
          background: failed > 0 ? theme.danger : theme.success,
          width: `${pct}%`, transition: 'width 0.4s ease',
        }} />
      </div>
    </div>
  );
}

function TaskCard({ task, expanded, onToggle }) {
  const elapsed = task.elapsed_s > 0
    ? task.elapsed_s < 60
      ? `${task.elapsed_s.toFixed(1)}s`
      : `${Math.floor(task.elapsed_s / 60)}m ${Math.round(task.elapsed_s % 60)}s`
    : null;

  const isTerminal = ['done', 'failed', 'cancelled'].includes(task.state);
  const borderColor = task.state === 'running' || task.state === 'planning'
    ? theme.accentBorder
    : task.state === 'done'   ? theme.successBorder
    : task.state === 'failed' ? theme.dangerBorder
    : theme.border;

  return (
    <div style={{
      borderRadius: theme.rMd,
      border: `1px solid ${borderColor}`,
      background: theme.bgSurface,
      marginBottom: 6,
      overflow: 'hidden',
      transition: 'border-color 0.2s ease',
    }}>
      {/* ── Header row ──────────────────────────────────────────────────── */}
      <div
        onClick={onToggle}
        style={{
          display: 'flex', alignItems: 'center', gap: 7,
          padding: '8px 10px',
          cursor: 'pointer',
        }}
      >
        {/* Mode badge */}
        <span style={{
          fontSize: theme.fsXs, fontWeight: 600, padding: '2px 6px',
          borderRadius: theme.rSm,
          background: theme.bgElevated,
          color: theme.textMuted, flexShrink: 0,
        }}>
          {getModeLabel(task.mode)}
        </span>

        {/* Description */}
        <span style={{
          flex: 1, fontSize: theme.fsSm, color: theme.textSecondary,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
          {task.description || task.task_id.slice(0, 16)}
        </span>

        {/* Elapsed */}
        {elapsed && (
          <span style={{ fontSize: theme.fsXs, color: theme.textMuted, flexShrink: 0 }}>
            {elapsed}
          </span>
        )}

        {/* State pill */}
        <StatePill state={task.state} />

        {/* Expand chevron */}
        <span style={{ fontSize: theme.fsXs, color: theme.textMuted, flexShrink: 0 }}>
          {expanded ? '▲' : '▼'}
        </span>
      </div>

      {/* ── Subtask progress bar (always visible) ───────────────────────── */}
      {task.subtasks?.length > 0 && (
        <div style={{ padding: '0 10px 6px' }}>
          <SubtaskBar subtasks={task.subtasks} />
        </div>
      )}

      {/* ── Expanded detail ──────────────────────────────────────────────── */}
      {expanded && (
        <div style={{
          borderTop: `1px solid ${theme.borderLight}`,
          padding: '8px 10px',
        }}>
          {/* Session ID */}
          <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginBottom: 5 }}>
            Session: <code style={{ fontSize: theme.fsXs }}>{task.session_id.slice(0, 16)}…</code>
            &nbsp;·&nbsp;
            Task: <code style={{ fontSize: theme.fsXs }}>{task.task_id.slice(0, 16)}…</code>
          </div>

          {/* Subtask list */}
          {task.subtasks?.length > 0 && (
            <div style={{ marginBottom: 6 }}>
              {task.subtasks.map((st, i) => (
                <div key={i} style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  padding: '2px 0',
                  borderBottom: `1px solid ${theme.borderLight}`,
                  fontSize: theme.fsXs,
                }}>
                  <span style={{ flexShrink: 0, fontSize: theme.fsXs }}>
                    {st.status === 'completed' ? '✅'
                      : st.status === 'failed'   ? '❌'
                      : st.status === 'running'  ? '🔄'
                      : '⬜'}
                  </span>
                  <span style={{ flex: 1, color: theme.textSecondary, lineHeight: 1.4 }}>
                    {st.description}
                  </span>
                  {st.retry_count > 0 && (
                    <span style={{ fontSize: theme.fsXs, color: theme.warning }}>↺{st.retry_count}</span>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Result / error preview */}
          {task.result_preview && (
            <div style={{
              fontSize: theme.fsXs, color: theme.textMuted,
              padding: '4px 7px', borderRadius: theme.rSm,
              background: theme.successBg,
              whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              maxHeight: 80, overflowY: 'auto',
            }}>
              {task.result_preview}
            </div>
          )}
          {task.error_preview && (
            <div style={{
              fontSize: theme.fsXs, color: theme.danger,
              padding: '4px 7px', borderRadius: theme.rSm,
              background: theme.dangerBg,
              whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              maxHeight: 60, overflowY: 'auto',
            }}>
              {task.error_preview}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SessionRow({ agent }) {
  const statusColor = agent.idle ? theme.textMuted : theme.success;
  const elapsed = Math.round((Date.now() / 1000) - agent.connected_at);
  const elapsedStr = elapsed < 60 ? `${elapsed}s` : elapsed < 3600
    ? `${Math.floor(elapsed / 60)}m` : `${Math.floor(elapsed / 3600)}h`;

  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 8,
      padding: '5px 10px',
      borderBottom: `1px solid ${theme.borderLight}`,
      fontSize: theme.fsSm,
    }}>
      <div style={{
        width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
        background: agent.idle ? '#ccc' : theme.success,
        animation: !agent.idle ? 'pulse 2s ease infinite' : 'none',
      }} />
      <code style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
        {agent.session_id.slice(0, 12)}…
      </code>
      <span style={{ flex: 1 }} />
      <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{elapsedStr}</span>
      <span style={{
        fontSize: theme.fsXs, fontWeight: 600,
        color: statusColor,
        padding: '1px 6px', borderRadius: 99,
        background: agent.idle ? 'rgba(0,0,0,0.05)' : theme.successBg,
      }}>
        {agent.idle ? 'idle' : `running (${agent.active_mode || '?'})`}
      </span>
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────
export function AgentMonitorPanel({ onClose, lang = 'zh' }) {
  const [data, setData]           = useState(null);
  const [error, setError]         = useState(null);
  const [loading, setLoading]     = useState(true);
  const [expanded, setExpanded]   = useState({});
  const [showHistory, setHistory] = useState(false);
  const [tab, setTab]             = useState('active'); // 'active' | 'sessions' | 'history'
  const timerRef = useRef(null);
  const lastFetchRef = useRef(0);

  const fetchStatus = useCallback(async () => {
    // Debounce — skip if last fetch was <1.5s ago
    const now = Date.now();
    if (now - lastFetchRef.current < 1500) return;
    lastFetchRef.current = now;
    try {
      const r = await fetch('/api/agents/status');
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      setData(d);
      setError(null);
      setLoading(false);
    } catch (e) {
      setError(e.message);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchStatus();
    timerRef.current = setInterval(fetchStatus, 2000);
    return () => clearInterval(timerRef.current);
  }, [fetchStatus]);

  const toggleExpand = id => setExpanded(p => ({ ...p, [id]: !p[id] }));

  const activeTasks  = data?.active_tasks  || [];
  const recentTasks  = data?.recent_tasks  || [];
  const agents       = data?.agents        || [];
  const counts       = data?.counts        || {};

  // Auto-expand active tasks so subtask progress is visible without clicking
  useEffect(() => {
    if (activeTasks.length > 0) {
      setExpanded(prev => {
        const next = { ...prev };
        activeTasks.forEach(t => { if (!(t.task_id in next)) next[t.task_id] = true; });
        return next;
      });
    }
  }, [activeTasks.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div style={{
      position: 'fixed', top: 0, right: 0, bottom: 0,
      width: 480, maxWidth: '94vw',
      background: theme.bg,
      borderLeft: `1px solid ${theme.border}`,
      boxShadow: theme.shadowXl,
      display: 'flex', flexDirection: 'column',
      zIndex: 9999,
      fontFamily: theme.fontSans,
    }}>

      {/* ── Header ──────────────────────────────────────────────────────── */}
      <div style={{
        display: 'flex', alignItems: 'center',
        padding: '0 16px', height: 48,
        borderBottom: `1px solid ${theme.border}`,
        flexShrink: 0,
        background: theme.bgSurface,
      }}>
        <span style={{ fontSize: theme.fsMd, fontWeight: 600, color: theme.textPrimary }}>
          🔭 Agent Monitor
        </span>
        <div style={{ flex: 1 }} />
        {/* Live indicator */}
        {!error && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, marginRight: 10 }}>
            <div style={{
              width: 6, height: 6, borderRadius: '50%',
              background: theme.success,
              animation: 'pulse 2s ease infinite',
            }} />
            <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>Live</span>
          </div>
        )}
        <button onClick={onClose} style={{
          background: 'none', border: 'none', fontSize: theme.fsXl,
          cursor: 'pointer', color: theme.textMuted, lineHeight: 1,
          padding: '0 2px',
        }}>×</button>
      </div>

      {/* ── Stats bar ────────────────────────────────────────────────────── */}
      <div style={{
        display: 'flex', gap: 0,
        borderBottom: `1px solid ${theme.border}`,
        background: theme.bgSurface,
        flexShrink: 0,
      }}>
        {[
          { label: lang === 'en' ? 'Sessions' : '会话', value: counts.sessions || 0 },
          { label: lang === 'en' ? 'Active tasks' : '执行中', value: counts.active_tasks || 0, color: activeTasks.length > 0 ? theme.success : undefined },
          { label: lang === 'en' ? 'Idle' : '空闲', value: counts.idle_sessions || 0 },
          { label: lang === 'en' ? 'Recent' : '近期', value: recentTasks.length },
        ].map((s, i) => (
          <div key={i} style={{
            flex: 1, textAlign: 'center', padding: '8px 4px',
            borderRight: i < 3 ? `1px solid ${theme.borderLight}` : 'none',
          }}>
            <div style={{
              fontSize: theme.fsLg, fontWeight: 700,
              color: s.color || theme.textPrimary,
              lineHeight: 1.2,
            }}>{s.value}</div>
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 1 }}>{s.label}</div>
          </div>
        ))}
      </div>

      {/* ── Tab bar ──────────────────────────────────────────────────────── */}
      <div style={{
        display: 'flex', borderBottom: `1px solid ${theme.border}`,
        background: theme.bgSurface, flexShrink: 0,
      }}>
        {[
          { id: 'active',   label: `${lang === 'en' ? 'Active' : '执行中'} (${activeTasks.length})` },
          { id: 'sessions', label: `${lang === 'en' ? 'Sessions' : '会话'} (${agents.length})` },
          { id: 'history',  label: `${lang === 'en' ? 'History' : '历史'} (${recentTasks.length})` },
        ].map(t => (
          <button key={t.id} onClick={() => setTab(t.id)} style={{
            flex: 1, padding: '9px 4px',
            background: 'none', border: 'none', cursor: 'pointer',
            fontSize: theme.fsSm, fontWeight: tab === t.id ? 700 : 400,
            color: tab === t.id ? theme.accent : theme.textMuted,
            borderBottom: `2px solid ${tab === t.id ? theme.accent : 'transparent'}`,
            transition: 'all 0.15s ease',
          }}>{t.label}</button>
        ))}
      </div>

      {/* ── Content ──────────────────────────────────────────────────────── */}
      <div style={{ flex: 1, overflowY: 'auto', padding: 10 }}>

        {loading && (
          <div style={{ textAlign: 'center', padding: 40, color: theme.textMuted, fontSize: theme.fsSm }}>
            {lang === 'zh' ? '加载代理状态中…' : 'Loading agent status…'}
          </div>
        )}

        {error && (
          <div style={{
            margin: 12, padding: '10px 14px', borderRadius: theme.rMd,
            background: theme.dangerBg, border: `1px solid ${theme.dangerBorder}`,
            color: theme.danger, fontSize: theme.fsSm,
          }}>
            ⚠️ {lang === 'en' ? 'Failed to connect to agent monitor' : '无法连接代理监控'}: {error}
          </div>
        )}

        {/* ── Active Tasks ─────────────────────────────────────────────── */}
        {!loading && tab === 'active' && (
          <>
            {activeTasks.length === 0 ? (
              <div style={{
                textAlign: 'center', padding: '40px 20px',
                color: theme.textMuted, fontSize: theme.fsSm,
              }}>
                <div style={{ fontSize: 28, marginBottom: 8 }}>🌙</div>
                {lang === 'en' ? 'No active tasks — all agents idle' : '无执行中任务 — 所有代理空闲'}
              </div>
            ) : (
              activeTasks.map(task => (
                <TaskCard
                  key={task.task_id}
                  task={task}
                  expanded={!!expanded[task.task_id]}
                  onToggle={() => toggleExpand(task.task_id)}
                />
              ))
            )}
          </>
        )}

        {/* ── Sessions ─────────────────────────────────────────────────── */}
        {!loading && tab === 'sessions' && (
          <>
            {agents.length === 0 ? (
              <div style={{
                textAlign: 'center', padding: '40px 20px',
                color: theme.textMuted, fontSize: theme.fsSm,
              }}>
                <div style={{ fontSize: 28, marginBottom: 8 }}>📡</div>
                {lang === 'en' ? 'No active sessions' : '无活跃会话'}
              </div>
            ) : (
              <div style={{
                borderRadius: theme.rMd,
                border: `1px solid ${theme.border}`,
                overflow: 'hidden',
                background: theme.bgSurface,
              }}>
                <div style={{
                  padding: '6px 10px',
                  borderBottom: `1px solid ${theme.border}`,
                  fontSize: theme.fsXs, fontWeight: 600, color: theme.textMuted,
                  background: theme.bgElevated,
                  display: 'flex', gap: 8,
                }}>
                  <span>●</span>
                  <span>SESSION ID</span>
                  <span style={{ flex: 1 }} />
                  <span>UPTIME</span>
                  <span style={{ width: 100, textAlign: 'right' }}>STATUS</span>
                </div>
                {agents.map(a => <SessionRow key={a.session_id} agent={a} />)}
              </div>
            )}
          </>
        )}

        {/* ── History ──────────────────────────────────────────────────── */}
        {!loading && tab === 'history' && (
          <>
            {recentTasks.length === 0 ? (
              <div style={{
                textAlign: 'center', padding: '40px 20px',
                color: theme.textMuted, fontSize: theme.fsSm,
              }}>
                <div style={{ fontSize: 28, marginBottom: 8 }}>📋</div>
                {lang === 'en' ? 'No task history yet' : '暂无历史任务'}
              </div>
            ) : (
              recentTasks.map(task => (
                <TaskCard
                  key={task.task_id}
                  task={task}
                  expanded={!!expanded[task.task_id]}
                  onToggle={() => toggleExpand(task.task_id)}
                />
              ))
            )}
          </>
        )}
      </div>

      {/* ── Footer ───────────────────────────────────────────────────────── */}
      <div style={{
        padding: '6px 12px',
        borderTop: `1px solid ${theme.borderLight}`,
        fontSize: theme.fsXs, color: theme.textMuted,
        background: theme.bgSurface,
        display: 'flex', alignItems: 'center', gap: 6,
        flexShrink: 0,
      }}>
        <span>{lang === 'zh' ? '每 2 秒刷新' : 'Auto-refresh 2s'}</span>
        <span>·</span>
        {data?.ts && (
          <span>{lang === 'zh' ? '更新于 ' : 'Updated '}{new Date(data.ts * 1000).toLocaleTimeString()}</span>
        )}
      </div>
    </div>
  );
}
