/**
 * constants/skills.js
 * Single source of truth for all skill metadata.
 * Previously duplicated across SkillPicker.jsx and ChatMessage.jsx.
 */

export const SKILLS = {
  'pdf-processing':       { icon: '📄', color: '#e2420d' },
  'web-scraping':         { icon: '🌐', color: '#0ea5e9' },
  'data-analysis':        { icon: '📊', color: '#7c6fcd' },
  'bfl-api':              { icon: '🎨', color: '#d97706' },
  'flux-best-practices':  { icon: '✨', color: '#ec4899' },
  'image-generation':     { icon: '🖼️', color: '#8b5cf6' },
  'code-execution':       { icon: '💻', color: '#10b981' },
  'file-management':      { icon: '📁', color: '#64748b' },
  'excel-processing':     { icon: '📈', color: '#16a34a' },
  'word-processing':      { icon: '📝', color: '#2563eb' },
  'database-query':       { icon: '🗄️', color: '#f59e0b' },
  'api-integration':      { icon: '🔌', color: '#0891b2' },
  'email-processing':     { icon: '📧', color: '#dc2626' },
  'text-extraction':      { icon: '🔤', color: '#7c3aed' },
  'chart-generation':     { icon: '📉', color: '#0d9488' },
  'video-processing':     { icon: '🎬', color: '#b91c1c' },
  'audio-processing':     { icon: '🎵', color: '#7e22ce' },
  'translation':          { icon: '🌏', color: '#0369a1' },
  'summarization':        { icon: '📋', color: '#78716c' },
  'math-computation':     { icon: '🔢', color: '#b45309' },
  // Built-in skills (no API key required)
  'data-analyst':         { icon: '🔬', color: '#6366f1' },
  'code-reviewer':        { icon: '🔍', color: '#f97316' },
  'test-suite-writer':    { icon: '🧪', color: '#22c55e' },
  'report-compiler':      { icon: '📑', color: '#8b5cf6' },
  'latex-formatter':      { icon: '📐', color: '#0c4a6e' },
  'data-cleaner':         { icon: '🧹', color: '#14b8a6' },
  'bash-automation':      { icon: '⚙️', color: '#475569' },
  'meeting-notes':        { icon: '🗒️', color: '#a855f7' },
  'dependency-auditor':   { icon: '🛡️', color: '#dc2626' },
  'workspace-organizer':  { icon: '🗂️', color: '#0284c7' },
};

/** Get icon + color with fallback */
export function getSkillMeta(name) {
  return SKILLS[name] || { icon: '🔧', color: '#c9623f' };
}
