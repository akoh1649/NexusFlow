/**
 * ResponseMsg — AI response bubble, left-aligned.
 * Clean card layout with inline copy button.
 */
import { theme } from '../../theme';
import { CopyBtn, Markdown } from '../../ui';

function NexusIcon({ size = 26 }) {
  return (
    <div style={{
      width: size, height: size,
      borderRadius: Math.round(size * 0.32),
      flexShrink: 0,
      background: 'linear-gradient(135deg, #4856b9 0%, #7c3aed 100%)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      color: '#fff', fontWeight: 800,
      fontSize: Math.round(size * 0.46),
      fontFamily: '"SF Pro Display", system-ui, sans-serif',
      boxShadow: '0 2px 8px rgba(72,86,185,0.30)',
      letterSpacing: '-0.5px', flexShrink: 0,
    }}>
      N
    </div>
  );
}

export function ResponseMsg({ msg }) {
  const isChat = msg.type === 'chat_reply';
  const name   = isChat ? 'Chat' : 'NexusFlow';

  return (
    <div style={{
      display: 'flex', alignItems: 'flex-start', gap: 10,
      marginBottom: 22, paddingRight: 60,
    }}>
      <NexusIcon />

      <div style={{ flex: 1, minWidth: 0 }}>
        {/* Name + time */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
          <span style={{ fontSize: theme.fsSm, fontWeight: 600, color: theme.textSecondary }}>{name}</span>
          {msg.timestamp && (
            <span style={{ fontSize: 10.5, color: theme.textMuted }}>
              {new Date(msg.timestamp).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}
            </span>
          )}
          <div style={{ marginLeft: 'auto' }}>
            <CopyBtn text={msg.content} />
          </div>
        </div>

        {/* Content card */}
        <div style={{
          padding: '13px 17px',
          background: theme.bgSurface,
          borderRadius: '3px 14px 14px 14px',
          border: `1px solid ${theme.border}`,
          borderLeft: `2.5px solid ${theme.accent}55`,
          boxShadow: theme.shadow,
        }}>
          <Markdown text={msg.content} />
        </div>
      </div>
    </div>
  );
}
