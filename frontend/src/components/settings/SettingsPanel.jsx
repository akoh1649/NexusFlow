/**
 * SettingsPanel — Redesigned modal with vertical sidebar navigation.
 * Linear-style: icon + label tabs on left, content on right.
 */
import { useState } from 'react';
import { theme } from '../../theme';
import { getLang } from '../../i18n';
import ApiSettings     from './ApiSettings';
import ModelSettings   from './ModelSettings';
import McpSettings     from './McpSettings';
import SkillSettings   from './SkillSettings';
import SearchSettings  from './SearchSettings';
import AgentSettings   from './AgentSettings';
import RuntimeSettings from './RuntimeSettings';

const TABS = [
  { id: 'api',     label: 'API Providers',   icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <rect x="1.5" y="1.5" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M5 5.5l-2 2 2 2M10 5.5l2 2-2 2M7 4.5l1 6" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  )},
  { id: 'models',  label: 'Model Config',   icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <circle cx="7.5" cy="5" r="3" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M2 13c0-3.04 2.46-5.5 5.5-5.5S13 9.96 13 13" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round"/>
    </svg>
  )},
  { id: 'mcp',     label: 'MCP Servers', icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <circle cx="4" cy="7.5" r="2.5" stroke="currentColor" strokeWidth="1.3"/>
      <circle cx="11" cy="7.5" r="2.5" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M6.5 7.5h2" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round"/>
    </svg>
  )},
  { id: 'skills',  label: 'Skills',     icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <path d="M10 1.5L4.5 8H8l-2.5 5.5L12 6H8.5L10 1.5z" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  )},
  { id: 'search',  label: 'Search',   icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <circle cx="6.5" cy="6.5" r="4.5" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M10 10l3 3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
    </svg>
  )},
  { id: 'agents',  label: 'Agent Arch', icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <circle cx="7.5" cy="7.5" r="2" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M7.5 1v2.5M7.5 11.5V14M1 7.5h2.5M11.5 7.5H14M3.2 3.2l1.77 1.77M10.03 10.03l1.77 1.77M3.2 11.8l1.77-1.77M10.03 4.97l1.77-1.77" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round"/>
    </svg>
  )},
  { id: 'runtime', label: 'Runtime',      icon: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <rect x="2" y="2" width="11" height="8" rx="1.5" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M4.5 12.5h6M7.5 10v2.5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round"/>
      <path d="M5 6l1.5 1.5L8.5 5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  )},
];

export default function SettingsPanel({ onClose }) {
  const [tab, setTab] = useState('api');
  const lang = getLang();

  const currentTab = TABS.find(t => t.id === tab) || TABS[0];

  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 1000,
      background: theme.bgOverlay, backdropFilter: 'blur(6px)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
    }} onClick={e => { if (e.target === e.currentTarget) onClose(); }}>

      <div style={{
        background: theme.bgSurface,
        borderRadius: theme.rXl,
        width: 'min(900px, 96vw)',
        maxHeight: '90vh',
        display: 'flex',
        border: `1px solid ${theme.border}`,
        boxShadow: theme.shadowXl,
        overflow: 'hidden',
        fontFamily: theme.fontSans,
        animation: 'fadeIn 0.16s ease',
      }}>

        {/* ── Left sidebar navigation ────────────────────────────────── */}
        <div style={{
          width: 200, flexShrink: 0,
          background: theme.bgSidebar,
          borderRight: `1px solid ${theme.border}`,
          display: 'flex', flexDirection: 'column',
          padding: '0 0 12px',
        }}>
          {/* Modal title */}
          <div style={{
            padding: '16px 16px 12px',
            borderBottom: `1px solid ${theme.border}`,
            flexShrink: 0,
          }}>
            <div style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>
              Settings
            </div>
          </div>

          {/* Tab list */}
          <div style={{ flex: 1, overflowY: 'auto', padding: '8px 8px 0' }}>
            {TABS.map(t => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                style={{
                  width: '100%', padding: '8px 10px',
                  borderRadius: theme.r, border: 'none',
                  cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 9,
                  textAlign: 'left', fontFamily: 'inherit', fontSize: theme.fsSm,
                  fontWeight: tab === t.id ? 600 : 400,
                  background: tab === t.id ? theme.bgActive : 'transparent',
                  color: tab === t.id ? theme.textPrimary : theme.textMuted,
                  borderLeft: `2px solid ${tab === t.id ? theme.accent : 'transparent'}`,
                  transition: theme.transition, marginBottom: 1,
                }}
                onMouseEnter={e => { if (tab !== t.id) { e.currentTarget.style.background = theme.bgHover; e.currentTarget.style.color = theme.textSecondary; } }}
                onMouseLeave={e => { if (tab !== t.id) { e.currentTarget.style.background = 'transparent'; e.currentTarget.style.color = theme.textMuted; } }}
              >
                <span style={{ color: tab === t.id ? theme.accent : 'inherit', display: 'flex', flexShrink: 0 }}>
                  {t.icon}
                </span>
                {t.label}
              </button>
            ))}
          </div>
        </div>

        {/* ── Right: content area ────────────────────────────────────── */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minWidth: 0 }}>
          {/* Content header */}
          <div style={{
            padding: '14px 22px',
            borderBottom: `1px solid ${theme.border}`,
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            flexShrink: 0, background: theme.bgSurface,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
              <span style={{ color: theme.accent, display: 'flex' }}>{currentTab.icon}</span>
              <span style={{ fontSize: theme.fsMd, fontWeight: 600, color: theme.textPrimary }}>
                {currentTab.label}
              </span>
            </div>
            <button
              onClick={onClose}
              style={{
                width: 28, height: 28, borderRadius: theme.r,
                border: `1px solid ${theme.border}`,
                background: 'transparent', color: theme.textMuted,
                cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                transition: theme.transition, fontSize: 14,
              }}
              onMouseEnter={e => { e.currentTarget.style.background = theme.bgHover; e.currentTarget.style.color = theme.textPrimary; e.currentTarget.style.borderColor = theme.borderStrong; }}
              onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; e.currentTarget.style.color = theme.textMuted; e.currentTarget.style.borderColor = theme.border; }}
            >
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                <path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/>
              </svg>
            </button>
          </div>

          {/* Tab content */}
          <div style={{ flex: 1, overflowY: 'auto', padding: '22px 24px', background: theme.bg }}>
            {tab === 'api'     && <ApiSettings />}
            {tab === 'models'  && <ModelSettings />}
            {tab === 'mcp'     && <McpSettings />}
            {tab === 'skills'  && <SkillSettings />}
            {tab === 'search'  && <SearchSettings />}
            {tab === 'agents'  && <AgentSettings lang={lang} />}
            {tab === 'runtime' && <RuntimeSettings />}
          </div>
        </div>
      </div>
    </div>
  );
}
