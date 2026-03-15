/**
 * Sidebar — Linear-style icon rail (52px collapsed) that expands to 248px.
 * Rebuilt with SVG icons, cleaner sections, model config in collapsible panel.
 */
import { useEffect, useRef, useState } from 'react';
import { theme } from '../theme';
import { t } from '../i18n';

const PROVIDER_TEMPLATES = {
  deepseek:  { base_url:'https://api.deepseek.com/v1',   placeholder:'sk-...' },
  openai:    { base_url:'https://api.openai.com/v1',     placeholder:'sk-...' },
  anthropic: { base_url:'https://api.anthropic.com',     placeholder:'sk-ant-...' },
  google:    { base_url:'https://generativelanguage.googleapis.com/v1beta', placeholder:'AIza...' },
  moonshot:  { base_url:'https://api.moonshot.cn/v1',    placeholder:'sk-...' },
  proxy:     { base_url:'https://your-proxy.com/v1',     placeholder:'your-key' },
};

// ─── SVG Icon Library ─────────────────────────────────────────────────────────
const icons = {
  newChat: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <path d="M8 3v10M3 8h10" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/>
    </svg>
  ),
  chat: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <path d="M14 10a2 2 0 01-2 2H5l-3 2V4a2 2 0 012-2h8a2 2 0 012 2v6z" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round"/>
    </svg>
  ),
  folder: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <path d="M2 5a1 1 0 011-1h3.586a1 1 0 01.707.293L8 5h5a1 1 0 011 1v5a1 1 0 01-1 1H3a1 1 0 01-1-1V5z" stroke="currentColor" strokeWidth="1.4"/>
    </svg>
  ),
  upload: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <path d="M8 10V3m-3 3l3-3 3 3M3 13h10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  tools: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <circle cx="8" cy="8" r="2.5" stroke="currentColor" strokeWidth="1.4"/>
      <path d="M8 1v2M8 13v2M1 8h2M13 8h2M3.05 3.05l1.42 1.42M11.54 11.54l1.41 1.41M3.05 12.95l1.42-1.42M11.54 4.46l1.41-1.41" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
    </svg>
  ),
  grid: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <rect x="2" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4"/>
      <rect x="9" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4"/>
      <rect x="2" y="9" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4"/>
      <rect x="9" y="9" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4"/>
    </svg>
  ),
  monitor: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <rect x="1" y="2" width="14" height="10" rx="1.5" stroke="currentColor" strokeWidth="1.4"/>
      <path d="M5 14h6M8 12v2" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
      <path d="M5 7l2 2 4-3" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  settings: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <circle cx="8" cy="8" r="2" stroke="currentColor" strokeWidth="1.4"/>
      <path d="M8 1.5A6.5 6.5 0 118 14.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeDasharray="2 2"/>
      <path d="M6.5 2.2l.5 1.3M9 12.5l.5 1.3M2.2 6.5l1.3.5M12.5 9l1.3.5M2.2 9.5l1.3-.5M12.5 7l1.3-.5M6.5 13.8l.5-1.3M9 3.5l.5-1.3" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
    </svg>
  ),
  expand: (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
      <path d="M5 2H2v3M9 2h3v3M5 12H2V9M9 12h3V9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  collapse: (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
      <path d="M2 5h3V2M12 5H9V2M2 9h3v3M12 9H9v3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  chevronRight: (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M4.5 2.5l3.5 3.5-3.5 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  chevronLeft: (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M7.5 2.5L4 6l3.5 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  edit: (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M8.5 1.5l2 2L3 11H1V9L8.5 1.5z" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round"/>
    </svg>
  ),
  trash: (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M2 3h8M4 3V2h4v1M5 5.5v3M7 5.5v3M3 3l.5 7h5L9 3" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  models: (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
      <circle cx="8" cy="5" r="2.5" stroke="currentColor" strokeWidth="1.4"/>
      <path d="M3 13c0-2.76 2.24-5 5-5s5 2.24 5 5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
    </svg>
  ),
  logo: (
    <svg width="22" height="22" viewBox="0 0 22 22" fill="none">
      <rect width="22" height="22" rx="7" fill="url(#logoGrad)"/>
      <path d="M6 11h10M11 6l5 5-5 5" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
      <defs>
        <linearGradient id="logoGrad" x1="0" y1="0" x2="22" y2="22">
          <stop stopColor="#4856b9"/>
          <stop offset="0.6" stopColor="#7c3aed"/>
          <stop offset="1" stopColor="#6878d8"/>
        </linearGradient>
      </defs>
    </svg>
  ),
};

// ─── Tooltip wrapper ──────────────────────────────────────────────────────────
function Tip({ label, children, side = 'right' }) {
  const [show, setShow] = useState(false);
  return (
    <div style={{ position: 'relative', display: 'flex' }}
      onMouseEnter={() => setShow(true)}
      onMouseLeave={() => setShow(false)}>
      {children}
      {show && (
        <div style={{
          position: 'absolute',
          ...(side === 'right' ? { left: 'calc(100% + 10px)' } : { right: 'calc(100% + 10px)' }),
          top: '50%', transform: 'translateY(-50%)',
          background: theme.textPrimary,
          color: '#fff',
          fontSize: theme.fsXs, fontWeight: 500,
          padding: '4px 9px', borderRadius: theme.r,
          whiteSpace: 'nowrap', pointerEvents: 'none',
          zIndex: 999, letterSpacing: '0.01em',
          boxShadow: theme.shadowMd,
        }}>
          {label}
        </div>
      )}
    </div>
  );
}

// ─── Rail icon button ─────────────────────────────────────────────────────────
function RailBtn({ icon, label, onClick, active, badge, expanded }) {
  const [hov, setHov] = useState(false);
  const btn = (
    <button
      onClick={onClick}
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        width: expanded ? '100%' : 40, height: 36,
        borderRadius: theme.r,
        border: `1px solid ${active ? theme.borderAccent : 'transparent'}`,
        background: active ? theme.bgActive : hov ? theme.bgHover : 'transparent',
        color: active ? theme.accent : hov ? theme.textSecondary : theme.textMuted,
        cursor: 'pointer', display: 'flex', alignItems: 'center',
        gap: 10, padding: expanded ? '0 10px' : '0',
        justifyContent: expanded ? 'flex-start' : 'center',
        transition: theme.transition,
        fontFamily: 'inherit', fontSize: theme.fsSm, fontWeight: active ? 600 : 400,
        position: 'relative',
      }}>
      {icon}
      {expanded && <span style={{ flex: 1, textAlign: 'left', color: active ? theme.textPrimary : theme.textSecondary }}>{label}</span>}
      {badge > 0 && (
        <span style={{
          position: expanded ? 'static' : 'absolute',
          top: expanded ? 'auto' : 4, right: expanded ? 'auto' : 4,
          minWidth: 16, height: 16, borderRadius: 99,
          background: theme.danger, color: '#fff',
          fontSize: 9, fontWeight: 700,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          padding: '0 3px',
        }}>{badge > 9 ? '9+' : badge}</span>
      )}
    </button>
  );
  if (expanded) return btn;
  return <Tip label={label}>{btn}</Tip>;
}

// ─── ConvItem ─────────────────────────────────────────────────────────────────
function ConvItem({ conv, active, onClick, onDelete, onRename }) {
  const [hov, setHov] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editVal, setEditVal] = useState(conv.title);

  function submitRename(e) {
    e?.preventDefault();
    if (editVal.trim() && editVal !== conv.title) onRename(editVal.trim());
    setEditing(false);
  }

  return (
    <div
      onClick={() => !editing && onClick()}
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '5px 8px', borderRadius: theme.r,
        cursor: 'pointer',
        background: active ? theme.bgActive : hov ? theme.bgHover : 'transparent',
        border: `1px solid ${active ? theme.borderAccent : 'transparent'}`,
        transition: theme.transition, marginBottom: 1,
      }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        {editing ? (
          <form onSubmit={submitRename} onClick={e => e.stopPropagation()}>
            <input
              autoFocus value={editVal}
              onChange={e => setEditVal(e.target.value)}
              onBlur={submitRename}
              onKeyDown={e => e.key === 'Escape' && setEditing(false)}
              style={{
                width: '100%', fontSize: theme.fsSm,
                border: `1px solid ${theme.borderFocus}`,
                borderRadius: theme.rSm, padding: '2px 6px',
                outline: 'none', background: theme.bgInput,
                color: theme.textPrimary, fontFamily: 'inherit',
              }}
            />
          </form>
        ) : (
          <>
            <div style={{
              fontSize: theme.fsSm, fontWeight: active ? 600 : 400,
              color: active ? theme.textPrimary : theme.textSecondary,
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>
              {conv.title}
            </div>
            <div style={{ fontSize: 10.5, color: theme.textMuted, marginTop: 1 }}>
              {new Date(conv.updated_at * 1000).toLocaleDateString('zh-CN')}
            </div>
          </>
        )}
      </div>
      {hov && !editing && (
        <div style={{ display: 'flex', gap: 1, flexShrink: 0 }} onClick={e => e.stopPropagation()}>
          <MiniBtn title="Rename" onClick={() => { setEditing(true); setEditVal(conv.title); }}>{icons.edit}</MiniBtn>
          <MiniBtn title="Delete" onClick={() => onDelete(conv.id)}>{icons.trash}</MiniBtn>
        </div>
      )}
    </div>
  );
}

function MiniBtn({ onClick, title, children }) {
  const [hov, setHov] = useState(false);
  return (
    <button onClick={onClick} title={title}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        background: hov ? theme.bgElevated : 'none', border: 'none',
        cursor: 'pointer', color: theme.textMuted,
        padding: '3px 4px', borderRadius: theme.rSm, lineHeight: 1,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}>
      {children}
    </button>
  );
}

// ─── Model select ─────────────────────────────────────────────────────────────
function ModelSelect({ label, value, onChange, modelData }) {
  const allModels = modelData?.models || [];
  const listId = `mdl-${label.replace(/\s+/g, '-')}`;
  return (
    <div style={{ marginBottom: 8 }}>
      <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginBottom: 3, fontWeight: 500 }}>{label}</div>
      <input
        list={listId} value={value || ''} onChange={e => onChange(e.target.value)}
        placeholder="Type or pick a model…"
        style={{
          width: '100%', boxSizing: 'border-box',
          padding: '5px 9px', borderRadius: theme.r,
          border: `1px solid ${theme.border}`,
          background: theme.bgInput,
          color: theme.textPrimary, fontSize: theme.fsSm,
          outline: 'none', fontFamily: 'inherit', transition: theme.transition,
        }}
        onFocus={e => { e.target.style.borderColor = theme.borderFocus; e.target.style.boxShadow = `0 0 0 2px ${theme.accent}18`; }}
        onBlur={e => { e.target.style.borderColor = theme.border; e.target.style.boxShadow = 'none'; }}
      />
      <datalist id={listId}>{allModels.map(m => <option key={m} value={m} />)}</datalist>
    </div>
  );
}

// ─── Section label ────────────────────────────────────────────────────────────
function SectionLabel({ children }) {
  return (
    <div style={{
      fontSize: 10, fontWeight: 600, color: theme.textMuted,
      letterSpacing: '0.08em', textTransform: 'uppercase',
      padding: '10px 8px 4px', fontFamily: theme.fontMono,
    }}>
      {children}
    </div>
  );
}

// ─── Main Sidebar ─────────────────────────────────────────────────────────────
export function Sidebar({
  conversations, activeId,
  onSelect, onNew, onDelete, onRename,
  models, setModels, connected, uiMode,
  onSettings, onToolsPanel, onToolSpace, onUpload, onProjects, onAgentMonitor,
  taskNotifyCount = 0,
  onExposeRefreshModels,
  lang = 'zh',
}) {
  const _t = (key) => t(key, lang);
  const [expanded, setExpanded] = useState(true);
  const [modelData, setModelData] = useState({ models: [], routing: {}, by_provider: {}, unrouted: [], catalog: {} });
  const [modelsLoading, setModelsLoading] = useState(false);
  const [showModels, setShowModels] = useState(false);

  const RAIL_W = 52;
  const FULL_W = 248;
  const width = expanded ? FULL_W : RAIL_W;

  const refreshModels = (bustCache = false) => {
    setModelsLoading(true);
    const url = bustCache ? '/api/models?refresh=true' : '/api/models';
    Promise.all([
      fetch(url).then(r => r.json()).catch(() => ({})),
      fetch('/api/settings/models').then(r => r.json()).catch(() => ({})),
    ]).then(([d, saved]) => {
      setModelData({ models: d.models || [], routing: d.routing || {}, by_provider: d.by_provider || {}, unrouted: d.unrouted || [], catalog: d.catalog || {} });
      const flat = {};
      if (saved.agent)  flat.agent = { coordinator: saved.agent.coordinator || '', manager: saved.agent.manager || '', worker: saved.agent.worker || '' };
      if (saved.chat)   flat.chat  = { coordinator: saved.chat.model || '' };
      if (saved.skill)  flat.skill = { coordinator: saved.skill.coordinator || '', manager: saved.skill.manager || '', worker: saved.skill.worker || '' };
      if (saved.swarm)  flat.swarm = { coordinator: saved.swarm.planner || '', manager: saved.swarm.manager || '', worker: saved.swarm.worker || '' };
      if (Object.keys(flat).length) setModels(p => ({ ...p, ...flat }));
    }).finally(() => setModelsLoading(false));
  };

  useEffect(() => { refreshModels(); }, []);
  useEffect(() => { if (onExposeRefreshModels) onExposeRefreshModels(refreshModels); }, []);
  useEffect(() => {
    const handler = () => refreshModels(true);
    window.addEventListener('nexus:models_saved', handler);
    return () => window.removeEventListener('nexus:models_saved', handler);
  }, []);

  const base = uiMode?.split('_')[0] || 'agent';
  const modeModels = models[base] || {};
  const fields = {
    agent: [['coordinator', 'Coordinator'], ['manager', 'Manager'], ['worker', 'Worker']],
    chat:  [['coordinator', 'Chat model']],
    skill: [['coordinator', 'Coordinator'], ['manager', 'Manager'], ['worker', 'Worker']],
    swarm: [['coordinator', 'Planner'], ['manager', 'Critic'], ['worker', 'Worker']],
  }[base] || [];

  const updateModel = (field, val) => setModels(p => ({ ...p, [base]: { ...p[base], [field]: val } }));

  const saveModels = async () => {
    const payload = {};
    if (base === 'agent') { payload.agent_coordinator = models.agent?.coordinator || ''; payload.agent_manager = models.agent?.manager || ''; payload.agent_worker = models.agent?.worker || ''; }
    if (base === 'chat')  { payload.chat = models.chat?.coordinator || ''; }
    if (base === 'skill') { payload.skill_coordinator = models.skill?.coordinator || ''; payload.skill_manager = models.skill?.manager || ''; payload.skill_worker = models.skill?.worker || ''; }
    if (base === 'swarm') { payload.swarm_planner = models.swarm?.coordinator || ''; payload.swarm_manager = models.swarm?.manager || ''; payload.swarm_worker = models.swarm?.worker || ''; }
    await fetch('/api/settings/models', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    refreshModels();
  };

  return (
    <aside style={{
      width, flexShrink: 0,
      background: theme.bgSidebar,
      borderRight: `1px solid ${theme.border}`,
      display: 'flex', flexDirection: 'column',
      overflow: 'hidden',
      transition: 'width 0.18s cubic-bezier(0.4,0,0.2,1)',
    }}>

      {/* ── Header: Logo + toggle ──────────────────────────────────────── */}
      <div style={{
        height: 52, display: 'flex', alignItems: 'center',
        padding: expanded ? '0 10px 0 12px' : '0',
        justifyContent: expanded ? 'space-between' : 'center',
        borderBottom: `1px solid ${theme.border}`, flexShrink: 0,
      }}>
        {expanded ? (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
              {icons.logo}
              <div>
                <div style={{
                  fontFamily: theme.fontDisp, fontWeight: 800, fontSize: 15,
                  letterSpacing: '-0.5px', lineHeight: 1.15,
                  background: `linear-gradient(135deg, ${theme.textPrimary} 10%, ${theme.accent} 100%)`,
                  WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent',
                }}>NexusFlow</div>
                <div style={{ fontSize: 9.5, color: theme.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: theme.fontMono }}>
                  Multi-Agent
                </div>
              </div>
            </div>
            <button onClick={() => setExpanded(false)} title="Collapse sidebar"
              style={{ background: 'none', border: 'none', cursor: 'pointer', color: theme.textMuted, display: 'flex', padding: 4, borderRadius: theme.rSm, transition: theme.transition }}
              onMouseEnter={e => { e.currentTarget.style.color = theme.textSecondary; e.currentTarget.style.background = theme.bgHover; }}
              onMouseLeave={e => { e.currentTarget.style.color = theme.textMuted; e.currentTarget.style.background = 'none'; }}>
              {icons.chevronLeft}
            </button>
          </>
        ) : (
          <Tip label="NexusFlow">
            <button onClick={() => setExpanded(true)} title="Expand sidebar"
              style={{ background: 'none', border: 'none', cursor: 'pointer', color: theme.textMuted, display: 'flex', padding: 4, borderRadius: theme.rSm }}
              onMouseEnter={e => e.currentTarget.style.color = theme.textSecondary}
              onMouseLeave={e => e.currentTarget.style.color = theme.textMuted}>
              {icons.logo}
            </button>
          </Tip>
        )}
      </div>

      {/* ── New conversation ──────────────────────────────────────────── */}
      <div style={{ padding: expanded ? '8px 10px 4px' : '8px 6px 4px', flexShrink: 0 }}>
        <RailBtn icon={icons.newChat} label={_t('new_chat')} onClick={() => onNew()} expanded={expanded} />
      </div>

      {/* ── Conversation list (only when expanded) ────────────────────── */}
      {expanded && (
        <>
          <SectionLabel>Conversation History</SectionLabel>
          <div style={{ flex: 1, overflowY: 'auto', padding: '0 8px', minHeight: 0 }}>
            {conversations.length === 0 ? (
              <div style={{ padding: '16px 8px', textAlign: 'center', color: theme.textMuted, fontSize: theme.fsSm }}>
                No conversations yet
              </div>
            ) : (
              conversations.map(conv => (
                <ConvItem
                  key={conv.id} conv={conv}
                  active={conv.id === activeId}
                  onClick={() => onSelect(conv.id)}
                  onDelete={onDelete}
                  onRename={title => onRename(conv.id, title)}
                />
              ))
            )}
          </div>
        </>
      )}

      {/* When collapsed, show a scrollable mini-list of conversation icons */}
      {!expanded && (
        <div style={{ flex: 1, overflowY: 'auto', padding: '4px 6px', minHeight: 0 }}>
          {conversations.slice(0, 12).map(conv => (
            <Tip key={conv.id} label={conv.title}>
              <button
                onClick={() => onSelect(conv.id)}
                style={{
                  width: 40, height: 30, borderRadius: theme.r,
                  background: conv.id === activeId ? theme.bgActive : 'transparent',
                  border: `1px solid ${conv.id === activeId ? theme.borderAccent : 'transparent'}`,
                  cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  marginBottom: 2, transition: theme.transition,
                }}
                onMouseEnter={e => { if (conv.id !== activeId) e.currentTarget.style.background = theme.bgHover; }}
                onMouseLeave={e => { if (conv.id !== activeId) e.currentTarget.style.background = 'transparent'; }}
              >
                <span style={{ fontSize: 11, color: conv.id === activeId ? theme.accent : theme.textMuted, fontFamily: theme.fontMono }}>
                  {conv.title?.[0]?.toUpperCase() || '·'}
                </span>
              </button>
            </Tip>
          ))}
        </div>
      )}

      {/* ── Model config panel (expanded only) ───────────────────────── */}
      {expanded && (
        <div style={{ padding: '0 10px 4px', borderTop: `1px solid ${theme.border}`, flexShrink: 0 }}>
          <button
            onClick={() => setShowModels(p => !p)}
            style={{
              width: '100%', padding: '7px 6px', borderRadius: theme.r,
              border: 'none', background: 'transparent',
              color: theme.textMuted, fontSize: theme.fsSm, cursor: 'pointer',
              display: 'flex', alignItems: 'center', gap: 8,
              transition: theme.transition, fontFamily: 'inherit',
            }}
            onMouseEnter={e => { e.currentTarget.style.color = theme.textSecondary; e.currentTarget.style.background = theme.bgHover; }}
            onMouseLeave={e => { e.currentTarget.style.color = theme.textMuted; e.currentTarget.style.background = 'transparent'; }}
          >
            <span style={{ color: theme.textMuted }}>{icons.models}</span>
            <span style={{ flex: 1, textAlign: 'left' }}>Model Config · {base}</span>
            <span style={{ fontSize: 10, opacity: 0.6 }}>{showModels ? '▲' : '▼'}</span>
          </button>
          {showModels && (
            <div style={{ padding: '4px 2px 8px' }}>
              {modelsLoading
                ? <div style={{ fontSize: theme.fsSm, color: theme.textMuted, padding: '8px', textAlign: 'center' }}>Loading…</div>
                : fields.map(([field, label]) => (
                    <ModelSelect
                      key={field} label={label} value={modeModels[field] || ''}
                      onChange={val => updateModel(field, val)}
                      modelData={modelData}
                    />
                  ))
              }
              <button onClick={saveModels}
                style={{
                  width: '100%', marginTop: 4, padding: '6px 0', borderRadius: theme.r,
                  border: `1px solid ${theme.border}`, background: 'transparent',
                  color: theme.accent, fontSize: theme.fsSm, cursor: 'pointer',
                  fontFamily: 'inherit', fontWeight: 500, transition: theme.transition,
                }}
                onMouseEnter={e => { e.currentTarget.style.background = theme.accentDim; }}
                onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}>
                Save model config
              </button>
            </div>
          )}
        </div>
      )}

      {/* ── Bottom nav ────────────────────────────────────────────────── */}
      <div style={{
        padding: expanded ? '6px 10px 10px' : '6px 6px 10px',
        borderTop: `1px solid ${theme.border}`,
        flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 2,
      }}>
        <RailBtn icon={icons.folder}  label={_t('projects')}    onClick={onProjects}    badge={taskNotifyCount} expanded={expanded} />
        <RailBtn icon={icons.upload}  label={_t('upload_file')} onClick={onUpload}      expanded={expanded} />
        <RailBtn icon={icons.tools}   label={_t('tools')}       onClick={onToolsPanel}  expanded={expanded} />
        <RailBtn icon={icons.grid}    label={_t('file_space')}  onClick={onToolSpace}   expanded={expanded} />
        <RailBtn icon={icons.monitor} label={'Agents'} onClick={onAgentMonitor} expanded={expanded} />

        <div style={{ height: 1, background: theme.border, margin: '3px 2px' }} />

        <RailBtn icon={icons.settings} label={_t('settings')} onClick={onSettings} expanded={expanded} />

        {/* Connection status */}
        <div style={{
          padding: expanded ? '5px 6px 0' : '5px 0 0',
          display: 'flex', alignItems: 'center',
          justifyContent: expanded ? 'flex-start' : 'center', gap: 6,
        }}>
          <div style={{
            width: 6, height: 6, borderRadius: '50%', flexShrink: 0,
            background: connected ? theme.success : theme.danger,
          }} />
          {expanded && (
            <span style={{ fontSize: theme.fsXs, color: connected ? theme.success : theme.danger }}>
              {connected ? _t('connected') : _t('disconnected')}
            </span>
          )}
        </div>
      </div>
    </aside>
  );
}
