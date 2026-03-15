/**
 * AskMsg — Agent asking for user input. Clean card with auto-focused input.
 */
import { useEffect, useRef, useState } from 'react';
import { theme } from '../../theme';

const SOURCE_COLOR = {
  agent: theme.accent, chat: theme.green, swarm: theme.yellow, skill: theme.accent,
};

export function AskMsg({ msg, onAnswer }) {
  const [value,    setValue]    = useState('');
  const [answered, setAnswered] = useState(msg.answered || false);
  const inputRef = useRef(null);
  const color    = SOURCE_COLOR[msg.source] || theme.accent;

  useEffect(() => { if (!answered) inputRef.current?.focus(); }, [answered]);
  useEffect(() => { if (msg.answered) setAnswered(true); }, [msg.answered]);

  function submit() {
    const v = value.trim();
    if (!v || answered) return;
    setAnswered(true);
    onAnswer(v);
  }

  return (
    <div style={{
      marginBottom: 18,
      border: `1px solid ${color}44`,
      borderRadius: `${theme.rSm} ${theme.rMd} ${theme.rMd} ${theme.rMd}`,
      background: theme.bgSurface,
      overflow: 'hidden',
      boxShadow: `0 0 0 3px ${color}0c, ${theme.shadow}`,
    }}>
      {/* Accent top bar */}
      <div style={{ height: 2.5, background: `linear-gradient(90deg, ${color}, ${color}88)` }} />

      {/* Content */}
      <div style={{ padding: '12px 16px' }}>
        {/* Source label */}
        <div style={{
          fontSize: theme.fsXs, fontWeight: 700, color,
          textTransform: 'uppercase', letterSpacing: '0.06em',
          marginBottom: 9, display: 'flex', alignItems: 'center', gap: 6,
        }}>
          <span>💬</span>
          <span>{msg.source || 'Agent'} 需要您的输入</span>
        </div>

        {/* Question */}
        <div style={{
          fontSize: theme.fsMd, color: theme.textPrimary,
          lineHeight: 1.65, marginBottom: 12,
        }}>
          {msg.question}
        </div>

        {answered ? (
          <div style={{
            fontSize: theme.fsSm, color: theme.textMuted,
            padding: '6px 10px',
            background: theme.bgElevated, borderRadius: theme.r,
            borderLeft: `2px solid ${color}44`,
            display: 'flex', alignItems: 'center', gap: 6,
          }}>
            <svg width="11" height="11" viewBox="0 0 11 11" fill="none">
              <circle cx="5.5" cy="5.5" r="5" stroke={color} strokeWidth="1.2"/>
              <path d="M3 5.5l2 2 3-3" stroke={color} strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
            </svg>
            <span>已回复：{value}</span>
          </div>
        ) : (
          <div style={{ display: 'flex', gap: 8 }}>
            <input
              ref={inputRef}
              value={value}
              onChange={e => setValue(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && !e.shiftKey && submit()}
              placeholder="在此输入回答，按 Enter 提交…"
              style={{
                flex: 1, padding: '8px 12px', borderRadius: theme.r,
                border: `1px solid ${color}44`,
                background: theme.bgInput, color: theme.textPrimary,
                fontSize: theme.fsMd, fontFamily: 'inherit',
                outline: 'none', transition: theme.transition,
              }}
              onFocus={e => { e.target.style.borderColor = color; e.target.style.boxShadow = `0 0 0 2px ${color}18`; }}
              onBlur={e  => { e.target.style.borderColor = `${color}44`; e.target.style.boxShadow = 'none'; }}
            />
            <button
              onClick={submit}
              style={{
                padding: '8px 18px', borderRadius: theme.r,
                background: `linear-gradient(135deg, ${color}, ${color}cc)`,
                border: 'none', color: '#fff',
                fontSize: theme.fsSm, fontWeight: 600, cursor: 'pointer',
                fontFamily: 'inherit', whiteSpace: 'nowrap',
                boxShadow: `0 2px 8px ${color}38`,
              }}>
              提交
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
