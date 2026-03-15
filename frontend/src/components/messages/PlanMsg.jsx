/**
 * PlanMsg — Task plan overview card shown inline in the conversation.
 */
import { theme } from '../../theme';

const STATUS_META = {
  pending:   { color: theme.textMuted,  dot: '#9ca3af' },
  running:   { color: theme.accent,     dot: theme.accent, pulse: true },
  completed: { color: theme.success,    dot: theme.success },
  failed:    { color: theme.danger,     dot: theme.danger },
  skipped:   { color: theme.textMuted,  dot: '#d1d5db' },
};

function StatusDot({ status }) {
  const m = STATUS_META[status] || STATUS_META.pending;
  if (status === 'completed') return (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none" style={{ flexShrink: 0 }}>
      <circle cx="7" cy="7" r="6.5" stroke={m.dot} strokeWidth="1.2"/>
      <path d="M4 7l2 2 4-4" stroke={m.dot} strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  );
  if (status === 'failed') return (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none" style={{ flexShrink: 0 }}>
      <circle cx="7" cy="7" r="6.5" stroke={m.dot} strokeWidth="1.2"/>
      <path d="M4.5 4.5l5 5M9.5 4.5l-5 5" stroke={m.dot} strokeWidth="1.4" strokeLinecap="round"/>
    </svg>
  );
  return (
    <span style={{
      display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
      background: m.dot, flexShrink: 0, marginTop: 4,
      animation: m.pulse ? 'pulse 1.2s ease-in-out infinite' : 'none',
    }} />
  );
}

export function PlanMsg({ msg }) {
  const tasks     = msg.tasks || msg.plan?.tasks || [];
  const total     = tasks.length;
  const completed = tasks.filter(t => t.status === 'completed').length;
  const failed    = tasks.filter(t => t.status === 'failed').length;
  const running   = tasks.filter(t => t.status === 'running').length;
  const allDone   = total > 0 && completed + failed === total;

  return (
    <div style={{
      marginBottom: 10,
      background: theme.bgSurface, border: `1px solid ${theme.border}`,
      borderRadius: theme.rMd, overflow: 'hidden',
      boxShadow: theme.shadow,
    }}>
      {/* Header */}
      <div style={{
        padding: '8px 13px', borderBottom: tasks.length ? `1px solid ${theme.border}` : 'none',
        display: 'flex', alignItems: 'center', gap: 8,
        background: theme.bgElevated,
      }}>
        <span style={{ fontSize: 14 }}>📋</span>
        <span style={{ fontWeight: 600, color: theme.textSecondary, fontSize: theme.fsSm, flex: 1 }}>
          执行计划
        </span>
        {total > 0 && (
          <span style={{
            fontSize: theme.fsXs, fontFamily: theme.fontMono,
            color: allDone ? theme.success : theme.textMuted,
            padding: '1px 7px', borderRadius: 99,
            background: allDone ? theme.successBg : theme.bgSurface,
            border: `1px solid ${allDone ? theme.successBorder : theme.borderLight}`,
          }}>
            {completed}/{total}
            {failed > 0 && <span style={{ color: theme.danger }}> · {failed}✗</span>}
            {running > 0 && <span style={{ color: theme.accent }}> · running</span>}
          </span>
        )}
      </div>

      {/* Task rows */}
      {tasks.length > 0 && (
        <div style={{ padding: '4px 0' }}>
          {tasks.map((t, i) => {
            const st = t.status || 'pending';
            const m  = STATUS_META[st] || STATUS_META.pending;
            return (
              <div key={t.id || i} style={{
                display: 'flex', alignItems: 'flex-start', gap: 9,
                padding: '5px 13px',
                borderBottom: i < tasks.length - 1 ? `1px solid ${theme.borderLight}` : 'none',
              }}>
                <span style={{
                  fontSize: 9.5, color: theme.textMuted, fontFamily: theme.fontMono,
                  fontWeight: 700, marginTop: 5, flexShrink: 0, width: 18, textAlign: 'right',
                }}>
                  {String(i + 1).padStart(2, '0')}
                </span>
                <StatusDot status={st} />
                <span style={{
                  color: st === 'completed' ? theme.textMuted : theme.textSecondary,
                  fontSize: theme.fsSm, lineHeight: 1.5, flex: 1,
                  textDecoration: st === 'skipped' ? 'line-through' : 'none',
                  fontWeight: st === 'running' ? 500 : 400,
                }}>
                  {t.description || t.title || t}
                </span>
                {t.type && t.type !== 'code' && (
                  <span style={{
                    fontSize: 10, padding: '1px 6px', borderRadius: theme.rSm,
                    background: theme.bgElevated, color: theme.textMuted,
                    fontFamily: theme.fontMono, flexShrink: 0, marginTop: 2,
                  }}>
                    {t.type}
                  </span>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
