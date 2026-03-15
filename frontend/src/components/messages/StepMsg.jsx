/**
 * StepMsg — Rich real-time task step card (Agent + Skill worker steps).
 *
 * Two variants:
 *  • phase  → horizontal divider with centered label (section separator)
 *  • task   → expandable card with live timer, tool-call chips, result preview
 */
import { useEffect, useRef, useState } from 'react';
import { theme, STATUS } from '../../theme';
import { StatusIcon, Markdown } from '../../ui';

/* ─── Phase / swarm-layer divider ───────────────────────────────────────── */
function PhaseDivider({ msg }) {
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 12,
      margin: '16px 0 8px', padding: '2px 0',
    }}>
      <div style={{ flex: '0 0 24px', height: 1, background: theme.border }} />
      <span style={{
        fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
        letterSpacing: '0.08em', textTransform: 'uppercase',
        whiteSpace: 'nowrap', display: 'flex', alignItems: 'center', gap: 6,
        padding: '3px 10px', borderRadius: 99,
        background: theme.bgElevated, border: `1px solid ${theme.border}`,
      }}>
        {msg.icon && <span style={{ fontSize: 11 }}>{msg.icon}</span>}
        {msg.text || msg.label || '—'}
      </span>
      <div style={{ flex: 1, height: 1, background: theme.border }} />
    </div>
  );
}

/* ─── Live elapsed timer ────────────────────────────────────────────────── */
function useElapsed(startTs, active) {
  const [s, setS] = useState(0);
  const iv = useRef(null);
  useEffect(() => {
    if (!active || !startTs) { setS(0); return; }
    const tick = () => setS(Math.floor((Date.now() - startTs) / 1000));
    tick();
    iv.current = setInterval(tick, 1000);
    return () => clearInterval(iv.current);
  }, [active, startTs]);
  return s;
}

/* ─── Tiny spinner ──────────────────────────────────────────────────────── */
function Spin({ size = 10, color = theme.textMuted }) {
  return (
    <span style={{
      display: 'inline-block', width: size, height: size,
      borderRadius: '50%', border: `1.5px solid ${color}30`,
      borderTopColor: color, animation: 'spin 0.75s linear infinite',
      flexShrink: 0,
    }} />
  );
}

/* ─── Tool-call chip strip ──────────────────────────────────────────────── */
function ToolChips({ actions = [] }) {
  if (!actions.length) return null;
  const recent = actions.slice(-5);
  const extra  = actions.length - recent.length;
  return (
    <div style={{
      borderTop: `1px solid ${theme.borderLight}`,
      padding: '6px 12px 7px',
      display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center',
    }}>
      {extra > 0 && (
        <span style={{ fontSize: theme.fsXs, color: theme.textMuted, fontFamily: theme.fontMono }}>+{extra}…</span>
      )}
      {recent.map((a, i) => {
        const color = a.ok === true ? theme.success : a.ok === false ? theme.danger : theme.textAccent;
        return (
          <span key={i} title={a.args ? String(a.args).slice(0, 120) : ''} style={{
            fontSize: 10.5, fontFamily: theme.fontMono,
            padding: '2px 8px', borderRadius: theme.rSm,
            background: `${color}10`, border: `1px solid ${color}25`,
            color, display: 'inline-flex', alignItems: 'center', gap: 4,
            maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            {a.ok === true
              ? <svg width="8" height="8" viewBox="0 0 8 8" fill="none"><path d="M1.5 4l2 2 3-3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
              : a.ok === false
              ? <svg width="8" height="8" viewBox="0 0 8 8" fill="none"><path d="M2 2l4 4M6 2L2 6" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/></svg>
              : <Spin size={8} color={color} />
            }
            {a.tool || '工具'}
          </span>
        );
      })}
    </div>
  );
}

/* ─── SVG chevrons ──────────────────────────────────────────────────────── */
const ChevDown = () => (
  <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
    <path d="M2 4l3.5 3.5L9 4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);
const ChevUp = () => (
  <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
    <path d="M2 7L5.5 3.5 9 7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);

/* ─── Main task step card ───────────────────────────────────────────────── */
function TaskStep({ msg }) {
  const [expanded, setExpanded] = useState(false);
  const st        = msg.status || 'running';
  const isRunning = st === 'running';
  const output    = msg.result || msg.output || '';
  const hasOutput = output.length > 8;
  const elapsed   = useElapsed(msg.timestamp, isRunning);

  const S           = STATUS[st] || STATUS.pending;
  const borderColor = S.border;

  return (
    <div style={{
      marginBottom: 5, borderRadius: theme.rMd,
      border: `1px solid ${isRunning ? theme.borderAccent : borderColor}`,
      background: theme.bgSurface,
      overflow: 'hidden',
      boxShadow: isRunning ? `0 0 0 2px ${theme.accent}14, ${theme.shadow}` : theme.shadow,
      transition: 'border-color 0.25s, box-shadow 0.25s',
    }}>

      {/* Live shimmer bar */}
      {isRunning && (
        <div style={{
          height: 2,
          background: `linear-gradient(90deg, ${theme.accentDim}, ${theme.accent}, ${theme.accentLight}, ${theme.accent}, ${theme.accentDim})`,
          backgroundSize: '240% 100%',
          animation: 'shimmer 1.8s linear infinite',
        }} />
      )}

      {/* Header */}
      <div
        onClick={() => hasOutput && setExpanded(p => !p)}
        style={{
          padding: '8px 12px', display: 'flex', alignItems: 'center', gap: 9,
          cursor: hasOutput ? 'pointer' : 'default',
          background: isRunning ? `${theme.accent}04` : 'transparent',
        }}>
        <StatusIcon status={st} />

        <span style={{
          flex: 1, fontSize: theme.fsSm, color: theme.textPrimary, lineHeight: 1.4,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          fontWeight: isRunning ? 500 : 400,
        }}>
          {msg.description || msg.label || msg.content || '任务执行中…'}
        </span>

        <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0 }}>
          {/* Active tool pill */}
          {isRunning && msg.toolActions?.length > 0 && (() => {
            const last = msg.toolActions[msg.toolActions.length - 1];
            if (last.ok == null) return (
              <span style={{
                fontSize: 10.5, fontFamily: theme.fontMono,
                padding: '1px 7px', borderRadius: theme.rSm,
                background: theme.accentDim, color: theme.accent,
                display: 'flex', alignItems: 'center', gap: 4,
              }}>
                <Spin size={7} color={theme.accent} />{last.tool}
              </span>
            );
            return null;
          })()}

          {/* Timer */}
          {isRunning && elapsed > 0 && (
            <span style={{
              fontSize: 10.5, color: theme.textMuted, fontFamily: theme.fontMono,
              padding: '1px 6px', borderRadius: theme.rSm, background: theme.bgElevated,
            }}>{elapsed}s</span>
          )}
          {!isRunning && msg.duration != null && (
            <span style={{ fontSize: 10.5, color: theme.textMuted, fontFamily: theme.fontMono }}>
              {msg.duration}s
            </span>
          )}

          {hasOutput && (
            <span style={{ color: theme.textMuted }}>
              {expanded ? <ChevUp /> : <ChevDown />}
            </span>
          )}
        </div>
      </div>

      {/* Tool chips (collapsed) */}
      {!expanded && msg.toolActions?.length > 0 && (
        <ToolChips actions={msg.toolActions} />
      )}

      {/* Expanded output */}
      {expanded && (
        <div style={{
          borderTop: `1px solid ${theme.border}`,
          padding: '10px 14px',
          background: theme.bgElevated,
          maxHeight: 340, overflowY: 'auto',
        }}>
          {msg.toolActions?.length > 0 && (
            <div style={{ marginBottom: 10 }}>
              <ToolChips actions={msg.toolActions} />
            </div>
          )}
          <Markdown text={output} />
        </div>
      )}
    </div>
  );
}

/* ─── Export ─────────────────────────────────────────────────────────────── */
export function StepMsg({ msg }) {
  if (msg.stepType === 'phase' || msg.stepType === 'swarm_layer') {
    return <PhaseDivider msg={msg} />;
  }
  return <TaskStep msg={msg} />;
}
