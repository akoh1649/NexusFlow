/**
 * misc.jsx — Supplementary message components, fully redesigned.
 * Cleaner cards, SVG status icons, consistent spacing system.
 */
import { useState } from 'react';
import { StepMsg }  from './StepMsg';
import { theme }    from '../../theme';
import { Badge, Markdown, StatusIcon } from '../../ui';

/* ─── SVG inline icons ──────────────────────────────────────────────────── */
const Ic = {
  check: (c = theme.success) => (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <circle cx="6" cy="6" r="5.5" stroke={c} strokeWidth="1.2"/>
      <path d="M3.5 6l2 2 3-3" stroke={c} strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  warn: (c = theme.warning) => (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M6 1.5L11 10H1L6 1.5z" stroke={c} strokeWidth="1.2" strokeLinejoin="round"/>
      <path d="M6 5v2.5M6 9v.5" stroke={c} strokeWidth="1.3" strokeLinecap="round"/>
    </svg>
  ),
  tool: (c = theme.textAccent) => (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M9 1L7 3l2 2 2-2-2-2zM1 11l4-4M7 5L3 9" stroke={c} strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  mcp: (c = theme.blue) => (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <circle cx="3" cy="6" r="2" stroke={c} strokeWidth="1.2"/>
      <circle cx="9" cy="6" r="2" stroke={c} strokeWidth="1.2"/>
      <path d="M5 6h2" stroke={c} strokeWidth="1.2" strokeLinecap="round"/>
    </svg>
  ),
  bolt: (c = theme.yellow) => (
    <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
      <path d="M7 1L3.5 6.5H6L4 10l5-5.5H7L9 1H7z" fill={c}/>
    </svg>
  ),
  chevDown: () => (
    <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
      <path d="M2 4l3.5 3.5L9 4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  chevUp: () => (
    <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
      <path d="M2 7l3.5-3.5L9 7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
};

/* ─── Skill pipeline meta ───────────────────────────────────────────────── */
const SKILL_STAGE_META = {
  skill_analysis_start:  { icon: '🔍', label: '任务分析',     phase: 0 },
  skill_search_start:    { icon: '📂', label: '搜索 Skill',   phase: 1 },
  skill_match_found:     { icon: '✅', label: '命中 Skill',   phase: 2 },
  skill_generate_start:  { icon: '⚙️', label: '生成新 Skill', phase: 2 },
  skill_generate_done:   { icon: '💾', label: 'Skill 已保存', phase: 3 },
  skill_preload_done:    { icon: '📦', label: '预加载完成',   phase: 1 },
  skill_execute_start:   { icon: '▶️', label: '开始执行',     phase: 3 },
};

/* ─── Skill event ───────────────────────────────────────────────────────── */
export function SkillEventMsg({ msg }) {
  const meta = SKILL_STAGE_META[msg.evtType] || { icon: '⚡', label: msg.evtType };
  const isActive = msg.evtType === 'skill_execute_start';
  const skillName = msg.skillName || '';
  const color = isActive ? theme.accent : theme.textMuted;

  return (
    <div style={{
      marginBottom: 4, display: 'flex', alignItems: 'center', gap: 9,
      padding: '6px 11px', borderRadius: theme.rMd,
      border: `1px solid ${isActive ? theme.borderAccent : theme.borderLight}`,
      background: isActive ? theme.accentDim : theme.bgSurface,
    }}>
      <span style={{ fontSize: 13, flexShrink: 0 }}>{meta.icon}</span>
      <div style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: theme.fsSm, fontWeight: isActive ? 600 : 400, color }}>{meta.label}</span>
        {skillName && (
          <span style={{ fontSize: theme.fsSm, color: theme.textMuted, fontFamily: theme.fontMono }}>{skillName}</span>
        )}
        {msg.text && msg.text !== meta.label && !skillName && (
          <span style={{ fontSize: theme.fsSm, color: theme.textMuted }}>{msg.text.slice(0, 80)}</span>
        )}
      </div>
      {msg.evtType === 'skill_preload_done' && msg.skills?.length > 0 && (
        <span style={{
          fontSize: theme.fsXs, color: theme.textMuted,
          background: theme.bgElevated, padding: '1px 7px',
          borderRadius: theme.rSm, border: `1px solid ${theme.border}`,
        }}>
          {msg.skills.length} skills
        </span>
      )}
    </div>
  );
}

/* ─── Skill plan ────────────────────────────────────────────────────────── */
export function SkillPlanMsg({ msg }) {
  const [expanded, setExpanded] = useState(false);
  const phases = msg.phases || [];
  const skills = msg.skills || [];

  return (
    <div style={{
      marginBottom: 9, borderRadius: theme.rMd,
      border: `1px solid ${theme.borderAccent}`,
      background: theme.bgSurface, overflow: 'hidden',
      boxShadow: theme.shadow,
    }}>
      <div onClick={() => setExpanded(p => !p)} style={{
        padding: '9px 13px', display: 'flex', alignItems: 'center', gap: 9,
        background: theme.accentDim, cursor: 'pointer',
        borderBottom: expanded ? `1px solid ${theme.border}` : 'none',
      }}>
        <span style={{ fontSize: 14 }}>📋</span>
        <span style={{ flex: 1, fontSize: theme.fsSm, fontWeight: 600, color: theme.textAccent }}>
          {msg.title || 'Skill 执行计划'}
        </span>
        {skills.length > 0 && (
          <span style={{
            fontSize: theme.fsXs, color: theme.textMuted,
            background: theme.bgSurface, padding: '1px 7px',
            borderRadius: theme.rSm, border: `1px solid ${theme.border}`,
          }}>
            {skills.length} Skills
          </span>
        )}
        <span style={{ color: theme.textMuted }}>{expanded ? <Ic.chevUp /> : <Ic.chevDown />}</span>
      </div>

      {expanded && (
        <div style={{ padding: '9px 13px' }}>
          {msg.scope && (
            <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 8, lineHeight: 1.5 }}>
              {msg.scope}
            </div>
          )}
          {phases.map((ph, i) => (
            <div key={i} style={{
              display: 'flex', alignItems: 'flex-start', gap: 9,
              padding: '5px 0',
              borderBottom: i < phases.length - 1 ? `1px solid ${theme.borderLight}` : 'none',
            }}>
              <span style={{
                flexShrink: 0, width: 20, height: 20, borderRadius: '50%',
                background: theme.accentDim, border: `1px solid ${theme.borderAccent}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: 9.5, fontWeight: 700, color: theme.textAccent, fontFamily: theme.fontMono,
              }}>{i + 1}</span>
              <span style={{ flex: 1, fontSize: theme.fsSm, color: theme.textSecondary, lineHeight: 1.5 }}>
                {typeof ph === 'string' ? ph : ph.description || ph.title || JSON.stringify(ph)}
              </span>
            </div>
          ))}
          {skills.length > 0 && (
            <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 5 }}>
              {skills.map((s, i) => (
                <span key={i} style={{
                  fontSize: theme.fsXs, fontFamily: theme.fontMono,
                  padding: '2px 8px', borderRadius: theme.rSm,
                  background: theme.bgElevated, border: `1px solid ${theme.border}`,
                  color: theme.textMuted,
                }}>{typeof s === 'string' ? s : s.name || s}</span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ─── Planning status ───────────────────────────────────────────────────── */
export function PlanStatusMsg({ msg }) {
  const map = {
    plan_ready:     { color: theme.warning, icon: Ic.warn(theme.warning), text: '等待确认计划' },
    plan_confirmed: { color: theme.success, icon: Ic.check(theme.success), text: '计划已确认' },
    plan_skipped:   { color: theme.textMuted, icon: null, text: '跳过规划' },
  };
  const m = map[msg.type] || { color: theme.textMuted, icon: null, text: msg.type };

  return (
    <div style={{
      marginBottom: 6, padding: '5px 11px', borderRadius: theme.r,
      background: theme.bgSurface, border: `1px solid ${theme.border}`,
      display: 'flex', alignItems: 'center', gap: 8, fontSize: theme.fsSm,
    }}>
      {m.icon && <span style={{ display: 'flex', alignItems: 'center' }}>{m.icon}</span>}
      <span style={{ color: theme.textSecondary }}>{m.text}</span>
      {msg.label && <span style={{ color: theme.textMuted, fontSize: theme.fsXs }}>{msg.label}</span>}
    </div>
  );
}

/* ─── Tool call ─────────────────────────────────────────────────────────── */
export function ToolCallMsg({ msg }) {
  const [expanded, setExpanded] = useState(false);
  const ok  = msg.status === 'ok';
  const err = msg.status === 'error';
  const color = ok ? theme.success : err ? theme.danger : theme.textAccent;

  return (
    <div style={{
      marginBottom: 4, borderRadius: theme.r,
      border: `1px solid ${color}1e`,
      background: `${color}06`, overflow: 'hidden',
    }}>
      <div
        onClick={() => msg.result && setExpanded(p => !p)}
        style={{
          padding: '5px 11px', display: 'flex', alignItems: 'center', gap: 8,
          cursor: msg.result ? 'pointer' : 'default',
        }}>
        <span style={{ display: 'flex', alignItems: 'center' }}>{Ic.tool(color)}</span>
        <span style={{
          flex: 1, fontSize: theme.fsSm, color: theme.textSecondary,
          fontFamily: theme.fontMono, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
          {msg.tool || '工具调用'}
          {msg.args && <span style={{ color: theme.textMuted }}> {JSON.stringify(msg.args).slice(0, 50)}</span>}
        </span>
        {msg.result && <span style={{ color: theme.textMuted }}>{expanded ? <Ic.chevUp /> : <Ic.chevDown />}</span>}
      </div>
      {expanded && msg.result && (
        <div style={{
          borderTop: `1px solid ${theme.borderLight}`, padding: '7px 11px',
          fontSize: theme.fsSm, color: theme.textSecondary, fontFamily: theme.fontMono,
          background: theme.bgElevated, maxHeight: 160, overflowY: 'auto', whiteSpace: 'pre-wrap',
        }}>
          {String(msg.result).slice(0, 600)}
        </div>
      )}
    </div>
  );
}

/* ─── Skill used ────────────────────────────────────────────────────────── */
export function SkillUsedMsg({ msg }) {
  return (
    <div style={{
      marginBottom: 4, padding: '5px 11px', borderRadius: theme.r,
      background: theme.bgSurface, border: `1px solid ${theme.border}`,
      display: 'flex', alignItems: 'center', gap: 8, fontSize: theme.fsSm,
    }}>
      <span style={{ display: 'flex', alignItems: 'center' }}>{Ic.bolt()}</span>
      <span style={{ color: theme.textMuted }}>
        Skill: <span style={{ color: theme.textSecondary, fontFamily: theme.fontMono }}>{msg.skill}</span>
      </span>
      {msg.status && (
        <Badge color={msg.status === 'ok' ? theme.success : theme.danger} style={{ marginLeft: 'auto' }}>
          {msg.status}
        </Badge>
      )}
    </div>
  );
}

/* ─── MCP tool call ─────────────────────────────────────────────────────── */
export function McpToolMsg({ msg }) {
  return (
    <div style={{
      marginBottom: 4, padding: '5px 11px', borderRadius: theme.r,
      background: theme.bgSurface, border: `1px solid ${theme.border}`,
      display: 'flex', alignItems: 'center', gap: 8, fontSize: theme.fsSm,
    }}>
      <span style={{ display: 'flex', alignItems: 'center' }}>{Ic.mcp()}</span>
      <span style={{ color: theme.textMuted }}>
        MCP: <span style={{ color: theme.textSecondary }}>{msg.server}</span>
        <span style={{ color: theme.border }}> · </span>
        <span style={{ fontFamily: theme.fontMono }}>{msg.tool}</span>
      </span>
    </div>
  );
}

/* ─── Toolset event ─────────────────────────────────────────────────────── */
export function ToolsetMsg({ msg }) {
  const meta = {
    search:   { icon: '🔎', color: theme.textMuted },
    reuse:    { icon: '♻️', color: theme.success },
    register: { icon: '💾', color: theme.accent },
  }[msg.evtType] || { icon: '·', color: theme.textMuted };
  return (
    <div style={{
      marginBottom: 3, padding: '3px 11px',
      display: 'flex', alignItems: 'center', gap: 7, fontSize: theme.fsXs,
    }}>
      <span>{meta.icon}</span>
      <span style={{ color: meta.color }}>{msg.text}</span>
      {msg.similarity != null && (
        <span style={{ color: theme.textMuted, fontFamily: theme.fontMono }}>
          {(msg.similarity * 100).toFixed(0)}%
        </span>
      )}
    </div>
  );
}

/* ─── Task auto saved ───────────────────────────────────────────────────── */
export function TaskAutoSavedMsg({ msg }) {
  return (
    <div style={{
      marginBottom: 6, padding: '7px 11px', borderRadius: theme.r,
      background: theme.successBg, border: `1px solid ${theme.successBorder}`,
      display: 'flex', alignItems: 'center', gap: 8, fontSize: theme.fsSm,
    }}>
      {Ic.check()}
      <span style={{ color: theme.textSecondary }}>任务已保存</span>
      {msg.title && <span style={{ color: theme.textMuted, fontSize: theme.fsXs }}>{msg.title}</span>}
    </div>
  );
}

/* ─── Swarm summary ─────────────────────────────────────────────────────── */
export function SwarmSummaryMsg({ msg }) {
  return (
    <div style={{
      marginBottom: 18, padding: '13px 17px',
      background: theme.bgSurface,
      border: `1px solid ${theme.border}`,
      borderLeft: `3px solid ${theme.accent}`,
      borderRadius: `${theme.rSm} ${theme.rMd} ${theme.rMd} ${theme.rMd}`,
      boxShadow: theme.shadow,
    }}>
      <div style={{
        fontSize: theme.fsXs, fontWeight: 700, color: theme.textAccent,
        marginBottom: 9, letterSpacing: '0.06em', textTransform: 'uppercase',
        display: 'flex', alignItems: 'center', gap: 6,
      }}>
        <span>🌐</span> Swarm 结果
      </div>
      <Markdown text={msg.content} />
    </div>
  );
}

/* ─── Swarm team intro ──────────────────────────────────────────────────── */
export function SwarmTeamMsg({ msg }) {
  if (!msg.agents?.length && !msg.workerRoles?.length) return null;
  const members = msg.agents || msg.workerRoles?.map(r => ({ role: r })) || [];
  const roleColor = {
    planner: theme.textAccent, manager: theme.yellow,
    worker: theme.green, supervisor: theme.violet,
  };

  return (
    <div style={{
      marginBottom: 9, padding: '9px 13px',
      background: theme.bgSurface, border: `1px solid ${theme.border}`,
      borderRadius: theme.rMd, boxShadow: theme.shadow,
    }}>
      <div style={{
        fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
        textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 8,
        display: 'flex', alignItems: 'center', gap: 6,
      }}>
        <span>🤝</span> Swarm 团队 · {msg.taskCount || members.length} 个任务
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
        {members.map((a, i) => {
          const role = (a.role || a.name || 'worker').toLowerCase();
          const col  = roleColor[role] || theme.textSecondary;
          return (
            <div key={i} style={{
              padding: '3px 10px', borderRadius: 99,
              background: `${col}10`, border: `1px solid ${col}28`,
              fontSize: theme.fsSm, color: col,
              display: 'flex', alignItems: 'center', gap: 5,
            }}>
              <span style={{ width: 6, height: 6, borderRadius: '50%', background: col, flexShrink: 0 }} />
              {a.name || a.role || `Agent ${i + 1}`}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ─── Error ─────────────────────────────────────────────────────────────── */
export function ErrorMsg({ msg }) {
  return (
    <div style={{
      marginBottom: 9, padding: '9px 13px',
      background: theme.dangerBg, border: `1px solid ${theme.dangerBorder}`,
      borderRadius: theme.rMd, fontSize: theme.fsSm, color: theme.danger,
      whiteSpace: 'pre-wrap', wordBreak: 'break-word',
      display: 'flex', gap: 8, alignItems: 'flex-start',
    }}>
      <span style={{ flexShrink: 0, marginTop: 1 }}>{Ic.warn(theme.danger)}</span>
      <div>
        <span style={{ fontWeight: 600 }}>错误：</span>
        {msg.content || msg.message || '未知错误'}
      </div>
    </div>
  );
}

/* ─── Aliases ───────────────────────────────────────────────────────────── */
export function SkillMsg({ msg })          { return <SkillUsedMsg msg={msg} />; }
export function PhaseMsg({ msg })          { return <StepMsg msg={{ ...msg, stepType: 'phase' }} />; }
export function PlanningStatusMsg({ msg }) { return <PlanStatusMsg msg={msg} />; }
export { ToolsetMsg as ToolsetEventMsg };
export { McpToolMsg as McpCallMsg };
