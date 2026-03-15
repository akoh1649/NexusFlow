/**
 * UserMsg — User message bubble, right-aligned.
 * Cleaner floating bubble with no avatar clutter.
 */
import { theme } from '../../theme';

export function UserMsg({ msg }) {
  return (
    <div style={{
      display: 'flex', justifyContent: 'flex-end',
      marginBottom: 20, paddingLeft: 60,
    }}>
      <div style={{ maxWidth: 660, minWidth: 0 }}>
        {/* Image attachments */}
        {msg.images?.length > 0 && (
          <div style={{
            display: 'flex', gap: 6, marginBottom: 6, flexWrap: 'wrap',
            justifyContent: 'flex-end',
          }}>
            {msg.images.map((img, i) => (
              <img key={i} src={img.dataUrl} alt="attachment" style={{
                maxWidth: 200, maxHeight: 140, borderRadius: theme.rMd,
                border: `1px solid ${theme.border}`, objectFit: 'cover',
                boxShadow: theme.shadow,
              }} />
            ))}
          </div>
        )}

        {/* Text bubble */}
        {msg.content && (
          <div style={{
            display: 'inline-block',
            padding: '10px 15px',
            background: theme.bgMsgUser,
            border: `1px solid ${theme.borderStrong}`,
            borderRadius: '14px 4px 14px 14px',
            fontSize: theme.fsMd, color: theme.textPrimary,
            lineHeight: 1.65, whiteSpace: 'pre-wrap',
            wordBreak: 'break-word', boxShadow: theme.shadow,
          }}>
            {msg.content}
          </div>
        )}

        {/* Timestamp */}
        {msg.timestamp && (
          <div style={{
            textAlign: 'right', marginTop: 3,
            fontSize: 10.5, color: theme.textMuted,
          }}>
            {new Date(msg.timestamp).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}
          </div>
        )}
      </div>
    </div>
  );
}
