/**
 * NexusFlow Design Token System — Ivory Parchment Edition
 * Warm ivory base, cross-hatch texture, fully unified typography.
 */
export const theme = {
  bg:          '#f9f6ef',
  bgSidebar:   '#f3ede0',
  bgSurface:   '#faf7f0',   // warm ivory — NOT pure white
  bgElevated:  '#f4f0e6',
  bgHover:     'rgba(0,0,0,0.045)',
  bgActive:    'rgba(72,86,185,0.09)',
  bgInput:     '#faf8f2',
  bgChat:      '#f9f6ef',
  bgMsgUser:   '#edeae0',
  bgMsgAI:     'transparent',
  bgOverlay:   'rgba(28,22,14,0.52)',

  border:      'rgba(0,0,0,0.09)',
  borderLight: 'rgba(0,0,0,0.05)',
  borderStrong:'rgba(0,0,0,0.14)',
  borderFocus: '#4856b9',
  borderAccent:'rgba(72,86,185,0.32)',

  textPrimary:   '#1c1710',
  textSecondary: '#3e3830',
  textMuted:     '#7a7060',
  textInverse:   '#ffffff',
  textAccent:    '#4856b9',

  accent:      '#4856b9',
  accentHover: '#5566cc',
  accentLight: '#6878d8',
  accentDim:   'rgba(72,86,185,0.1)',
  accentBorder:'rgba(72,86,185,0.28)',
  accentAlpha: 'rgba(72,86,185,0.09)',

  success:       '#1a7d5c',
  successBg:     'rgba(26,125,92,0.09)',
  successBorder: 'rgba(26,125,92,0.24)',
  danger:        '#be2d32',
  dangerBg:      'rgba(190,45,50,0.08)',
  dangerBorder:  'rgba(190,45,50,0.24)',
  warning:       '#b05d0f',
  warningBg:     'rgba(176,93,15,0.09)',
  warningBorder: 'rgba(176,93,15,0.24)',
  info:          '#0369a1',
  infoBg:        'rgba(3,105,161,0.09)',

  green:  '#1a7d5c', red: '#be2d32', yellow: '#b05d0f', blue: '#0369a1',
  violet: '#6d28d9', rose: '#be2d32', emerald:'#1a7d5c', amber: '#b05d0f',

  shadow:    '0 1px 4px rgba(0,0,0,0.07)',
  shadowMd:  '0 4px 14px rgba(0,0,0,0.09)',
  shadowLg:  '0 8px 28px rgba(0,0,0,0.11)',
  shadowXl:  '0 20px 56px rgba(0,0,0,0.13)',

  r:'6px', rSm:'4px', rMd:'9px', rLg:'13px', rXl:'17px',

  // Unified font sizes — use THESE everywhere for consistency
  fsXs: '10.5px',
  fsSm: '12px',
  fsMd: '13.5px',
  fsLg: '15px',
  fsXl: '17px',

  fontSans: "-apple-system,'SF Pro Text','PingFang SC','HarmonyOS Sans SC','Microsoft YaHei UI','Segoe UI Variable Text',sans-serif",
  fontDisp: "-apple-system,'SF Pro Display','PingFang SC','HarmonyOS Sans SC','Microsoft YaHei UI',sans-serif",
  fontMono: "'SF Mono','Cascadia Code','JetBrains Mono','Fira Code',Menlo,Consolas,monospace",

  transition: 'all 0.12s ease',
  transitionFast: 'all 0.07s ease',
};

export const STATUS = {
  pending:   { icon:'·',  color:'#9a8f80', bg:'transparent',               border:'rgba(154,143,128,0.22)', label:'等待' },
  running:   { icon:'◉',  color:'#4856b9', bg:'rgba(72,86,185,0.07)',       border:'rgba(72,86,185,0.22)',   label:'执行中' },
  completed: { icon:'✓',  color:'#1a7d5c', bg:'rgba(26,125,92,0.07)',       border:'rgba(26,125,92,0.2)',    label:'完成' },
  failed:    { icon:'✗',  color:'#be2d32', bg:'rgba(190,45,50,0.07)',       border:'rgba(190,45,50,0.2)',    label:'失败' },
  skipped:   { icon:'—',  color:'#9a8f80', bg:'transparent',               border:'rgba(154,143,128,0.16)', label:'跳过' },
  stalled:   { icon:'⚠',  color:'#b05d0f', bg:'rgba(176,93,15,0.07)',       border:'rgba(176,93,15,0.2)',    label:'超时' },
  rescue:    { icon:'↺',  color:'#6d28d9', bg:'rgba(109,40,217,0.07)',      border:'rgba(109,40,217,0.2)',   label:'救援' },
};

// Cross-hatch paper texture data URI for body
export const BODY_TEXTURE = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='28' height='28'%3E%3Cline x1='0' y1='28' x2='28' y2='0' stroke='%23c4ae8a' stroke-width='0.4' opacity='0.18'/%3E%3Cline x1='0' y1='0' x2='28' y2='28' stroke='%23c4ae8a' stroke-width='0.4' opacity='0.1'/%3E%3C/svg%3E"), url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.88' numOctaves='4' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23n)' opacity='0.022'/%3E%3C/svg%3E")`;
