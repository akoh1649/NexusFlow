/**
 * ui/index.jsx — Design primitives
 * Crisp, neutral, Linear-quality components.
 */
import { useState } from 'react';
import { theme, STATUS } from '../theme';

// ─── Btn ─────────────────────────────────────────────────────────────────────
export function Btn({ onClick, children, disabled, title, variant = 'default', size = 'sm', style: extra = {} }) {
  const [hov, setHov] = useState(false);
  const pad = { xs: '3px 7px', sm: '5px 11px', md: '7px 16px' }[size] ?? '5px 11px';
  const fs  = { xs: 10, sm: 11.5, md: 13 }[size] ?? 11.5;

  const v = {
    primary: {
      bg: hov ? theme.accentHover : theme.accent,
      border: 'transparent', color: '#fff',
      shadow: `0 1px 3px rgba(94,106,210,0.35)`,
    },
    danger: {
      bg: hov ? theme.dangerBg : 'transparent',
      border: hov ? theme.dangerBorder : theme.border,
      color: hov ? theme.danger : theme.textSecondary,
      shadow: 'none',
    },
    ghost: {
      bg: hov ? theme.bgHover : 'transparent',
      border: 'transparent',
      color: hov ? theme.textPrimary : theme.textSecondary,
      shadow: 'none',
    },
    default: {
      bg: hov ? theme.bgElevated : theme.bgSurface,
      border: hov ? theme.borderStrong : theme.border,
      color: hov ? theme.textPrimary : theme.textSecondary,
      shadow: 'none',
    },
  };
  const s = v[variant] || v.default;

  return (
    <button onClick={onClick} title={title} disabled={disabled}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        padding: pad, borderRadius: theme.r,
        border: `1px solid ${s.border}`,
        background: s.bg, color: s.color,
        fontSize: fs, fontWeight: 500,
        cursor: disabled ? 'not-allowed' : 'pointer',
        opacity: disabled ? 0.4 : 1,
        fontFamily: 'inherit',
        display: 'inline-flex', alignItems: 'center', gap: 5,
        transition: theme.transition, flexShrink: 0,
        letterSpacing: '0.01em',
        boxShadow: s.shadow,
        ...extra
      }}>
      {children}
    </button>
  );
}

// ─── Badge ───────────────────────────────────────────────────────────────────
export function Badge({ children, color, style: extra = {} }) {
  const c = color || theme.textSecondary;
  return (
    <span style={{
      fontSize: 10, fontWeight: 500,
      padding: '2px 7px', borderRadius: 99,
      background: `${c}12`, border: `1px solid ${c}25`,
      color: c, whiteSpace: 'nowrap', flexShrink: 0,
      letterSpacing: '0.03em',
      ...extra
    }}>
      {children}
    </span>
  );
}

// ─── Card ────────────────────────────────────────────────────────────────────
export function Card({ children, style: extra = {}, accentColor }) {
  return (
    <div style={{
      background: theme.bgSurface,
      border: `1px solid ${theme.border}`,
      borderLeft: accentColor ? `2px solid ${accentColor}` : undefined,
      borderRadius: theme.rMd,
      overflow: 'hidden',
      boxShadow: theme.shadow,
      ...extra
    }}>
      {children}
    </div>
  );
}
export function CardHeader({ children, style: extra = {} }) {
  return (
    <div style={{
      padding: '9px 14px',
      borderBottom: `1px solid ${theme.border}`,
      background: theme.bgElevated,
      display: 'flex', alignItems: 'center', gap: 8,
      ...extra
    }}>{children}</div>
  );
}
export function CardBody({ children, style: extra = {} }) {
  return <div style={{ padding: '10px 14px', ...extra }}>{children}</div>;
}

// ─── ProgressBar ─────────────────────────────────────────────────────────────
export function ProgressBar({ value, total, failed = 0 }) {
  const pct = total ? Math.round((value / total) * 100) : 0;
  const color = failed > 0 ? theme.danger : theme.accent;
  return (
    <div style={{ height: 2, background: theme.border, overflow: 'hidden', borderRadius: 99 }}>
      <div style={{
        height: '100%', background: color,
        width: `${pct}%`, transition: 'width 0.5s ease',
        opacity: 0.8,
      }} />
    </div>
  );
}

// ─── CopyBtn ─────────────────────────────────────────────────────────────────
export function CopyBtn({ text, style: extra = {}, lang = 'zh' }) {
  const [copied, setCopied] = useState(false);
  const [hov, setHov] = useState(false);
  return (
    <button
      onClick={() => navigator.clipboard.writeText(text || '').then(() => {
        setCopied(true); setTimeout(() => setCopied(false), 1800);
      })}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      title={lang === 'en' ? 'Copy' : '复制'}
      style={{
        background: hov ? theme.bgElevated : 'transparent',
        border: `1px solid ${copied ? theme.successBorder : hov ? theme.borderStrong : theme.border}`,
        borderRadius: theme.rSm,
        padding: '2px 8px', cursor: 'pointer',
        fontSize: 10.5, color: copied ? theme.success : theme.textMuted,
        fontFamily: 'inherit', display: 'inline-flex', alignItems: 'center', gap: 3,
        transition: theme.transition, flexShrink: 0,
        ...extra
      }}>
      {copied ? (lang === 'en' ? '✓ Copied' : '✓ 已复制') : (lang === 'en' ? 'Copy' : '复制')}
    </button>
  );
}

// ─── Dots (typing indicator) ──────────────────────────────────────────────────
export function Dots({ color = theme.accent }) {
  return (
    <div style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
      {[0,1,2].map(i => (
        <div key={i} style={{
          width: 4, height: 4, borderRadius: '50%', background: color,
          animation: `bounce 1.2s ease-in-out ${i * 0.16}s infinite`,
        }} />
      ))}
    </div>
  );
}

// ─── Spinner ─────────────────────────────────────────────────────────────────
export function Spinner({ size = 14, color = theme.textMuted }) {
  return (
    <div style={{
      width: size, height: size, borderRadius: '50%',
      border: `1.5px solid ${color}30`,
      borderTopColor: color,
      animation: 'spin 0.75s linear infinite',
      flexShrink: 0,
    }} />
  );
}

// ─── Avatars ─────────────────────────────────────────────────────────────────
export function AgentAvatar({ size = 28 }) {
  return (
    <div style={{
      width: size, height: size,
      borderRadius: Math.round(size * 0.3),
      flexShrink: 0,
      background: theme.bgSurface,
      border: `1px solid ${theme.borderStrong}`,
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      color: theme.textAccent, fontWeight: 700,
      fontSize: Math.round(size * 0.44),
      fontFamily: theme.fontMono,
    }}>
      S
    </div>
  );
}

export function UserAvatar({ size = 28 }) {
  return (
    <div style={{
      width: size, height: size,
      borderRadius: Math.round(size * 0.3),
      flexShrink: 0,
      background: theme.bgElevated,
      border: `1px solid ${theme.border}`,
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      color: theme.textSecondary, fontSize: Math.round(size * 0.44),
    }}>
      U
    </div>
  );
}

// ─── MetaRow ─────────────────────────────────────────────────────────────────
export function MetaRow({ name, timestamp }) {
  const time = timestamp ? new Date(timestamp).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) : '';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
      <span style={{ fontSize: 12, fontWeight: 600, color: theme.textSecondary }}>{name}</span>
      {time && <span style={{ fontSize: 10.5, color: theme.textMuted }}>{time}</span>}
    </div>
  );
}

// ─── StatusIcon ──────────────────────────────────────────────────────────────
export function StatusIcon({ status = 'pending', spin }) {
  const s = STATUS[status] || STATUS.pending;
  return (
    <span style={{
      fontSize: 11, fontWeight: 700, color: s.color, flexShrink: 0,
      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
      width: 16, height: 16,
      animation: spin || status === 'running' ? 'pulse 1.5s ease infinite' : 'none',
    }}>
      {s.icon}
    </span>
  );
}

// ─── Markdown (minimal safe renderer) ─────────────────────────────────────────
export function Markdown({ text = '' }) {
  if (!text) return null;
  const html = text
    // code blocks
    .replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) =>
      `<pre style="background:#f0ece0;border:1px solid rgba(0,0,0,0.09);border-radius:6px;padding:12px 14px;overflow-x:auto;margin:10px 0;"><code style="font-family:'SF Mono','Cascadia Code',Menlo,Consolas,monospace;font-size:12px;color:#25201a;white-space:pre;">${escHtml(code.trimEnd())}</code></pre>`
    )
    // inline code
    .replace(/`([^`]+)`/g, (_, c) =>
      `<code style="background:#eae6d8;border:1px solid rgba(0,0,0,0.1);border-radius:3px;padding:1px 5px;font-size:12px;font-family:'SF Mono','Cascadia Code',Menlo,monospace;color:#25201a;">${escHtml(c)}</code>`
    )
    // bold
    .replace(/\*\*([^*]+)\*\*/g, '<strong style="font-weight:600;color:#1c1710;">$1</strong>')
    // italic
    .replace(/\*([^*]+)\*/g, '<em>$1</em>')
    // headers
    .replace(/^### (.+)$/gm, '<h3 style="font-size:14px;font-weight:600;color:#1c1710;margin:14px 0 6px;">$1</h3>')
    .replace(/^## (.+)$/gm,  '<h2 style="font-size:15px;font-weight:600;color:#1c1710;margin:16px 0 7px;">$1</h2>')
    .replace(/^# (.+)$/gm,   '<h1 style="font-size:17px;font-weight:700;color:#1c1710;margin:18px 0 8px;">$1</h1>')
    // unordered list items
    .replace(/^[-*] (.+)$/gm, '<li style="margin:3px 0;padding-left:4px;">$1</li>')
    // ordered list items
    .replace(/^\d+\. (.+)$/gm, '<li style="margin:3px 0;padding-left:4px;">$1</li>')
    // links
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" style="color:#8b95f5;text-decoration:none;" onmouseover="this.style.textDecoration=\'underline\'" onmouseout="this.style.textDecoration=\'none\'">$1</a>')
    // line breaks to paragraphs
    .split(/\n\n+/).map(p =>
      p.trim() && !p.trim().startsWith('<') ? `<p style="margin:0 0 10px;line-height:1.65;">${p.replace(/\n/g, '<br/>')}</p>` : p
    ).join('\n');

  return (
    <div
      style={{ fontSize: 13.5, color: theme.textSecondary, lineHeight: 1.65 }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

function escHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// ─── IconButton (SVG-first, used in new components) ───────────────────────────
export function IconButton({ onClick, children, title, active, size = 32 }) {
  const [hov, setHov] = useState(false);
  return (
    <button onClick={onClick} title={title}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        width: size, height: size,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: active ? theme.accentDim : hov ? theme.bgElevated : 'transparent',
        border: `1px solid ${active ? theme.borderAccent : hov ? theme.border : 'transparent'}`,
        borderRadius: theme.r,
        cursor: 'pointer', color: active ? theme.accent : hov ? theme.textSecondary : theme.textMuted,
        transition: theme.transition, flexShrink: 0,
      }}>
      {children}
    </button>
  );
}

// ─── Divider ─────────────────────────────────────────────────────────────────
export function Divider({ margin = '8px 0' }) {
  return <div style={{ height: 1, background: theme.borderLight, margin }} />;
}

// ─── SectionTitle ─────────────────────────────────────────────────────────────
export function SectionTitle({ children }) {
  return (
    <div style={{
      fontSize: 10, fontWeight: 600, color: theme.textMuted,
      letterSpacing: '0.08em', textTransform: 'uppercase',
      padding: '12px 4px 5px', fontFamily: theme.fontMono,
    }}>
      {children}
    </div>
  );
}
