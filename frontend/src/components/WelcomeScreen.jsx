/**
 * WelcomeScreen — Redesigned with large centred layout,
 * mode-coloured gradient icon, and polished starter cards.
 */
import { theme } from '../theme';
import { MODE_BY_ID } from '../constants/modes';
import { getModeContent } from '../i18n';

const MODE_GRADIENTS = {
  agent:        'linear-gradient(135deg, #c9623f 0%, #e8864f 100%)',
  chat:         'linear-gradient(135deg, #16a34a 0%, #22c55e 100%)',
  skill:        'linear-gradient(135deg, #d97706 0%, #f59e0b 100%)',
  swarm_offtime:'linear-gradient(135deg, #2563eb 0%, #6366f1 100%)',
  swarm_ontime: 'linear-gradient(135deg, #ea580c 0%, #ef4444 100%)',
};

export function WelcomeScreen({ uiMode, onStarter, lang = 'zh' }) {
  const mode    = MODE_BY_ID[uiMode];
  if (!mode) return null;
  const content  = getModeContent(uiMode, lang) || mode;
  const welcome  = content.welcome || mode.welcome;
  const starters = content.starters || mode.starters;
  const gradient = MODE_GRADIENTS[uiMode] || MODE_GRADIENTS.agent;

  return (
    <div style={{
      padding: '52px 16px 32px', textAlign: 'center',
      animation: 'fadeIn 0.35s ease',
      display: 'flex', flexDirection: 'column', alignItems: 'center',
    }}>
      {/* Mode icon mark */}
      <div style={{
        width: 56, height: 56, borderRadius: 18, marginBottom: 18,
        background: gradient,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontSize: 26,
        boxShadow: '0 8px 24px rgba(0,0,0,0.12), 0 2px 6px rgba(0,0,0,0.08)',
        position: 'relative', overflow: 'hidden',
      }}>
        <div style={{
          position: 'absolute', inset: 0,
          background: 'linear-gradient(135deg, rgba(255,255,255,0.2) 0%, transparent 60%)',
        }} />
        <span style={{ position: 'relative', zIndex: 1 }}>{mode.icon}</span>
      </div>

      {/* Title */}
      <h2 style={{
        fontSize: 22, fontWeight: 700, color: theme.textPrimary,
        marginBottom: 8, letterSpacing: '-0.03em',
        fontFamily: theme.fontDisp, lineHeight: 1.25,
      }}>
        {welcome.title}
      </h2>

      {/* Subtitle */}
      <p style={{
        fontSize: theme.fsMd, color: theme.textMuted,
        marginBottom: 36, maxWidth: 440, lineHeight: 1.6,
      }}>
        {welcome.sub}
      </p>

      {/* Starter cards */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(2, 1fr)',
        gap: 10, maxWidth: 580, width: '100%', textAlign: 'left',
      }}>
        {starters.map((s, i) => (
          <StarterCard key={i} s={s} gradient={gradient} onClick={() => onStarter(s.text)} />
        ))}
      </div>
    </div>
  );
}

function StarterCard({ s, gradient, onClick }) {
  const [hov, setHov] = useState(false);

  return (
    <button
      onClick={onClick}
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        padding: '14px 16px', borderRadius: theme.rMd,
        border: `1.5px solid ${hov ? theme.borderStrong : theme.border}`,
        background: hov ? theme.bgSurface : 'transparent',
        cursor: 'pointer', textAlign: 'left',
        transition: theme.transition, fontFamily: 'inherit',
        boxShadow: hov ? theme.shadow : 'none',
        transform: hov ? 'translateY(-1px)' : 'none',
        display: 'flex', flexDirection: 'column', gap: 5,
      }}>

      {/* Icon + label row */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
        <div style={{
          width: 22, height: 22, borderRadius: 7, flexShrink: 0,
          background: gradient,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontSize: 12,
        }}>
          {s.icon}
        </div>
        <span style={{
          fontSize: theme.fsSm, fontWeight: 600, color: theme.textSecondary,
        }}>
          {s.label}
        </span>
      </div>

      {/* Preview text */}
      <div style={{
        fontSize: theme.fsSm, color: theme.textMuted, lineHeight: 1.5,
        display: '-webkit-box', WebkitLineClamp: 2,
        WebkitBoxOrient: 'vertical', overflow: 'hidden',
      }}>
        {s.text}
      </div>
    </button>
  );
}

// Need useState for the StarterCard hover state
import { useState } from 'react';
