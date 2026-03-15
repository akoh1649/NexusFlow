/**
 * PlanningCard — Redesigned execution plan editor.
 * Linear-inspired layout: clean rows, pill type badges, SVG arrows.
 */
import { useState, useCallback } from 'react';
import { theme } from '../theme';
import { Btn } from '../ui';

const TASK_TYPES = ['code', 'search', 'analyze', 'write', 'file', 'mcp', 'skill'];

const TYPE_STYLES = {
  code:    { bg: 'rgba(110,231,183,0.18)', color: '#065f46', border: 'rgba(110,231,183,0.4)' },
  search:  { bg: 'rgba(147,197,253,0.18)', color: '#1e40af', border: 'rgba(147,197,253,0.4)' },
  analyze: { bg: 'rgba(196,181,253,0.18)', color: '#5b21b6', border: 'rgba(196,181,253,0.4)' },
  write:   { bg: 'rgba(253,230,138,0.18)', color: '#92400e', border: 'rgba(253,230,138,0.4)' },
  file:    { bg: 'rgba(253,186,116,0.18)', color: '#9a3412', border: 'rgba(253,186,116,0.4)' },
  mcp:     { bg: 'rgba(249,168,212,0.18)', color: '#9d174d', border: 'rgba(249,168,212,0.4)' },
  skill:   { bg: 'rgba(165,243,252,0.18)', color: '#164e63', border: 'rgba(165,243,252,0.4)' },
};

// ─── SVG move arrows ──────────────────────────────────────────────────────────
const ArrowUp = () => (
  <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
    <path d="M5 8V2M2 5l3-3 3 3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);
const ArrowDown = () => (
  <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
    <path d="M5 2v6M2 5l3 3 3-3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);
const Trash = () => (
  <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
    <path d="M2 3h8M5 3V2h2v1M4 3v7h4V3H4z" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);

// ─── Individual task row ──────────────────────────────────────────────────────
function TaskRow({ task, index, total, onChange, onDelete, onMoveUp, onMoveDown, lang }) {
  const [editing, setEditing] = useState(false);
  const zh = lang !== 'en';
  const ts  = TYPE_STYLES[task.type || 'code'] || TYPE_STYLES.code;

  return (
    <div style={{
      display: 'flex', gap: 8, padding: '7px 4px',
      borderBottom: index < total - 1 ? `1px solid ${theme.borderLight}` : 'none',
      alignItems: 'flex-start',
    }}>
      {/* Index + move buttons */}
      <div style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center',
        gap: 2, flexShrink: 0, paddingTop: 3, width: 24,
      }}>
        <span style={{
          fontSize: 9.5, color: theme.textMuted, fontFamily: theme.fontMono,
          fontWeight: 700, lineHeight: 1, marginBottom: 2,
        }}>{String(index + 1).padStart(2, '0')}</span>
        <button
          onClick={() => onMoveUp(index)} disabled={index === 0}
          style={{
            background: 'none', border: 'none', cursor: index === 0 ? 'default' : 'pointer',
            color: index === 0 ? theme.borderLight : theme.textMuted,
            padding: '1px', display: 'flex', alignItems: 'center',
          }}
          title={zh ? '上移' : 'Move up'}
        ><ArrowUp /></button>
        <button
          onClick={() => onMoveDown(index)} disabled={index === total - 1}
          style={{
            background: 'none', border: 'none', cursor: index === total - 1 ? 'default' : 'pointer',
            color: index === total - 1 ? theme.borderLight : theme.textMuted,
            padding: '1px', display: 'flex', alignItems: 'center',
          }}
          title={zh ? '下移' : 'Move down'}
        ><ArrowDown /></button>
      </div>

      {/* Type selector pill */}
      <div style={{ flexShrink: 0, paddingTop: 3 }}>
        <select
          value={task.type || 'code'}
          onChange={e => onChange(index, { ...task, type: e.target.value })}
          style={{
            fontSize: 10, padding: '2px 5px', borderRadius: 99,
            background: ts.bg, color: ts.color,
            border: `1px solid ${ts.border}`,
            cursor: 'pointer', fontFamily: theme.fontMono, fontWeight: 700,
            outline: 'none', appearance: 'none',
          }}>
          {TASK_TYPES.map(tt => <option key={tt} value={tt}>{tt}</option>)}
        </select>
      </div>

      {/* Description */}
      <div style={{ flex: 1 }}>
        {editing ? (
          <textarea
            autoFocus
            value={task.description || ''}
            onChange={e => onChange(index, { ...task, description: e.target.value })}
            onBlur={() => setEditing(false)}
            onKeyDown={e => { if (e.key === 'Escape') setEditing(false); }}
            style={{
              width: '100%', fontSize: theme.fsSm, lineHeight: 1.5,
              background: theme.bgInput, color: theme.textPrimary,
              border: `1px solid ${theme.borderFocus}`,
              borderRadius: theme.rSm, padding: '5px 8px',
              resize: 'vertical', fontFamily: 'inherit',
              minHeight: 52, boxSizing: 'border-box', outline: 'none',
              boxShadow: `0 0 0 2px ${theme.accent}18`,
            }}
          />
        ) : (
          <div
            onClick={() => setEditing(true)}
            title={zh ? '点击编辑' : 'Click to edit'}
            style={{
              fontSize: theme.fsSm, color: task.description ? theme.textSecondary : theme.textMuted,
              lineHeight: 1.5, cursor: 'text', borderRadius: theme.rSm,
              padding: '4px 6px', border: '1px solid transparent',
              transition: 'border-color 0.12s',
              fontStyle: task.description ? 'normal' : 'italic',
            }}
            onMouseEnter={e => e.currentTarget.style.borderColor = theme.border}
            onMouseLeave={e => e.currentTarget.style.borderColor = 'transparent'}
          >
            {task.description || (zh ? '点击编辑任务描述…' : 'Click to edit task…')}
          </div>
        )}
      </div>

      {/* Delete */}
      <button
        onClick={() => onDelete(index)}
        title={zh ? '删除此任务' : 'Delete task'}
        style={{
          background: 'none', border: 'none', cursor: 'pointer',
          color: theme.textMuted, flexShrink: 0, padding: '4px',
          borderRadius: theme.rSm, display: 'flex', alignItems: 'center',
          marginTop: 2, transition: theme.transition,
        }}
        onMouseEnter={e => { e.currentTarget.style.color = theme.danger; e.currentTarget.style.background = theme.dangerBg; }}
        onMouseLeave={e => { e.currentTarget.style.color = theme.textMuted; e.currentTarget.style.background = 'none'; }}
      >
        <Trash />
      </button>
    </div>
  );
}

// ─── PlanningCard ─────────────────────────────────────────────────────────────
export function PlanningCard({ plan, message, onConfirm, onSkip, lang = 'zh' }) {
  const zh = lang !== 'en';
  const [collapsed, setCollapsed] = useState(false);
  const [tasks, setTasks]         = useState(() =>
    (plan?.tasks || []).map((t, i) => ({ ...t, id: t.id || String(i + 1) }))
  );
  const [edited, setEdited] = useState(false);

  const handleChange   = useCallback((idx, updated) => { setTasks(p => { const n = [...p]; n[idx] = updated; return n; }); setEdited(true); }, []);
  const handleDelete   = useCallback((idx) => { setTasks(p => p.filter((_, i) => i !== idx).map((t, i) => ({ ...t, id: String(i + 1) }))); setEdited(true); }, []);
  const handleMoveUp   = useCallback((idx) => { if (idx === 0) return; setTasks(p => { const n = [...p]; [n[idx - 1], n[idx]] = [n[idx], n[idx - 1]]; return n.map((t, i) => ({ ...t, id: String(i + 1) })); }); setEdited(true); }, []);
  const handleMoveDown = useCallback((idx) => { setTasks(p => { if (idx >= p.length - 1) return p; const n = [...p]; [n[idx], n[idx + 1]] = [n[idx + 1], n[idx]]; return n.map((t, i) => ({ ...t, id: String(i + 1) })); }); setEdited(true); }, []);
  const handleAdd      = useCallback(() => { setTasks(p => [...p, { id: String(p.length + 1), description: '', type: 'code', depends_on: [], estimated_seconds: 60 }]); setEdited(true); }, []);

  return (
    <div style={{
      background: theme.bgSurface,
      border: `1px solid ${theme.borderAccent}`,
      borderRadius: theme.rMd,
      overflow: 'hidden',
      boxShadow: `0 4px 16px ${theme.accent}14, ${theme.shadowMd}`,
    }}>
      {/* Accent top bar */}
      <div style={{ height: 3, background: `linear-gradient(90deg, ${theme.accent}, ${theme.accentLight})` }} />

      {/* Header */}
      <div style={{
        padding: '11px 16px', borderBottom: `1px solid ${theme.border}`,
        display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
      }}>
        <span style={{ fontSize: 15, fontWeight: 700, color: theme.textAccent }}>
          {zh ? '执行计划' : 'Execution Plan'}
        </span>
        {plan?.complexity && (
          <span style={{
            fontSize: theme.fsXs, padding: '1px 7px', borderRadius: 99,
            background: theme.bgElevated, border: `1px solid ${theme.border}`,
            color: theme.textMuted, fontFamily: theme.fontMono,
          }}>
            {zh ? `复杂度 ${plan.complexity}/10` : `complexity ${plan.complexity}/10`}
          </span>
        )}
        {plan?.estimated_minutes && (
          <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
            ~{plan.estimated_minutes}{zh ? ' 分钟' : ' min'}
          </span>
        )}
        {message && (
          <span style={{
            flex: 1, fontSize: theme.fsSm, color: theme.textMuted,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
            minWidth: 0,
          }}>{message}</span>
        )}
        <button
          onClick={() => setCollapsed(p => !p)}
          style={{
            background: 'none', border: 'none', color: theme.textMuted,
            cursor: 'pointer', fontSize: theme.fsSm, fontFamily: 'inherit',
            padding: '2px 6px', borderRadius: theme.rSm, transition: theme.transition,
          }}
          onMouseEnter={e => e.currentTarget.style.color = theme.textSecondary}
          onMouseLeave={e => e.currentTarget.style.color = theme.textMuted}
        >
          {collapsed ? (zh ? '展开' : 'Expand') : (zh ? '收起' : 'Collapse')}
        </button>
      </div>

      {/* Plan summary */}
      {!collapsed && plan?.plan_summary && (
        <div style={{
          padding: '7px 16px', fontSize: theme.fsSm, color: theme.textMuted,
          lineHeight: 1.55, borderBottom: `1px solid ${theme.borderLight}`,
          background: theme.bgElevated,
        }}>
          {plan.plan_summary}
        </div>
      )}

      {/* Task rows */}
      {!collapsed && tasks.length > 0 && (
        <div style={{ padding: '4px 12px', maxHeight: 320, overflowY: 'auto' }}>
          {tasks.map((t, i) => (
            <TaskRow
              key={t.id || i} task={t} index={i} total={tasks.length}
              onChange={handleChange} onDelete={handleDelete}
              onMoveUp={handleMoveUp} onMoveDown={handleMoveDown}
              lang={lang}
            />
          ))}
        </div>
      )}

      {/* Add task + hint */}
      {!collapsed && (
        <div style={{ padding: '5px 16px 7px' }}>
          <button
            onClick={handleAdd}
            style={{
              background: 'none', border: `1px dashed ${theme.border}`,
              borderRadius: theme.r, color: theme.textMuted, fontSize: theme.fsSm,
              cursor: 'pointer', padding: '4px 12px', width: '100%',
              transition: theme.transition, fontFamily: 'inherit',
            }}
            onMouseEnter={e => { e.currentTarget.style.borderColor = theme.accent; e.currentTarget.style.color = theme.textAccent; }}
            onMouseLeave={e => { e.currentTarget.style.borderColor = theme.border; e.currentTarget.style.color = theme.textMuted; }}
          >
            + {zh ? '添加任务' : 'Add task'}
          </button>
          <div style={{ marginTop: 5, fontSize: theme.fsXs, color: theme.textMuted }}>
            {zh ? '💡 点击描述编辑 · ▲▼ 调整顺序 · 确认后开始执行' : '💡 Click to edit · ▲▼ reorder · confirm to run'}
            {edited && (
              <span style={{ color: theme.textAccent, marginLeft: 8, fontWeight: 500 }}>
                ✏ {zh ? '已修改' : 'Modified'}
              </span>
            )}
          </div>
        </div>
      )}

      {/* Footer actions */}
      <div style={{
        padding: '10px 16px', borderTop: `1px solid ${theme.border}`,
        display: 'flex', gap: 8, alignItems: 'center', justifyContent: 'flex-end',
        background: theme.bgElevated,
      }}>
        <span style={{ flex: 1, fontSize: theme.fsXs, color: theme.textMuted }}>
          {tasks.length} {zh ? '个任务' : 'tasks'}
        </span>
        <Btn onClick={onSkip} variant="ghost" size="sm">{zh ? '跳过计划' : 'Skip plan'}</Btn>
        <Btn onClick={() => onConfirm(edited ? tasks : null)} variant="primary" size="sm">
          {zh ? '确认执行' : 'Confirm'}
        </Btn>
      </div>
    </div>
  );
}
