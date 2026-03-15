/**
 * SwarmStepMsg — Rich real-time swarm task card.
 * Worker assignment, live timer, tool activity, result preview.
 */
import { useEffect, useRef, useState } from 'react';
import { theme, STATUS } from '../../theme';
import { Markdown } from '../../ui';

const ROLE_PALETTE = {
  planner:    { color: theme.textAccent, label: '规划' },
  manager:    { color: theme.yellow,     label: '管理' },
  worker:     { color: theme.green,      label: '执行' },
  supervisor: { color: theme.violet,     label: '监督' },
  rescuer:    { color: theme.danger,     label: '救援' },
};

function useElapsed(startTs, active) {
  const [s, setS] = useState(0);
  const iv = useRef(null);
  useEffect(() => {
    if (!active || !startTs) { setS(0); return; }
    const tick = () => setS(Math.floor((Date.now() - startTs) / 1000));
    tick(); iv.current = setInterval(tick, 1000);
    return () => clearInterval(iv.current);
  }, [active, startTs]);
  return s;
}

function Spin({ size = 9, color = theme.textAccent }) {
  return (
    <span style={{
      display: 'inline-block', width: size, height: size, borderRadius: '50%',
      border: `1.5px solid ${color}28`, borderTopColor: color,
      animation: 'spin 0.75s linear infinite', flexShrink: 0,
    }} />
  );
}

const ChevDown = () => (
  <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
    <path d="M2 4l3.5 3.5L9 4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);
const ChevUp = () => (
  <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
    <path d="M2 7l3.5-3.5L9 7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
);

export function SwarmStepMsg({ msg }) {
  const [expanded, setExpanded] = useState(false);
  const st        = msg.status || 'pending';
  const isRunning = st === 'running';
  const isFailed  = st === 'failed';
  const isDone    = st === 'completed';
  const result    = msg.result || '';
  const hasResult = result.length > 8;
  const elapsed   = useElapsed(msg.timestamp, isRunning);

  const role = (msg.workerRole || msg.role || 'worker').toLowerCase();
  const rpal = ROLE_PALETTE[role] || ROLE_PALETTE.worker;
  const S    = STATUS[st] || STATUS.pending;

  const leftBorder = isFailed ? theme.danger : isDone ? theme.success : isRunning ? theme.accent : theme.border;

  return (
    <div style={{
      marginBottom: 5, borderRadius: theme.rMd,
      border: `1px solid ${isRunning ? theme.borderAccent : S.border}`,
      borderLeft: `3px solid ${leftBorder}`,
      background: theme.bgSurface, overflow: 'hidden',
      boxShadow: isRunning ? `0 0 0 2px ${theme.accent}12, ${theme.shadow}` : theme.shadow,
      transition: 'border-color 0.25s, box-shadow 0.25s',
    }}>
      {/* Shimmer bar */}
      {isRunning && (
        <div style={{
          height: 2,
          background: `linear-gradient(90deg, ${theme.accentDim}, ${theme.accent}, ${theme.accentLight}, ${theme.accent}, ${theme.accentDim})`,
          backgroundSize: '240% 100%',
          animation: 'shimmer 1.8s linear infinite',
        }} />
      )}

      {/* Main row */}
      <div
        onClick={() => hasResult && setExpanded(p => !p)}
        style={{
          padding: '8px 12px', display: 'flex', alignItems: 'center', gap: 8,
          cursor: hasResult ? 'pointer' : 'default',
          background: isFailed ? `${theme.danger}04` : isRunning ? `${theme.accent}04` : 'transparent',
        }}>

        {/* Status icon */}
        <span style={{
          fontSize: theme.fsSm, fontWeight: 700, color: S.color, flexShrink: 0,
          animation: isRunning ? 'pulse 1.5s ease infinite' : 'none',
        }}>
          {S.icon}
        </span>

        {/* Description */}
        <span style={{
          flex: 1, fontSize: theme.fsSm, color: theme.textPrimary, lineHeight: 1.4,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          fontWeight: isRunning ? 500 : 400,
        }}>
          {msg.description || msg.label || msg.taskId || '任务'}
        </span>

        {/* Right metadata */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0 }}>
          {/* Role pill */}
          <span style={{
            fontSize: 10, fontWeight: 600, letterSpacing: '0.04em',
            padding: '1px 7px', borderRadius: 99,
            background: `${rpal.color}10`, border: `1px solid ${rpal.color}25`,
            color: rpal.color,
          }}>
            {rpal.label}
          </span>

          {/* Worker ID */}
          {msg.worker && (
            <span style={{ fontSize: 10.5, color: theme.textMuted, fontFamily: theme.fontMono }}>
              {msg.worker}
            </span>
          )}

          {/* Live spinner + timer */}
          {isRunning && (
            <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              <Spin color={theme.accent} />
              {elapsed > 0 && (
                <span style={{
                  fontSize: 10.5, color: theme.textMuted,
                  fontFamily: theme.fontMono, padding: '1px 6px',
                  borderRadius: theme.rSm, background: theme.bgElevated,
                }}>
                  {elapsed}s
                </span>
              )}
            </span>
          )}

          {hasResult && <span style={{ color: theme.textMuted }}>{expanded ? <ChevUp /> : <ChevDown />}</span>}
        </div>
      </div>

      {/* Collapsed result preview */}
      {!expanded && hasResult && (isDone || isFailed) && (
        <div style={{
          borderTop: `1px solid ${theme.borderLight}`,
          padding: '5px 12px 6px',
          fontSize: theme.fsSm, color: isFailed ? theme.danger : theme.textMuted,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          fontFamily: theme.fontMono,
        }}>
          {result.split('\n')[0].slice(0, 120)}{result.length > 120 ? ' …' : ''}
        </div>
      )}

      {/* Expanded output */}
      {expanded && hasResult && (
        <div style={{
          borderTop: `1px solid ${theme.border}`,
          padding: '10px 14px', background: theme.bgElevated,
          maxHeight: 320, overflowY: 'auto',
        }}>
          <Markdown text={result} />
        </div>
      )}
    </div>
  );
}
